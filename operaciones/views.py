from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from cuentas.permisos import (
    CONSULTA, MODIFICACION, proyectos_visibles, requiere_permiso, tiene_permiso,
)

from .forms import AnulacionForm, ElegirProyectoForm, RecepcionForm, RecepcionItemFormSet
from .models import RecepcionMaterial
from .services import datos_panel

MODULO = "materiales"


def _visibles(request):
    return proyectos_visibles(request.user)


@requiere_permiso(MODULO, CONSULTA)
def materiales_proyecto(request, pk):
    proyecto = get_object_or_404(_visibles(request), pk=pk)
    contexto = datos_panel(proyecto)
    contexto["puede_modificar"] = tiene_permiso(request.user, MODULO, MODIFICACION)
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
    if proyecto is None:  # paso 1: elegir proyecto (de él dependen los materiales)
        return render(request, "operaciones/elegir_proyecto.html", {
            "form": ElegirProyectoForm(proyectos_visibles=visibles),
            "titulo": _("Registrar materiales recibidos"),
        })
    recepcion = RecepcionMaterial(proyecto=proyecto, registrado_por=request.user)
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
    titulo = _("Editar recepción · %(proyecto)s") % {"proyecto": recepcion.proyecto}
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
        messages.success(request, _("Recepción anulada. Ya no cuenta en el contraste."))
    else:
        messages.error(request, "; ".join(form.errors["motivo"]))
    return redirect("operaciones:materiales_proyecto", pk=recepcion.proyecto_id)