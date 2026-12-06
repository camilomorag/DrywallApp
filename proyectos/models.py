"""MÍNIMO de T0 para poder desarrollar T8 (finanzas).

Solo incluye lo que finanzas necesita. Cuando el dueño de T0 mergee los modelos
completos (con PresupuestoManoObra, ImportacionPresupuesto, etc.) este archivo
y su migración se reemplazan por los de T0: los nombres y campos siguen el plan.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models


class Proyecto(models.Model):
    class Estado(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        PAUSADO = "PAUSADO", "Pausado"
        CERRADO = "CERRADO", "Cerrado"

    nombre = models.CharField(max_length=150)
    direccion = models.CharField("edificio / dirección", max_length=250, blank=True)
    cliente = models.CharField(max_length=150, blank=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVO)
    umbral_alerta = models.DecimalField(
        "umbral de alerta (%)", max_digits=5, decimal_places=2, default=Decimal("90")
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class AsignacionSupervisor(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name="asignaciones")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="asignaciones")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["proyecto", "usuario"], name="asignacion_unica")
        ]

    def __str__(self):
        return f"{self.usuario} → {self.proyecto}"


class PresupuestoMaterial(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name="materiales_presupuestados")
    codigo = models.CharField(max_length=50, blank=True)
    descripcion = models.CharField(max_length=250)
    unidad = models.CharField(max_length=20, blank=True)
    cantidad_presupuestada = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    costo_unitario = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ["codigo", "descripcion"]

    def __str__(self):
        return f"{self.codigo} {self.descripcion}".strip()
