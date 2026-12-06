from django.contrib.auth.models import AbstractUser
from django.db import models


class Usuario(AbstractUser):
    class Rol(models.TextChoices):
        MASTER = "MASTER", "Master / Superusuario"
        SUPERVISOR = "SUPERVISOR", "Supervisor"
        ADMINISTRADOR = "ADMINISTRADOR", "Administrador"

    rol = models.CharField(max_length=20, choices=Rol.choices, default=Rol.SUPERVISOR)

    @property
    def es_master(self):
        return self.is_superuser or self.rol == self.Rol.MASTER

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.rol = self.Rol.MASTER
        super().save(*args, **kwargs)

    def __str__(self):
        return self.get_full_name() or self.username


class PermisoModulo(models.Model):
    """Una fila por usuario y módulo. Si no hay fila, el usuario no tiene acceso."""

    class Modulo(models.TextChoices):
        PROYECTOS = "proyectos", "Proyectos"
        ASISTENCIA = "asistencia", "Asistencia"
        MATERIALES = "materiales", "Materiales"
        FINANZAS = "finanzas", "Facturas y costos"
        DASHBOARD = "dashboard", "Dashboard"

    class Nivel(models.TextChoices):
        CONSULTA = "consulta", "Solo consulta"
        MODIFICACION = "modificacion", "Modificación"

    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name="permisos")
    modulo = models.CharField(max_length=20, choices=Modulo.choices)
    nivel = models.CharField(max_length=20, choices=Nivel.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["usuario", "modulo"], name="permiso_unico_por_modulo")
        ]

    def __str__(self):
        return f"{self.usuario} - {self.modulo}: {self.nivel}"
