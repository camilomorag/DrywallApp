from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

CENTAVOS = Decimal("0.01")


class Proveedor(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    documento = models.CharField(_("NIT / documento"), max_length=40, blank=True)
    contacto = models.CharField(max_length=120, blank=True)
    telefono = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name_plural = _("proveedores")

    def __str__(self):
        return self.nombre


def _ruta_factura(instance, filename):
    return f"facturas/{timezone.now():%Y/%m}/{filename}"


class Factura(models.Model):
    proyecto = models.ForeignKey("proyectos.Proyecto", on_delete=models.PROTECT, related_name="facturas")
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="facturas")
    numero = models.CharField(_("número de factura"), max_length=50)
    fecha = models.DateField(default=timezone.localdate)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=0, editable=False)
    archivo = models.FileField(
        _("PDF o foto de la factura"), upload_to=_ruta_factura, blank=True,
        validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])],
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["proveedor", "numero"],
                name="factura_unica_por_proveedor",
                violation_error_message=_("Ya existe una factura de este proveedor con ese número."),
            )
        ]

    def __str__(self):
        return f"{self.proveedor} · {self.numero}"

    def recalcular_total(self):
        """Suma los totales de los ítems y lo guarda en la factura."""
        suma = self.items.aggregate(t=Sum("total"))["t"] or Decimal("0")
        self.total = suma.quantize(CENTAVOS, rounding=ROUND_HALF_UP)  # SQLite devuelve 12 decimales
        self.save(update_fields=["total"])
        return self.total


class FacturaItem(models.Model):
    factura = models.ForeignKey(Factura, on_delete=models.CASCADE, related_name="items")
    material = models.ForeignKey(
        "proyectos.PresupuestoMaterial", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="facturas_items",
        verbose_name=_("material del presupuesto"),
    )
    descripcion = models.CharField(max_length=250, blank=True)
    cantidad = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    precio_unitario = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    total = models.DecimalField(max_digits=14, decimal_places=2, default=0, editable=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.descripcion or self.material} x {self.cantidad}"

    def calcular_total(self):
        cantidad = Decimal(str(self.cantidad))
        precio = Decimal(str(self.precio_unitario))
        return (cantidad * precio).quantize(CENTAVOS, rounding=ROUND_HALF_UP)

    def save(self, *args, **kwargs):
        if self.material_id and not self.descripcion:
            self.descripcion = str(self.material)[:250]
        self.total = self.calcular_total()
        super().save(*args, **kwargs)

class PagoManoObra(models.Model):
    proyecto = models.ForeignKey("proyectos.Proyecto", on_delete=models.PROTECT, related_name="pagos_mano_obra")
    fecha = models.DateField(default=timezone.localdate)
    monto = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    descripcion = models.CharField(_("descripción / periodo"), max_length=250, blank=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = _("pago de mano de obra")
        verbose_name_plural = _("pagos de mano de obra")

    def __str__(self):
        return f"{self.proyecto} · {self.fecha} · {self.monto}"


class PresupuestoManoObra(models.Model):
    """Monto presupuestado para mano de obra de un proyecto (uno por proyecto)."""

    proyecto = models.OneToOneField(
        "proyectos.Proyecto", on_delete=models.CASCADE, related_name="presupuesto_mano_obra"
    )
    monto = models.DecimalField(
        _("presupuesto de mano de obra"), max_digits=14, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )

    def __str__(self):
        return f"{self.proyecto}: {self.monto}"