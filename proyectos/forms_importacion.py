from django import forms
from django.core.validators import FileExtensionValidator
from django.utils.translation import gettext_lazy as _


class ImportarPresupuestoForm(forms.Form):
    archivo = forms.FileField(
        label=_("Archivo Excel del presupuesto (.xlsx)"),
        validators=[FileExtensionValidator(allowed_extensions=["xlsx"])],
        widget=forms.ClearableFileInput(
            attrs={"class": "form-control", "accept": ".xlsx"}
        ),
        help_text=_(
            "Sube el Excel real de estimación Diaza (Perimeter, Amenities, Units, Resumen, etc.) "
            "o el formato simple con las hojas 'Materiales' y 'Mano de Obra'."
        ),
    )
