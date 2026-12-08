from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from cuentas.permisos import (
    CONSULTA,
    MODIFICACION,
    proyectos_visibles,
    requiere_permiso,
    tiene_permiso,
)

from .forms import AsignacionSupervisorForm, ProyectoForm
from .models import AsignacionSupervisor, Proyecto


@requiere_permiso("proyectos", CONSULTA)
def proyecto_lista(request):
    proyectos = proyectos_visibles(request.user).prefetch_related(
        "asignaciones_supervisor__usuario")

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
            "asignaciones_supervisor__usuario"),
        pk=pk,
    )
    puede_modificar = tiene_permiso(request.user, "proyectos", MODIFICACION)
    asignaciones = proyecto.asignaciones_supervisor.select_related("usuario").order_by(
        "usuario__first_name", "usuario__username"
    )
    form_supervisor = AsignacionSupervisorForm(
        proyecto=proyecto) if puede_modificar else None

    pestana_activa = request.GET.get("tab", "resumen")
    pestanas_validas = {"resumen", "presupuesto",
                        "asistencia", "materiales", "costos"}
    if pestana_activa not in pestanas_validas:
        pestana_activa = "resumen"

    contexto = {
        "proyecto": proyecto,
        "asignaciones": asignaciones,
        "form_supervisor": form_supervisor,
        "puede_modificar": puede_modificar,
        "pestana_activa": pestana_activa,
    }
    return render(request, "proyectos/proyecto_detalle.html", contexto)


@requiere_permiso("proyectos", MODIFICACION)
def proyecto_crear(request):
    form = ProyectoForm(request.POST or None)
    if form.is_valid():
        proyecto = form.save()
        form.guardar_asignaciones(proyecto)
        messages.success(
            request,
            _("Proyecto '%(nombre)s' creado correctamente.") % {"nombre": proyecto.nombre},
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
            request, _("Proyecto '%(nombre)s' actualizado.") % {"nombre": proyecto.nombre})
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
            proyecto=proyecto, usuario=usuario)
        if creado:
            messages.success(
                request, _("Supervisor %(usuario)s asignado al proyecto.") % {"usuario": usuario})
        else:
            messages.info(
                request, _("%(usuario)s ya estaba asignado a este proyecto.") % {"usuario": usuario})
    else:
        messages.error(
            request, _("Selecciona un supervisor válido para asignar."))
    return redirect("proyectos:detalle", pk=proyecto.pk)


@requiere_permiso("proyectos", MODIFICACION)
@require_POST
def quitar_supervisor(request, pk, asignacion_id):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    asignacion = get_object_or_404(
        AsignacionSupervisor, pk=asignacion_id, proyecto=proyecto)
    nombre_sup = str(asignacion.usuario)
    asignacion.delete()
    messages.success(
        request, _("Supervisor %(nombre)s retirado del proyecto.") % {"nombre": nombre_sup})
    return redirect("proyectos:detalle", pk=proyecto.pk)
