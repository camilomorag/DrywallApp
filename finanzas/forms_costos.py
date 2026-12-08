from django import forms
from django.utils.translation import gettext_lazy as _

from .models import PagoManoObra, PresupuestoManoObra


class _BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "form-control")


class PagoManoObraForm(_BootstrapMixin, forms.ModelForm):
    class Meta:
        model = PagoManoObra
        fields = ("fecha", "monto", "descripcion")
        labels = {"fecha": _("Fecha"), "monto": _("Monto")}
        widgets = {"fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class PresupuestoManoObraForm(_BootstrapMixin, forms.ModelForm):
    class Meta:
        model = PresupuestoManoObra
        fields = ("monto",)