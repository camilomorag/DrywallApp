from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from cuentas.permisos import (
    CONSULTA, MODIFICACION, proyectos_visibles, requiere_permiso, tiene_permiso,
)

from .forms import (
    AnulacionForm,
    AsistenciaEditarForm,
    ElegirProyectoForm,
    MarcarHoraForm,
    RecepcionForm,
    RecepcionItemFormSet,
    TrabajadorForm,
)
from .models import Asistencia, RecepcionMaterial, Trabajador
from .services import datos_panel, datos_panel_asistencia

MODULO = "materiales"
MODULO_ASISTENCIA = "asistencia"


def _visibles(request):
    return proyectos_visibles(request.user)


# ==============================================================================
# MATERIALES (T7 - existente)
# ==============================================================================
@requiere_permiso(MODULO, CONSULTA)
def materiales_proyecto(request, pk):
    proyecto = get_object_or_404(_visibles(request), pk=pk)
    contexto = datos_panel(proyecto)
    contexto["puede_modificar"] = tiene_permiso(
        request.user, MODULO, MODIFICACION)
    return render(request, "operaciones/materiales.html", contexto)


def _form_recepcion(request, recepcion, titulo):
    form = RecepcionForm(request.POST or None, instance=recepcion)
    formset = RecepcionItemFormSet(
        request.POST or None, instance=recepcion, form_kwargs={"proyecto": recepcion.proyecto}
    )
    if request.method == "POST":
        ok_recepcion = form.is_valid()
        ok_items = formset.is_valid()
        if ok_recepcion and ok_items:
            with transaction.atomic():
                recepcion = form.save()
                formset.instance = recepcion
                formset.save()
            messages.success(request, _("Recepción de materiales guardada."))
            return redirect("operaciones:materiales_proyecto", pk=recepcion.proyecto_id)
    return render(request, "operaciones/recepcion_form.html", {
        "form": form, "formset": formset, "titulo": titulo, "recepcion": recepcion,
    })


@requiere_permiso(MODULO, MODIFICACION)
def recepcion_crear(request):
    visibles = _visibles(request)
    pid = request.GET.get("proyecto", "")
    proyecto = visibles.filter(pk=pid).first() if pid.isdigit() else None
    if proyecto is None:
        return render(request, "operaciones/elegir_proyecto.html", {
            "form": ElegirProyectoForm(proyectos_visibles=visibles),
            "titulo": _("Registrar materiales recibidos"),
        })
    recepcion = RecepcionMaterial(
        proyecto=proyecto, registrado_por=request.user)
    titulo = _("Materiales recibidos · %(proyecto)s") % {"proyecto": proyecto}
    return _form_recepcion(request, recepcion, titulo)


@requiere_permiso(MODULO, MODIFICACION)
def recepcion_editar(request, pk):
    recepcion = get_object_or_404(
        RecepcionMaterial.objects.filter(proyecto__in=_visibles(request)).select_related("proyecto"), pk=pk
    )
    if recepcion.anulada:
        messages.error(request, _("Una recepción anulada no se puede editar."))
        return redirect("operaciones:materiales_proyecto", pk=recepcion.proyecto_id)
    titulo = _("Editar recepción · %(proyecto)s") % {
        "proyecto": recepcion.proyecto}
    return _form_recepcion(request, recepcion, titulo)


@requiere_permiso(MODULO, MODIFICACION)
@require_POST
def recepcion_anular(request, pk):
    recepcion = get_object_or_404(
        RecepcionMaterial.objects.filter(proyecto__in=_visibles(request)), pk=pk
    )
    form = AnulacionForm(request.POST)
    if recepcion.anulada:
        messages.error(request, _("La recepción ya estaba anulada."))
    elif form.is_valid():
        recepcion.anular(request.user, form.cleaned_data["motivo"])
        messages.success(request, _(
            "Recepción anulada. Ya no cuenta en el contraste."))
    else:
        messages.error(request, "; ".join(form.errors["motivo"]))
    return redirect("operaciones:materiales_proyecto", pk=recepcion.proyecto_id)


# ==============================================================================
# ASISTENCIA Y HORAS (T6)
# ==============================================================================
def _parse_fecha(valor):
    if not valor:
        return timezone.localdate()
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return timezone.localdate()


def _redirect_asistencia(proyecto_id, fecha):
    url = reverse("operaciones:asistencia_proyecto", args=[proyecto_id])
    return redirect(f"{url}?fecha={fecha.isoformat()}")


@requiere_permiso(MODULO_ASISTENCIA, CONSULTA)
def asistencia_proyecto(request, pk):
    proyecto = get_object_or_404(_visibles(request), pk=pk)
    fecha = _parse_fecha(request.GET.get("fecha"))
    contexto = datos_panel_asistencia(proyecto, fecha=fecha)
    contexto["puede_modificar"] = tiene_permiso(
        request.user, MODULO_ASISTENCIA, MODIFICACION)
    return render(request, "operaciones/asistencia_hoy.html", contexto)


@requiere_permiso(MODULO_ASISTENCIA, MODIFICACION)
@require_POST
def asistencia_entrada(request, pk, trabajador_id):
    proyecto = get_object_or_404(_visibles(request), pk=pk)
    trabajador = get_object_or_404(Trabajador, pk=trabajador_id, activo=True)
    form = MarcarHoraForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("Hora o fecha inválida."))
        return _redirect_asistencia(proyecto.pk, timezone.localdate())

    fecha = form.cleaned_data["fecha"]
    hora = form.cleaned_data["hora"]
    registro = Asistencia(
        proyecto=proyecto,
        trabajador=trabajador,
        fecha=fecha,
        hora_entrada=hora,
        registrado_por=request.user,
    )
    try:
        registro.full_clean()
        registro.save()
        messages.success(
            request,
            _("Entrada registrada para %(t)s a las %(h)s.") % {
                "t": trabajador.nombre, "h": hora.strftime("%H:%M"),
            },
        )
    except ValidationError as exc:
        mensajes = [m for lista in exc.message_dict.values() for m in lista]
        messages.error(request, " ".join(mensajes))
    return _redirect_asistencia(proyecto.pk, fecha)


@requiere_permiso(MODULO_ASISTENCIA, MODIFICACION)
@require_POST
def asistencia_salida(request, pk):
    registro = get_object_or_404(
        Asistencia.objects.filter(proyecto__in=_visibles(
            request)).select_related("trabajador", "proyecto"),
        pk=pk,
    )
    if not registro.esta_abierta:
        messages.error(request, _("Este registro ya tiene hora de salida."))
        return _redirect_asistencia(registro.proyecto_id, registro.fecha)

    form = MarcarHoraForm(request.POST)
    if not form.is_valid():
        messages.error(request, _("Hora inválida."))
        return _redirect_asistencia(registro.proyecto_id, registro.fecha)

    registro.hora_salida = form.cleaned_data["hora"]
    try:
        registro.full_clean()
        registro.save(update_fields=["hora_salida"])
        messages.success(
            request,
            _("Salida registrada para %(t)s a las %(h)s (%(hrs)s h).") % {
                "t": registro.trabajador.nombre,
                "h": registro.hora_salida.strftime("%H:%M"),
                "hrs": registro.horas,
            },
        )
    except ValidationError as exc:
        mensajes = [m for lista in exc.message_dict.values() for m in lista]
        messages.error(request, " ".join(mensajes))
    return _redirect_asistencia(registro.proyecto_id, registro.fecha)


@requiere_permiso(MODULO_ASISTENCIA, MODIFICACION)
def asistencia_editar(request, pk):
    registro = get_object_or_404(
        Asistencia.objects.filter(proyecto__in=_visibles(
            request)).select_related("trabajador", "proyecto"),
        pk=pk,
    )
    form = AsistenciaEditarForm(request.POST or None, instance=registro)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Registro de asistencia actualizado."))
        return _redirect_asistencia(registro.proyecto_id, registro.fecha)
    return render(request, "operaciones/asistencia_editar.html", {
        "form": form,
        "registro": registro,
        "proyecto": registro.proyecto,
    })


@requiere_permiso(MODULO_ASISTENCIA, MODIFICACION)
@require_POST
def asistencia_eliminar(request, pk):
    registro = get_object_or_404(
        Asistencia.objects.filter(proyecto__in=_visibles(
            request)).select_related("trabajador"),
        pk=pk,
    )
    proyecto_id = registro.proyecto_id
    fecha = registro.fecha
    nombre = registro.trabajador.nombre
    registro.delete()
    messages.success(request, _(
        "Registro de asistencia de %(t)s eliminado.") % {"t": nombre})
    return _redirect_asistencia(proyecto_id, fecha)


# ==============================================================================
# CRUD DE TRABAJADORES (T6)
# ==============================================================================
@requiere_permiso(MODULO_ASISTENCIA, CONSULTA)
def trabajadores_lista(request):
    q = (request.GET.get("q") or "").strip()
    solo_activos = request.GET.get("todos") != "1"
    trabajadores = Trabajador.objects.select_related("cargo").all()
    if solo_activos:
        trabajadores = trabajadores.filter(activo=True)
    if q:
        trabajadores = trabajadores.filter(
            Q(nombre__icontains=q)
            | Q(documento__icontains=q)
            | Q(telefono__icontains=q)
            | Q(cargo__nombre__icontains=q)
        )
    return render(request, "operaciones/asistencia_trabajadores.html", {
        "trabajadores": trabajadores,
        "busqueda": q,
        "solo_activos": solo_activos,
        "puede_modificar": tiene_permiso(request.user, MODULO_ASISTENCIA, MODIFICACION),
    })


@requiere_permiso(MODULO_ASISTENCIA, MODIFICACION)
def trabajador_crear(request):
    form = TrabajadorForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        trabajador = form.save()
        messages.success(request, _("Trabajador '%(n)s' creado.") %
                         {"n": trabajador.nombre})
        return redirect("operaciones:trabajadores_lista")
    return render(request, "operaciones/asistencia_trabajador_form.html", {
        "form": form,
        "titulo": _("Nuevo trabajador"),
    })


@requiere_permiso(MODULO_ASISTENCIA, MODIFICACION)
def trabajador_editar(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)
    form = TrabajadorForm(request.POST or None, instance=trabajador)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Trabajador '%(n)s' actualizado.") % {
                         "n": trabajador.nombre})
        return redirect("operaciones:trabajadores_lista")
    return render(request, "operaciones/asistencia_trabajador_form.html", {
        "form": form,
        "titulo": _("Editar trabajador"),
        "trabajador": trabajador,
    })


@requiere_permiso(MODULO_ASISTENCIA, MODIFICACION)
@require_POST
def trabajador_toggle_activo(request, pk):
    trabajador = get_object_or_404(Trabajador, pk=pk)
    trabajador.activo = not trabajador.activo
    trabajador.save(update_fields=["activo"])
    estado = _("activado") if trabajador.activo else _("desactivado")
    messages.success(request, _("Trabajador '%(n)s' %(e)s.") %
                     {"n": trabajador.nombre, "e": estado})
    return redirect("operaciones:trabajadores_lista")
