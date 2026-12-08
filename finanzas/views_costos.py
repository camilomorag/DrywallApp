from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from cuentas.permisos import proyectos_visibles, requiere_permiso, tiene_permiso

from .forms_costos import PagoManoObraForm, PresupuestoManoObraForm
from .models import PagoManoObra, PresupuestoManoObra
from .services import resumen_costos

MODULO = "finanzas"


def _proyecto(request, pk):
    return get_object_or_404(proyectos_visibles(request.user), pk=pk)


def _pago(request, pk):
    visibles = proyectos_visibles(request.user)
    return get_object_or_404(PagoManoObra.objects.filter(proyecto__in=visibles).select_related("proyecto"), pk=pk)


@requiere_permiso(MODULO, "consulta")
def costos_proyecto(request, pk):
    proyecto = _proyecto(request, pk)
    return render(request, "finanzas/costos.html", {
        "proyecto": proyecto,
        "resumen": resumen_costos(proyecto),
        "pagos": proyecto.pagos_mano_obra.all(),
        "puede_editar": tiene_permiso(request.user, MODULO, "modificacion"),
    })


@requiere_permiso(MODULO, "modificacion")
def pago_crear(request, pk):
    proyecto = _proyecto(request, pk)
    form = PagoManoObraForm(request.POST or None)
    if form.is_valid():
        pago = form.save(commit=False)
        pago.proyecto = proyecto
        pago.creado_por = request.user
        pago.save()
        messages.success(request, _("Pago de mano de obra registrado."))
        return redirect("finanzas:costos_proyecto", pk=proyecto.pk)
    return render(request, "finanzas/costos_form.html", {
        "form": form, "proyecto": proyecto, "titulo": _("Nuevo pago de mano de obra · %(proyecto)s") % {"proyecto": proyecto},
    })


@requiere_permiso(MODULO, "modificacion")
def pago_editar(request, pk):
    pago = _pago(request, pk)
    form = PagoManoObraForm(request.POST or None, instance=pago)
    if form.is_valid():
        form.save()
        messages.success(request, _("Pago actualizado."))
        return redirect("finanzas:costos_proyecto", pk=pago.proyecto_id)
    return render(request, "finanzas/costos_form.html", {
        "form": form, "proyecto": pago.proyecto, "titulo": _("Editar pago · %(proyecto)s") % {"proyecto": pago.proyecto},
    })


@requiere_permiso(MODULO, "modificacion")
@require_POST
def pago_eliminar(request, pk):
    pago = _pago(request, pk)
    proyecto_id = pago.proyecto_id
    pago.delete()
    messages.success(request, _("Pago eliminado."))
    return redirect("finanzas:costos_proyecto", pk=proyecto_id)


@requiere_permiso(MODULO, "modificacion")
def presupuesto_mo_editar(request, pk):
    proyecto = _proyecto(request, pk)
    fila, _creada = PresupuestoManoObra.objects.get_or_create(proyecto=proyecto)
    form = PresupuestoManoObraForm(request.POST or None, instance=fila)
    if form.is_valid():
        form.save()
        messages.success(request, _("Presupuesto de mano de obra actualizado."))
        return redirect("finanzas:costos_proyecto", pk=proyecto.pk)
    return render(request, "finanzas/costos_form.html", {
        "form": form, "proyecto": proyecto, "titulo": _("Presupuesto de mano de obra · %(proyecto)s") % {"proyecto": proyecto},
    })