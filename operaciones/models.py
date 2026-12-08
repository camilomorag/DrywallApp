from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Trabajador(models.Model):
    nombre = models.CharField(max_length=150)
    documento = models.CharField(max_length=50, blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = _("Trabajador")
        verbose_name_plural = _("Trabajadores")

    def __str__(self):
        return self.nombre


class Asistencia(models.Model):
    proyecto = models.ForeignKey(
        "proyectos.Proyecto", on_delete=models.CASCADE, related_name="asistencias"
    )
    trabajador = models.ForeignKey(
        Trabajador, on_delete=models.PROTECT, related_name="asistencias"
    )
    fecha = models.DateField()
    hora_entrada = models.TimeField()
    hora_salida = models.TimeField(null=True, blank=True)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-fecha", "-hora_entrada"]
        verbose_name = _("Asistencia")
        verbose_name_plural = _("Asistencias")

    def __str__(self):
        return f"{self.trabajador} · {self.fecha}"


class RecepcionMaterial(models.Model):
    class Lugar(models.TextChoices):
        BODEGA = "BODEGA", _("Bodega")
        OBRA = "OBRA", _("Obra")

    proyecto = models.ForeignKey(
        "proyectos.Proyecto", on_delete=models.CASCADE, related_name="recepciones_material"
    )
    fecha = models.DateField()
    lugar = models.CharField(max_length=10, choices=Lugar.choices, default=Lugar.BODEGA)
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )
    # Anulación (T7): una recepción anulada se conserva para auditoría pero no cuenta.
    anulada = models.BooleanField(default=False)
    motivo_anulacion = models.CharField(max_length=300, blank=True)
    anulada_en = models.DateTimeField(null=True, blank=True)
    anulada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = _("Recepción de material")
        verbose_name_plural = _("Recepciones de material")

    def __str__(self):
        return f"{self.proyecto} · {self.fecha} · {self.get_lugar_display()}"

    def anular(self, usuario, motivo):
        motivo = (motivo or "").strip()
        if not motivo:
            raise ValueError("El motivo de anulación es obligatorio.")
        if self.anulada:
            raise ValueError("La recepción ya está anulada.")
        self.anulada = True
        self.motivo_anulacion = motivo
        self.anulada_en = timezone.now()
        self.anulada_por = usuario
        self.save(update_fields=["anulada", "motivo_anulacion", "anulada_en", "anulada_por"])


class RecepcionItem(models.Model):
    recepcion = models.ForeignKey(
        RecepcionMaterial, on_delete=models.CASCADE, related_name="items"
    )
    material = models.ForeignKey(
        "proyectos.PresupuestoMaterial", on_delete=models.PROTECT,
        null=True, blank=True, related_name="recepciones",
    )
    descripcion = models.CharField(max_length=250, blank=True)
    cantidad = models.DecimalField(
        max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )

    class Meta:
        verbose_name = _("Ítem recibido")
        verbose_name_plural = _("Ítems recibidos")

    def __str__(self):
        return f"{self.material or self.descripcion} × {self.cantidad}"

    def save(self, *args, **kwargs):
        if self.material_id and not self.descripcion.strip():
            self.descripcion = f"{self.material.codigo} {self.material.descripcion}"[:250]
        super().save(*args, **kwargs)