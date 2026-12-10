from django import forms
from django.forms.models import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from proyectos.models import PresupuestoMaterial

from .models import Asistencia, RecepcionItem, RecepcionMaterial, Trabajador


class BootstrapMixin:
    """Aplica las clases de Bootstrap 5 a todos los campos."""

    def _bootstrap(self):
        for campo in self.fields.values():
            w = campo.widget
            if isinstance(w, forms.CheckboxInput):
                clase = "form-check-input"
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                clase = "form-select"
            else:
                clase = "form-control"
            w.attrs["class"] = f"{w.attrs.get('class', '')} {clase}".strip()


class ElegirProyectoForm(BootstrapMixin, forms.Form):
    proyecto = forms.ModelChoiceField(
        queryset=None, label=_("Proyecto"), empty_label=_("— Elige un proyecto —"))

    def __init__(self, *args, proyectos_visibles, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["proyecto"].queryset = proyectos_visibles
        self._bootstrap()


class RecepcionForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = RecepcionMaterial
        fields = ("fecha", "lugar")
        labels = {"fecha": _("Fecha"), "lugar": _("Lugar")}
        widgets = {"fecha": forms.DateInput(
            attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial["fecha"] = timezone.localdate()
        self._bootstrap()


class RecepcionItemForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = RecepcionItem
        fields = ("material", "descripcion", "cantidad")
        labels = {
            "material": _("Material del presupuesto"),
            "descripcion": _("Descripción"),
            "cantidad": _("Cantidad"),
        }

    def __init__(self, *args, proyecto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["material"].queryset = (
            PresupuestoMaterial.objects.filter(
                proyecto=proyecto).order_by("codigo", "id")
            if proyecto else PresupuestoMaterial.objects.none()
        )
        self.fields["material"].empty_label = _("— fuera de presupuesto —")
        self.fields["descripcion"].widget.attrs["placeholder"] = _(
            "Si no eliges material")
        self._bootstrap()

    def clean(self):
        datos = super().clean()
        if datos and not datos.get("DELETE") and not datos.get("material") and not (datos.get("descripcion") or "").strip():
            raise forms.ValidationError(
                _("Elige un material del presupuesto o escribe una descripción."))
        return datos


class BaseRecepcionItemFormSet(BaseInlineFormSet):
    default_error_messages = {
        **BaseInlineFormSet.default_error_messages,
        "too_few_forms": _("Agrega al menos %(num)d ítem a la recepción."),
    }


RecepcionItemFormSet = inlineformset_factory(
    RecepcionMaterial, RecepcionItem, form=RecepcionItemForm, formset=BaseRecepcionItemFormSet,
    extra=3, min_num=1, validate_min=True, can_delete=True,
)


class AnulacionForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(
        label=_("Motivo de la anulación"), max_length=300,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": _(
            "Debes indicar el motivo de la anulación.")},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrap()

    def clean_motivo(self):
        motivo = self.cleaned_data["motivo"].strip()
        if not motivo:
            raise forms.ValidationError(
                _("Debes indicar el motivo de la anulación."))
        return motivo


# ==============================================================================
# ASISTENCIA Y TRABAJADORES (T6)
# ==============================================================================
class TrabajadorForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Trabajador
        fields = ("nombre", "documento", "activo")
        labels = {
            "nombre": _("Nombre completo"),
            "documento": _("Documento (opcional)"),
            "activo": _("Trabajador activo"),
        }
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": _("Ej. Juan Pérez")}),
            "documento": forms.TextInput(attrs={"placeholder": _("Ej. 1094900123")}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrap()


class MarcarHoraForm(forms.Form):
    fecha = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
    hora = forms.TimeField(required=False, input_formats=["%H:%M", "%H:%M:%S"])

    def clean(self):
        datos = super().clean()
        if not datos.get("fecha"):
            datos["fecha"] = timezone.localdate()
        if not datos.get("hora"):
            datos["hora"] = timezone.localtime().time().replace(
                second=0, microsecond=0)
        return datos


class AsistenciaEditarForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Asistencia
        fields = ("fecha", "hora_entrada", "hora_salida")
        labels = {
            "fecha": _("Fecha"),
            "hora_entrada": _("Hora de entrada"),
            "hora_salida": _("Hora de salida"),
        }
        widgets = {
            "fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "hora_entrada": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "hora_salida": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrap()
