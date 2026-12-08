from django import forms
from django.forms.models import BaseInlineFormSet, inlineformset_factory
from django.utils.translation import gettext_lazy as _

from proyectos.models import PresupuestoMaterial

from .models import Factura, FacturaItem, Proveedor

MAX_ARCHIVO_MB = 10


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


class ProveedorForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ("nombre", "documento", "contacto", "telefono", "email", "activo")
        labels = {
            "nombre": _("Nombre"),
            "contacto": _("Contacto"),
            "telefono": _("Teléfono"),
            "email": _("Correo electrónico"),
            "activo": _("Activo"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrap()

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"].strip()
        duplicado = Proveedor.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk)
        if duplicado.exists():
            raise forms.ValidationError(_("Ya existe un proveedor con ese nombre."))
        return nombre


class FacturaForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Factura
        fields = ("proyecto", "proveedor", "numero", "fecha", "archivo")
        labels = {"proyecto": _("Proyecto"), "proveedor": _("Proveedor"), "fecha": _("Fecha")}
        widgets = {"fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, proyectos_visibles=None, **kwargs):
        super().__init__(*args, **kwargs)
        # El proyecto se elige antes de abrir el formulario y no se cambia después:
        # los materiales de los ítems dependen de él.
        self.fields["proyecto"].disabled = True
        if proyectos_visibles is not None:
            self.fields["proyecto"].queryset = proyectos_visibles
        activos = Proveedor.objects.filter(activo=True)
        if self.instance.pk:  # al editar, conservar el proveedor aunque se haya desactivado
            activos = Proveedor.objects.filter(activo=True) | Proveedor.objects.filter(pk=self.instance.proveedor_id)
        self.fields["proveedor"].queryset = activos.order_by("nombre")
        self.fields["proveedor"].empty_label = _("— Elige un proveedor —")
        self._bootstrap()

    def clean_numero(self):
        # Normalizado para que "f-001 " y "F-001" cuenten como la misma factura.
        return self.cleaned_data["numero"].strip().upper()

    def clean_archivo(self):
        archivo = self.cleaned_data.get("archivo")
        if archivo and hasattr(archivo, "size") and archivo.size > MAX_ARCHIVO_MB * 1024 * 1024:
            raise forms.ValidationError(
                _("El archivo no puede pesar más de %(max)d MB."), params={"max": MAX_ARCHIVO_MB}
            )
        return archivo


class FacturaItemForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = FacturaItem
        fields = ("material", "descripcion", "cantidad", "precio_unitario")
        labels = {
            "material": _("Material del presupuesto"),
            "descripcion": _("Descripción"),
            "cantidad": _("Cantidad"),
            "precio_unitario": _("Precio unitario"),
        }

    def __init__(self, *args, proyecto=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo materiales del presupuesto de ESTE proyecto.
        self.fields["material"].queryset = (
            PresupuestoMaterial.objects.filter(proyecto=proyecto) if proyecto else PresupuestoMaterial.objects.none()
        )
        self.fields["material"].empty_label = _("— fuera de presupuesto —")
        self.fields["descripcion"].widget.attrs["placeholder"] = _("Si no eliges material")
        self._bootstrap()

    def clean(self):
        datos = super().clean()
        if datos and not datos.get("DELETE") and not datos.get("material") and not datos.get("descripcion", "").strip():
            raise forms.ValidationError(_("Elige un material del presupuesto o escribe una descripción."))
        return datos


class BaseFacturaItemFormSet(BaseInlineFormSet):
    default_error_messages = {
        **BaseInlineFormSet.default_error_messages,
        "too_few_forms": _("Agrega al menos %(num)d ítem a la factura."),
    }


FacturaItemFormSet = inlineformset_factory(
    Factura, FacturaItem, form=FacturaItemForm, formset=BaseFacturaItemFormSet,
    extra=3, min_num=1, validate_min=True, can_delete=True,
)


class FiltroFacturasForm(BootstrapMixin, forms.Form):
    proyecto = forms.ModelChoiceField(
        queryset=None, required=False, label=_("Proyecto"), empty_label=_("Todos"))
    proveedor = forms.ModelChoiceField(
        queryset=Proveedor.objects.all(), required=False, label=_("Proveedor"), empty_label=_("Todos"))
    desde = forms.DateField(label=_("Desde"), required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    hasta = forms.DateField(label=_("Hasta"), required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))

    def __init__(self, *args, proyectos_visibles, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["proyecto"].queryset = proyectos_visibles
        self._bootstrap()

    def clean(self):
        datos = super().clean()
        if datos.get("desde") and datos.get("hasta") and datos["desde"] > datos["hasta"]:
            raise forms.ValidationError(_("La fecha «desde» no puede ser posterior a «hasta»."))
        return datos


class ElegirProyectoForm(BootstrapMixin, forms.Form):
    proyecto = forms.ModelChoiceField(
        queryset=None, label=_("Proyecto"), empty_label=_("— Elige un proyecto —"))

    def __init__(self, *args, proyectos_visibles, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["proyecto"].queryset = proyectos_visibles
        self._bootstrap()
