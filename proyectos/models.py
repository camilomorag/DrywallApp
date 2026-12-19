import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def _ruta_importacion_presupuesto(instance, filename):
    return f"presupuestos/{timezone.now():%Y/%m}/{filename}"


def _ruta_plano(instance, filename):
    # Nombre aleatorio: dos versiones con el mismo nombre nunca se pisan.
    return f"planos/{instance.proyecto_id}/{uuid.uuid4().hex}.pdf"


class Proyecto(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "ACTIVO", _("Activo")
        PAUSADO = "PAUSADO", _("Pausado")
        CERRADO = "CERRADO", _("Cerrado")

    nombre = models.CharField(_("Nombre del proyecto"), max_length=150)
    direccion = models.CharField(
        _("Edificio / Dirección"), max_length=250, blank=True
    )
    cliente = models.CharField(_("Cliente"), max_length=150, blank=True)
    estado = models.CharField(
        _("Estado"),
        max_length=10,
        choices=Estado.choices,
        default=Estado.ACTIVO,
    )
    umbral_alerta = models.DecimalField(
        _("Umbral de alerta (%)"),
        max_digits=5,
        decimal_places=2,
        default=Decimal("90.00"),
        validators=[
            MinValueValidator(Decimal("0.01")),
            MaxValueValidator(Decimal("100.00")),
        ],
        help_text=_(
            "Porcentaje preventivo para activar alerta amarilla (por defecto 90%)."
        ),
    )
    horas_presupuestadas = models.DecimalField(
        _("Horas presupuestadas"),
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = _("Proyecto")
        verbose_name_plural = _("Proyectos")

    def __str__(self):
        return self.nombre


class AsignacionSupervisor(models.Model):
    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="asignaciones_supervisor",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="proyectos_asignados",
    )
    asignado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Asignación de supervisor")
        verbose_name_plural = _("Asignaciones de supervisores")
        constraints = [
            models.UniqueConstraint(
                fields=["proyecto", "usuario"],
                name="asignacion_unica_proyecto_supervisor",
            )
        ]

    def __str__(self):
        return f"{self.usuario} → {self.proyecto}"


class PresupuestoMaterial(models.Model):
    class Origen(models.TextChoices):
        EXCEL = "EXCEL", _("Excel")
        MANUAL = "MANUAL", _("Manual")

    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="materiales_presupuestados",
    )
    codigo = models.CharField(max_length=50, blank=True)
    descripcion = models.CharField(max_length=250)
    unidad = models.CharField(max_length=20, blank=True)
    cantidad_presupuestada = models.DecimalField(
        max_digits=14, decimal_places=2, default=0
    )
    costo_unitario = models.DecimalField(
        max_digits=14, decimal_places=2, default=0
    )
    origen = models.CharField(
        _("Origen"),
        max_length=10,
        choices=Origen.choices,
        default=Origen.EXCEL,
    )

    class Meta:
        ordering = ["codigo", "descripcion"]

    @property
    def subtotal(self):
        return (self.cantidad_presupuestada * self.costo_unitario).quantize(
            Decimal("0.01")
        )

    def __str__(self):
        return f"{self.codigo} {self.descripcion}".strip()


class ImportacionPresupuesto(models.Model):
    """Historial de cargas de Excel de presupuesto aprobado por proyecto."""

    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="importaciones_presupuesto",
    )
    archivo = models.FileField(
        _("Archivo Excel"),
        upload_to=_ruta_importacion_presupuesto,
        blank=True,
    )
    nombre_archivo = models.CharField(
        _("Nombre del archivo"), max_length=255, blank=True
    )
    fecha = models.DateTimeField(_("Fecha de importación"), auto_now_add=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    cantidad_materiales = models.PositiveIntegerField(default=0)
    total_materiales = models.DecimalField(
        max_digits=14, decimal_places=2, default=0
    )
    horas_mano_obra = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    costo_mano_obra = models.DecimalField(
        max_digits=14, decimal_places=2, default=0
    )

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = _("Importación de presupuesto")
        verbose_name_plural = _("Importaciones de presupuesto")

    def __str__(self):
        return (
            f"{self.proyecto} · {self.nombre_archivo or self.archivo.name} "
            f"({self.fecha:%d/%m/%Y})"
        )


class VersionPlano(models.Model):
    """Historial de PDFs (planos) de un proyecto.

    Solo se agregan versiones nuevas: no se editan ni se borran desde la app.
    """

    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="versiones_plano",
    )
    version = models.PositiveIntegerField(_("Versión"), editable=False)
    archivo = models.FileField(_("Archivo PDF"), upload_to=_ruta_plano)
    nombre_archivo = models.CharField(_("Nombre del archivo"), max_length=255)
    tamano_bytes = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    nota = models.CharField(_("Nota"), max_length=250, blank=True)
    subido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    fecha = models.DateTimeField(_("Fecha de subida"), auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        verbose_name = _("Versión de plano")
        verbose_name_plural = _("Versiones de planos")
        constraints = [
            models.UniqueConstraint(
                fields=["proyecto", "version"],
                name="version_plano_unica_por_proyecto",
            )
        ]

    def save(self, *args, **kwargs):
        if not self.version:
            ultima = VersionPlano.objects.filter(proyecto_id=self.proyecto_id).aggregate(
                m=Max("version")
            )["m"]
            self.version = (ultima or 0) + 1
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.proyecto} · v{self.version}"
