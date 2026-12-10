from django import forms
from django.core.validators import FileExtensionValidator


class ImportarPresupuestoForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo Excel del presupuesto (.xlsx)",
        validators=[FileExtensionValidator(allowed_extensions=["xlsx"])],
        widget=forms.ClearableFileInput(
            attrs={"class": "form-control", "accept": ".xlsx"}
        ),
        help_text="Sube un archivo .xlsx con las hojas 'Materiales' y 'Mano de Obra'.",
    )
