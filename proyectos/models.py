from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Proyecto(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        PAUSADO = "PAUSADO", "Pausado"
        CERRADO = "CERRADO", "Cerrado"

    nombre = models.CharField("Nombre del proyecto", max_length=150)
    direccion = models.CharField(
        "Edificio / Dirección", max_length=250, blank=True)
    cliente = models.CharField("Cliente", max_length=150, blank=True)
    estado = models.CharField(
        "Estado",
        max_length=10,
        choices=Estado.choices,
        default=Estado.ACTIVO,
    )
    umbral_alerta = models.DecimalField(
        "Umbral de alerta (%)",
        max_digits=5,
        decimal_places=2,
        default=Decimal("90.00"),
        validators=[
            MinValueValidator(Decimal("0.01")),
            MaxValueValidator(Decimal("100.00")),
        ],
        help_text="Porcentaje preventivo para activar alerta amarilla (por defecto 90%).",
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Proyecto"
        verbose_name_plural = "Proyectos"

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
        verbose_name = "Asignación de supervisor"
        verbose_name_plural = "Asignaciones de supervisores"
        constraints = [
            models.UniqueConstraint(
                fields=["proyecto", "usuario"],
                name="asignacion_unica_proyecto_supervisor",
            )
        ]

    def __str__(self):
        return f"{self.usuario} → {self.proyecto}"


class PresupuestoMaterial(models.Model):
    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="materiales_presupuestados",
    )
    codigo = models.CharField(max_length=50, blank=True)
    descripcion = models.CharField(max_length=250)
    unidad = models.CharField(max_length=20, blank=True)
    cantidad_presupuestada = models.DecimalField(
        max_digits=14, decimal_places=2, default=0)
    costo_unitario = models.DecimalField(
        max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ["codigo", "descripcion"]

    def __str__(self):
        return f"{self.codigo} {self.descripcion}".strip()
