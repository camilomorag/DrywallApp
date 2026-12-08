from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.utils.translation import gettext_lazy as _

from .models import PermisoModulo, Usuario
from .traducciones import nombre_rol

OPCIONES_NIVEL = [("", _("Sin acceso"))] + list(PermisoModulo.Nivel.choices)


class UsuarioCrearForm(UserCreationForm):
    class Meta:
        model = Usuario
        fields = ("username", "first_name", "last_name", "email", "rol")
        labels = {"rol": _("Rol")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rol"].label_from_instance = nombre_rol  # nombres de rol traducidos


class UsuarioEditarForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ("first_name", "last_name", "email", "rol", "is_active")
        labels = {"is_active": _("Activo"), "rol": _("Rol")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rol"].label_from_instance = nombre_rol


class PermisosForm(forms.Form):
    """Un campo por módulo: ninguno / consulta / modificación."""

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        actuales = {p.modulo: p.nivel for p in usuario.permisos.all()} if usuario else {}
        for modulo, etiqueta in PermisoModulo.Modulo.choices:
            self.fields[modulo] = forms.ChoiceField(
                label=etiqueta, choices=OPCIONES_NIVEL, required=False,
                initial=actuales.get(modulo, ""),
            )

    def guardar(self, usuario):
        usuario.permisos.all().delete()
        PermisoModulo.objects.bulk_create(
            PermisoModulo(usuario=usuario, modulo=m, nivel=n)
            for m, n in self.cleaned_data.items() if n
        )
