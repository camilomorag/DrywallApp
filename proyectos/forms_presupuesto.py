from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import PresupuestoMaterial


class MaterialPresupuestoForm(forms.ModelForm):
    """Agrega o edita a mano un material del presupuesto de un proyecto."""

    class Meta:
        model = PresupuestoMaterial
        fields = ("codigo", "descripcion", "unidad", "cantidad_presupuestada", "costo_unitario")
        labels = {
            "codigo": _("Código"),
            "descripcion": _("Descripción"),
            "unidad": _("Unidad"),
            "cantidad_presupuestada": _("Cantidad"),
            "costo_unitario": _("Costo unitario"),
        }
        help_texts = {
            "codigo": _("Opcional."),
            "unidad": _("Opcional. Ej. ea, pza, ft."),
        }
        widgets = {
            "codigo": forms.TextInput(attrs={"class": "form-control"}),
            "descripcion": forms.TextInput(attrs={"class": "form-control", "autofocus": True}),
            "unidad": forms.TextInput(attrs={"class": "form-control"}),
            "cantidad_presupuestada": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0.01"}
            ),
            "costo_unitario": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0"}
            ),
        }

    def __init__(self, *args, proyecto, **kwargs):
        super().__init__(*args, **kwargs)
        self.proyecto = proyecto

    def clean_descripcion(self):
        return self.cleaned_data["descripcion"].strip()

    def clean_cantidad_presupuestada(self):
        valor = self.cleaned_data["cantidad_presupuestada"]
        if valor is None or valor <= Decimal("0"):
            raise forms.ValidationError(_("La cantidad debe ser mayor que 0."))
        return valor

    def clean_costo_unitario(self):
        valor = self.cleaned_data["costo_unitario"]
        if valor is None or valor < Decimal("0"):
            raise forms.ValidationError(_("El costo unitario debe ser mayor o igual a 0."))
        return valor

    def clean(self):
        datos = super().clean()
        codigo = (datos.get("codigo") or "").strip()
        descripcion = datos.get("descripcion") or ""
        datos["codigo"] = codigo
        # Evita duplicados: el importador de Excel identifica los materiales
        # por código (o por descripción si no tienen código).
        otros = self.proyecto.materiales_presupuestados.exclude(pk=self.instance.pk)
        if codigo and otros.filter(codigo__iexact=codigo).exists():
            self.add_error("codigo", _("Ya existe un material con ese código en este proyecto."))
        elif not codigo and descripcion and otros.filter(
            codigo="", descripcion__iexact=descripcion
        ).exists():
            self.add_error("descripcion", _("Ya existe un material con esa descripción en este proyecto."))
        return datos
