import hashlib

from django import forms
from django.core.validators import FileExtensionValidator
from django.utils.translation import gettext_lazy as _

MAX_PLANO_MB = 50


class SubirPlanoForm(forms.Form):
    """Sube un PDF nuevo al historial de planos de un proyecto."""

    archivo = forms.FileField(
        label=_("PDF del plano"),
        validators=[FileExtensionValidator(allowed_extensions=["pdf"])],
        widget=forms.ClearableFileInput(
            attrs={"class": "form-control", "accept": ".pdf,application/pdf"}
        ),
        help_text=_("Solo PDF, máximo 50 MB."),
    )
    nota = forms.CharField(
        label=_("Nota (opcional)"),
        max_length=250,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": _("Ej. Revisión 2: cambios en el eje C"),
            }
        ),
    )

    def __init__(self, *args, proyecto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.proyecto = proyecto
        self.sha256 = ""

    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]
        if archivo.size > MAX_PLANO_MB * 1024 * 1024:
            raise forms.ValidationError(
                _("El archivo no puede pesar más de %(max)d MB."),
                params={"max": MAX_PLANO_MB},
            )
        # La extensión se puede falsear: un PDF de verdad empieza con "%PDF-".
        cabecera = archivo.read(5)
        archivo.seek(0)
        if cabecera != b"%PDF-":
            raise forms.ValidationError(_("El archivo no parece ser un PDF válido."))

        huella = hashlib.sha256()
        for trozo in archivo.chunks():
            huella.update(trozo)
        archivo.seek(0)
        self.sha256 = huella.hexdigest()

        if self.proyecto is not None:
            vigente = self.proyecto.versiones_plano.first()  # orden: -version
            if vigente and vigente.sha256 == self.sha256:
                raise forms.ValidationError(
                    _("Este PDF es idéntico a la versión %(n)d ya subida."),
                    params={"n": vigente.version},
                )
        return archivo
