import base64

from django.contrib import messages
from django.db import transaction
from django.db.models import ProtectedError
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from cuentas.permisos import (
    CONSULTA,
    MODIFICACION,
    proyectos_visibles,
    requiere_permiso,
    tiene_permiso,
)

from .forms import AsignacionSupervisorForm, ProyectoForm
from .forms_importacion import ImportarPresupuestoForm
from .forms_planos import SubirPlanoForm
from .forms_presupuesto import MaterialPresupuestoForm
from .importers import guardar_presupuesto_importado, parsear_excel_presupuesto
from .models import AsignacionSupervisor, PresupuestoMaterial, Proyecto, VersionPlano
from .services import resumen_presupuesto


def _clave_sesion_importacion(proyecto_id):
    return f"importacion_presupuesto_proyecto_{proyecto_id}"


@requiere_permiso("proyectos", CONSULTA)
def proyecto_lista(request):
    proyectos = proyectos_visibles(request.user).prefetch_related(
        "asignaciones_supervisor__usuario"
    )

    busqueda = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "").strip()

    if busqueda:
        proyectos = proyectos.filter(
            Q(nombre__icontains=busqueda)
            | Q(direccion__icontains=busqueda)
            | Q(cliente__icontains=busqueda)
        )
    if estado in Proyecto.Estado.values:
        proyectos = proyectos.filter(estado=estado)

    contexto = {
        "proyectos": proyectos,
        "busqueda": busqueda,
        "estado_actual": estado,
        "estados": Proyecto.Estado.choices,
        "puede_modificar": tiene_permiso(request.user, "proyectos", MODIFICACION),
    }
    return render(request, "proyectos/proyecto_lista.html", contexto)


@requiere_permiso("proyectos", CONSULTA)
def proyecto_detalle(request, pk):
    proyecto = get_object_or_404(
        proyectos_visibles(request.user).prefetch_related(
            "asignaciones_supervisor__usuario"
        ),
        pk=pk,
    )
    puede_modificar = tiene_permiso(request.user, "proyectos", MODIFICACION)
    asignaciones = proyecto.asignaciones_supervisor.select_related("usuario").order_by(
        "usuario__first_name", "usuario__username"
    )
    form_supervisor = (
        AsignacionSupervisorForm(
            proyecto=proyecto) if puede_modificar else None
    )

    pestana_activa = request.GET.get("tab", "resumen")
    pestanas_validas = {
        "resumen",
        "presupuesto",
        "asistencia",
        "materiales",
        "costos",
        "historial",
    }
    if pestana_activa not in pestanas_validas:
        pestana_activa = "resumen"

    contexto = {
        "proyecto": proyecto,
        "asignaciones": asignaciones,
        "form_supervisor": form_supervisor,
        "puede_modificar": puede_modificar,
        "pestana_activa": pestana_activa,
    }
    if pestana_activa == "presupuesto":
        contexto.update({
            "resumen_pres": resumen_presupuesto(proyecto),
            "materiales_presupuesto": proyecto.materiales_presupuestados.all(),
            "importaciones_presupuesto": proyecto.importaciones_presupuesto.select_related(
                "usuario"
            )[:10],
        })
    if pestana_activa == "historial":
        versiones = list(proyecto.versiones_plano.select_related("subido_por"))
        por_id = {v.pk: v for v in versiones}

        def elegida(clave, por_defecto):
            try:
                return por_id.get(int(request.GET.get(clave, ""))) or por_defecto
            except ValueError:
                return por_defecto

        # Por defecto se compara la versión vigente (B) contra la anterior (A).
        vigente = versiones[0] if versiones else None
        anterior = versiones[1] if len(versiones) > 1 else None
        contexto.update({
            "versiones": versiones,
            "version_a": elegida("a", anterior),
            "version_b": elegida("b", vigente),
            "form_plano": SubirPlanoForm(proyecto=proyecto) if puede_modificar else None,
        })
    return render(request, "proyectos/proyecto_detalle.html", contexto)


@requiere_permiso("proyectos", MODIFICACION)
def proyecto_crear(request):
    form = ProyectoForm(request.POST or None)
    if form.is_valid():
        proyecto = form.save()
        form.guardar_asignaciones(proyecto)
        messages.success(
            request,
            _("Proyecto '%(nombre)s' creado correctamente.")
            % {"nombre": proyecto.nombre},
        )
        return redirect("proyectos:detalle", pk=proyecto.pk)
    return render(
        request,
        "proyectos/proyecto_form.html",
        {"form": form, "titulo": _("Nuevo proyecto")},
    )


@requiere_permiso("proyectos", MODIFICACION)
def proyecto_editar(request, pk):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    form = ProyectoForm(request.POST or None, instance=proyecto)
    if form.is_valid():
        proyecto = form.save()
        form.guardar_asignaciones(proyecto)
        messages.success(
            request,
            _("Proyecto '%(nombre)s' actualizado.") % {
                "nombre": proyecto.nombre},
        )
        return redirect("proyectos:detalle", pk=proyecto.pk)
    return render(
        request,
        "proyectos/proyecto_form.html",
        {
            "form": form,
            "titulo": _("Editar %(nombre)s") % {"nombre": proyecto.nombre},
            "proyecto": proyecto,
        },
    )


@requiere_permiso("proyectos", MODIFICACION)
@require_POST
def asignar_supervisor(request, pk):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    form = AsignacionSupervisorForm(request.POST, proyecto=proyecto)
    if form.is_valid():
        usuario = form.cleaned_data["usuario"]
        _asignacion, creado = AsignacionSupervisor.objects.get_or_create(
            proyecto=proyecto, usuario=usuario
        )
        if creado:
            messages.success(
                request,
                _("Supervisor %(usuario)s asignado al proyecto.")
                % {"usuario": usuario},
            )
        else:
            messages.info(
                request,
                _("%(usuario)s ya estaba asignado a este proyecto.")
                % {"usuario": usuario},
            )
    else:
        messages.error(request, _(
            "Selecciona un supervisor válido para asignar."))
    return redirect("proyectos:detalle", pk=proyecto.pk)


@requiere_permiso("proyectos", MODIFICACION)
@require_POST
def quitar_supervisor(request, pk, asignacion_id):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    asignacion = get_object_or_404(
        AsignacionSupervisor, pk=asignacion_id, proyecto=proyecto
    )
    nombre_sup = str(asignacion.usuario)
    asignacion.delete()
    messages.success(
        request,
        _("Supervisor %(nombre)s retirado del proyecto.") % {
            "nombre": nombre_sup},
    )
    return redirect("proyectos:detalle", pk=proyecto.pk)


@requiere_permiso("proyectos", MODIFICACION)
def importar_presupuesto(request, pk):
    """Paso 1: subir .xlsx y mostrar pantalla de validación y previsualización."""
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    clave_sesion = _clave_sesion_importacion(proyecto.pk)
    previsualizacion = None
    nombre_archivo = ""

    if request.method == "POST":
        form = ImportarPresupuestoForm(request.POST, request.FILES)
        if form.is_valid():
            archivo = form.cleaned_data["archivo"]
            contenido = archivo.read()
            archivo.seek(0)
            nombre_archivo = archivo.name
            previsualizacion = parsear_excel_presupuesto(archivo)
            if previsualizacion["valido"]:
                request.session[clave_sesion] = {
                    "nombre_archivo": nombre_archivo,
                    "datos": previsualizacion,
                    "contenido_b64": base64.b64encode(contenido).decode("ascii"),
                }
            else:
                request.session.pop(clave_sesion, None)
        else:
            request.session.pop(clave_sesion, None)
    else:
        form = ImportarPresupuestoForm()
        request.session.pop(clave_sesion, None)

    return render(
        request,
        "proyectos/importar_presupuesto.html",
        {
            "proyecto": proyecto,
            "form": form,
            "previsualizacion": previsualizacion,
            "nombre_archivo": nombre_archivo,
            "tiene_presupuesto_previo": proyecto.materiales_presupuestados.exists(),
        },
    )


@requiere_permiso("proyectos", MODIFICACION)
@require_POST
def confirmar_importacion_presupuesto(request, pk):
    """Paso 2: guarda de forma atómica el presupuesto previamente validado."""
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    clave_sesion = _clave_sesion_importacion(proyecto.pk)
    pendiente = request.session.get(clave_sesion)

    if not pendiente:
        messages.error(
            request,
            _(
                "No hay una importación pendiente por confirmar. Sube el archivo nuevamente."
            ),
        )
        return redirect("proyectos:importar_presupuesto", pk=proyecto.pk)

    try:
        contenido_bytes = base64.b64decode(pendiente["contenido_b64"])
        importacion = guardar_presupuesto_importado(
            proyecto=proyecto,
            datos_parseados=pendiente["datos"],
            usuario=request.user,
            nombre_archivo=pendiente["nombre_archivo"],
            contenido_bytes=contenido_bytes,
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("proyectos:importar_presupuesto", pk=proyecto.pk)
    finally:
        request.session.pop(clave_sesion, None)

    messages.success(
        request,
        _(
            "Presupuesto importado correctamente: %(n)d materiales, %(h)s horas de mano de obra."
        )
        % {"n": importacion.cantidad_materiales, "h": importacion.horas_mano_obra},
    )
    return redirect(f"{reverse('proyectos:detalle', args=[proyecto.pk])}?tab=presupuesto")


@requiere_permiso("proyectos", MODIFICACION)
@require_POST
def plano_subir(request, pk):
    """Agrega un PDF nuevo al historial de planos (nunca reemplaza uno anterior)."""
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    form = SubirPlanoForm(request.POST, request.FILES, proyecto=proyecto)
    if form.is_valid():
        archivo = form.cleaned_data["archivo"]
        with transaction.atomic():
            version = VersionPlano(
                proyecto=proyecto,
                archivo=archivo,
                nombre_archivo=archivo.name[:255],
                tamano_bytes=archivo.size,
                sha256=form.sha256,
                nota=form.cleaned_data["nota"].strip(),
                subido_por=request.user,
            )
            version.save()
        messages.success(
            request,
            _("Plano subido: versión %(n)d.") % {"n": version.version},
        )
    else:
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
    return redirect(f"{reverse('proyectos:detalle', args=[proyecto.pk])}?tab=historial")


@requiere_permiso("proyectos", CONSULTA)
@xframe_options_sameorigin
def plano_archivo(request, pk, version_id):
    """Entrega el PDF solo a quien puede ver el proyecto (no es un enlace público).

    xframe_options_sameorigin permite mostrarlo dentro de un <iframe> de esta misma web.
    """
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    version = get_object_or_404(VersionPlano, pk=version_id, proyecto=proyecto)
    try:
        archivo = version.archivo.open("rb")
    except FileNotFoundError:
        raise Http404(_("El archivo ya no está disponible."))
    respuesta = FileResponse(
        archivo,
        content_type="application/pdf",
        as_attachment=request.GET.get("descargar") == "1",
        filename=version.nombre_archivo,
    )
    respuesta["Cache-Control"] = "private"
    return respuesta


# ---- Materiales del presupuesto agregados a mano ----


def _volver_a_presupuesto(proyecto):
    return redirect(f"{reverse('proyectos:detalle', args=[proyecto.pk])}?tab=presupuesto")


@requiere_permiso("proyectos", MODIFICACION)
def material_crear(request, pk):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    form = MaterialPresupuestoForm(request.POST or None, proyecto=proyecto)
    if request.method == "POST" and form.is_valid():
        material = form.save(commit=False)
        material.proyecto = proyecto
        material.origen = PresupuestoMaterial.Origen.MANUAL
        material.save()
        messages.success(request, _("Material agregado al presupuesto."))
        return _volver_a_presupuesto(proyecto)
    return render(request, "proyectos/material_form.html", {
        "proyecto": proyecto, "form": form, "titulo": _("Agregar material"),
    })


@requiere_permiso("proyectos", MODIFICACION)
def material_editar(request, pk, material_id):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    material = get_object_or_404(proyecto.materiales_presupuestados, pk=material_id)
    form = MaterialPresupuestoForm(request.POST or None, instance=material, proyecto=proyecto)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Material actualizado."))
        return _volver_a_presupuesto(proyecto)
    return render(request, "proyectos/material_form.html", {
        "proyecto": proyecto, "form": form, "material": material,
        "titulo": _("Editar material"),
    })


@requiere_permiso("proyectos", MODIFICACION)
@require_POST
def material_eliminar(request, pk, material_id):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    material = get_object_or_404(proyecto.materiales_presupuestados, pk=material_id)
    aviso = _(
        "No se puede eliminar «%(material)s»: ya tiene recepciones o facturas asociadas."
    ) % {"material": material.descripcion}
    # Las facturas solo pierden el vínculo (SET_NULL), pero eso rompería la
    # comparación de precios; por eso también se bloquea.
    if material.facturas_items.exists():
        messages.error(request, aviso)
        return _volver_a_presupuesto(proyecto)
    try:
        material.delete()
    except ProtectedError:
        messages.error(request, aviso)
    else:
        messages.success(request, _("Material eliminado del presupuesto."))
    return _volver_a_presupuesto(proyecto)
