from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from cuentas.permisos import proyectos_visibles, requiere_permiso
from proyectos.semaforo import comparar

from .facturacion import comparar_precios
from .forms import (
    ElegirProyectoForm, FacturaForm, FiltroFacturasForm, FacturaItemFormSet, ProveedorForm,
)
from .models import Factura, Proveedor
from .services import gasto_mano_obra

MODULO = "finanzas"


def _visibles(request):
    return proyectos_visibles(request.user)


# ---------------------------------------------------------------- Proveedores

@requiere_permiso(MODULO, "consulta")
def proveedor_lista(request):
    return render(request, "finanzas/proveedor_lista.html", {"proveedores": Proveedor.objects.all()})


@requiere_permiso(MODULO, "modificacion")
def proveedor_crear(request):
    form = ProveedorForm(request.POST or None)
    if form.is_valid():
        proveedor = form.save()
        messages.success(request, _("Proveedor «%(nombre)s» creado.") % {"nombre": proveedor})
        return redirect("finanzas:proveedor_lista")
    return render(request, "finanzas/proveedor_form.html", {"form": form, "titulo": _("Nuevo proveedor")})


@requiere_permiso(MODULO, "modificacion")
def proveedor_editar(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    form = ProveedorForm(request.POST or None, instance=proveedor)
    if form.is_valid():
        form.save()
        messages.success(request, _("Proveedor actualizado."))
        return redirect("finanzas:proveedor_lista")
    return render(request, "finanzas/proveedor_form.html", {"form": form, "titulo": _("Editar %(nombre)s") % {"nombre": proveedor}})


@requiere_permiso(MODULO, "modificacion")
@require_POST
def proveedor_toggle(request, pk):
    # Baja lógica: un proveedor con facturas no se borra (FK protegida).
    proveedor = get_object_or_404(Proveedor, pk=pk)
    proveedor.activo = not proveedor.activo
    proveedor.save(update_fields=["activo"])
    texto = _("%(nombre)s activado.") if proveedor.activo else _("%(nombre)s desactivado.")
    messages.success(request, texto % {"nombre": proveedor})
    return redirect("finanzas:proveedor_lista")


# ------------------------------------------------------------------- Facturas

@requiere_permiso(MODULO, "consulta")
def factura_lista(request):
    visibles = _visibles(request)
    filtro = FiltroFacturasForm(request.GET or None, proyectos_visibles=visibles)
    facturas = Factura.objects.filter(proyecto__in=visibles).select_related("proyecto", "proveedor")
    proyecto_filtrado = None
    if filtro.is_valid():
        d = filtro.cleaned_data
        if d["proyecto"]:
            proyecto_filtrado = d["proyecto"]
            facturas = facturas.filter(proyecto=d["proyecto"])
        if d["proveedor"]:
            facturas = facturas.filter(proveedor=d["proveedor"])
        if d["desde"]:
            facturas = facturas.filter(fecha__gte=d["desde"])
        if d["hasta"]:
            facturas = facturas.filter(fecha__lte=d["hasta"])
    elif request.GET:
        facturas = facturas.none()  # filtros inválidos: no mostrar datos que no corresponden

    total = facturas.aggregate(t=Sum("total"))["t"] or 0
    pagina = Paginator(facturas, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "finanzas/factura_lista.html", {
        "filtro": filtro, "pagina": pagina, "total": total,
        "querystring": params.urlencode(), "proyecto_filtrado": proyecto_filtrado,
    })


def _guardar_factura(request, factura, form, formset):
    """Valida y guarda factura + ítems en una transacción. True si se guardó."""
    ok_factura = form.is_valid()
    ok_items = formset.is_valid()
    if not (ok_factura and ok_items):
        return False
    try:
        with transaction.atomic():
            factura = form.save()
            formset.instance = factura
            formset.save()
            factura.recalcular_total()
    except IntegrityError:
        # Carrera: otra persona registró el mismo proveedor + número un instante antes.
        form.add_error(None, _("Ya existe una factura de este proveedor con ese número."))
        return False
    return True


def _form_factura(request, factura, visibles, titulo):
    archivo_anterior = factura.archivo.name  # antes de que el form lo reemplace
    form = FacturaForm(request.POST or None, request.FILES or None, instance=factura, proyectos_visibles=visibles)
    formset = FacturaItemFormSet(
        request.POST or None, instance=factura, form_kwargs={"proyecto": factura.proyecto}
    )
    if request.method == "POST" and _guardar_factura(request, factura, form, formset):
        if archivo_anterior and archivo_anterior != form.instance.archivo.name:
            form.instance.archivo.storage.delete(archivo_anterior)  # ya guardó bien: borra el viejo
        messages.success(
            request,
            _("Factura %(numero)s guardada. Total: %(total)s.")
            % {"numero": form.instance.numero, "total": form.instance.total},
        )
        return redirect("finanzas:factura_detalle", pk=form.instance.pk)
    return render(request, "finanzas/factura_form.html", {
        "form": form, "formset": formset, "titulo": titulo, "factura": factura,
    })


@requiere_permiso(MODULO, "modificacion")
def factura_crear(request):
    visibles = _visibles(request)
    pid = request.GET.get("proyecto", "")
    proyecto = visibles.filter(pk=pid).first() if pid.isdigit() else None
    if proyecto is None:  # paso 1: elegir el proyecto (de él dependen los materiales)
        return render(request, "finanzas/elegir_proyecto.html", {
            "form": ElegirProyectoForm(proyectos_visibles=visibles),
            "titulo": _("Nueva factura"), "accion": request.path, "boton": _("Continuar"),
        })
    factura = Factura(proyecto=proyecto, creado_por=request.user)
    return _form_factura(
        request, factura, visibles, _("Nueva factura · %(proyecto)s") % {"proyecto": proyecto})


@requiere_permiso(MODULO, "modificacion")
def factura_editar(request, pk):
    visibles = _visibles(request)
    factura = get_object_or_404(Factura.objects.filter(proyecto__in=visibles), pk=pk)
    return _form_factura(
        request, factura, visibles, _("Editar factura %(numero)s") % {"numero": factura.numero})


@requiere_permiso(MODULO, "consulta")
def factura_detalle(request, pk):
    factura = get_object_or_404(
        Factura.objects.filter(proyecto__in=_visibles(request)).select_related("proyecto", "proveedor"), pk=pk
    )
    umbral = factura.proyecto.umbral_alerta
    items = []
    for item in factura.items.select_related("material"):
        comp = None
        if item.material_id:
            comp = comparar(item.precio_unitario, item.material.costo_unitario, umbral)
        items.append({"item": item, "comp": comp})
    return render(request, "finanzas/factura_detalle.html", {"factura": factura, "items": items})


@requiere_permiso(MODULO, "modificacion")
@require_POST
def factura_eliminar(request, pk):
    factura = get_object_or_404(Factura.objects.filter(proyecto__in=_visibles(request)), pk=pk)
    numero, archivo = factura.numero, factura.archivo
    factura.delete()
    if archivo:
        archivo.delete(save=False)
    messages.success(request, _("Factura %(numero)s eliminada.") % {"numero": numero})
    return redirect("finanzas:factura_lista")


# ------------------------------------------------------------------ Comparación

@requiere_permiso(MODULO, "consulta")
def comparacion_precios(request):
    visibles = _visibles(request)
    pid = request.GET.get("proyecto", "")
    proyecto = visibles.filter(pk=pid).first() if pid.isdigit() else None
    if proyecto is None:
        return render(request, "finanzas/elegir_proyecto.html", {
            "form": ElegirProyectoForm(proyectos_visibles=visibles),
            "titulo": _("Precio real vs. presupuestado"), "accion": request.path,
            "boton": _("Ver comparación"),
        })
    return render(request, "finanzas/comparacion_precios.html", {
        "proyecto": proyecto, "datos": comparar_precios(proyecto),
        "gasto_mano_obra": gasto_mano_obra(proyecto),
    })
