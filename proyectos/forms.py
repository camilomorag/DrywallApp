from django import forms
from django.utils.translation import gettext_lazy as _

from cuentas.models import Usuario

from .models import AsignacionSupervisor, Proyecto


class ProyectoForm(forms.ModelForm):
    supervisores = forms.ModelMultipleChoiceField(
        queryset=Usuario.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label=_("Supervisores asignados"),
        help_text=_("Selecciona uno o varios supervisores que tendrán visibilidad sobre este proyecto."),
    )

    class Meta:
        model = Proyecto
        fields = ("nombre", "direccion", "cliente", "estado", "umbral_alerta")
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control", "placeholder": _("Ej. Torre Mirador Fase 2")}),
            "direccion": forms.TextInput(
                attrs={"class": "form-control",
                       "placeholder": _("Ej. 10871 SW 188 St, Miami, FL")}
            ),
            "cliente": forms.TextInput(attrs={"class": "form-control", "placeholder": _("Ej. Constructora Horizonte")}),
            "estado": forms.Select(attrs={"class": "form-select"}),
            "umbral_alerta": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01",
                       "min": "0.01", "max": "100.00"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["supervisores"].queryset = Usuario.objects.filter(
            rol=Usuario.Rol.SUPERVISOR,
            is_active=True,
        ).order_by("first_name", "username")
        if self.instance and self.instance.pk:
            self.fields["supervisores"].initial = Usuario.objects.filter(
                proyectos_asignados__proyecto=self.instance
            )

    def clean_supervisores(self):
        supervisores = self.cleaned_data.get("supervisores")
        if not supervisores:
            raise forms.ValidationError(
                _("Debes asignar al menos un supervisor activo al proyecto.")
            )
        return supervisores

    def guardar_asignaciones(self, proyecto):
        """Sincroniza los supervisores seleccionados en el formulario."""
        seleccionados = set(self.cleaned_data.get(
            "supervisores", []).values_list("pk", flat=True))
        actuales = set(
            AsignacionSupervisor.objects.filter(
                proyecto=proyecto).values_list("usuario_id", flat=True)
        )
        para_eliminar = actuales - seleccionados
        para_crear = seleccionados - actuales

        if para_eliminar:
            AsignacionSupervisor.objects.filter(
                proyecto=proyecto, usuario_id__in=para_eliminar
            ).delete()
        if para_crear:
            AsignacionSupervisor.objects.bulk_create(
                [AsignacionSupervisor(proyecto=proyecto, usuario_id=uid)
                 for uid in para_crear]
            )


class AsignacionSupervisorForm(forms.Form):
    usuario = forms.ModelChoiceField(
        queryset=Usuario.objects.none(),
        label=_("Agregar supervisor"),
        widget=forms.Select(attrs={"class": "form-select"}),
        empty_label=_("Selecciona un supervisor..."),
    )

    def __init__(self, *args, proyecto=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = Usuario.objects.filter(rol=Usuario.Rol.SUPERVISOR, is_active=True)
        if proyecto is not None:
            ya_asignados = proyecto.asignaciones_supervisor.values_list(
                "usuario_id", flat=True)
            qs = qs.exclude(pk__in=ya_asignados)
        self.fields["usuario"].queryset = qs.order_by("first_name", "username")
