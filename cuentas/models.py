from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _


class Usuario(AbstractUser):
    class Rol(models.TextChoices):
        MASTER = "MASTER", "Master / Superusuario"
        SUPERVISOR = "SUPERVISOR", "Supervisor"
        ADMINISTRADOR = "ADMINISTRADOR", "Administrador"

    rol = models.ForeignKey(
        "cuentas.Rol", to_field="codigo", on_delete=models.PROTECT,
        default=Rol.SUPERVISOR.value, related_name="usuarios",
    )

    @property
    def es_master(self):
        return self.is_superuser or self.rol_id == self.Rol.MASTER

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.rol_id = self.Rol.MASTER
        super().save(*args, **kwargs)

    def __str__(self):
        return self.get_full_name() or self.username


class PermisoModulo(models.Model):
    """Una fila por usuario y módulo. Si no hay fila, el usuario no tiene acceso."""

    class Modulo(models.TextChoices):
        PROYECTOS = "proyectos", _("Proyectos")
        ASISTENCIA = "asistencia", _("Asistencia")
        MATERIALES = "materiales", _("Materiales")
        FINANZAS = "finanzas", _("Facturas y costos")
        DASHBOARD = "dashboard", _("Dashboard")

    class Nivel(models.TextChoices):
        CONSULTA = "consulta", _("Solo consulta")
        MODIFICACION = "modificacion", _("Modificación")

    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name="permisos")
    modulo = models.CharField(max_length=20, choices=Modulo.choices)
    nivel = models.CharField(max_length=20, choices=Nivel.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["usuario", "modulo"], name="permiso_unico_por_modulo")
        ]

    def __str__(self):
        return f"{self.usuario} - {self.modulo}: {self.nivel}"

class Rol(models.Model):
    """Rol editable. El código es estable (lo guardan los usuarios); el nombre se puede cambiar."""

    codigo = models.CharField(max_length=20, unique=True)
    nombre = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name_plural = _("roles")

    def __str__(self):
        return self.nombre


class RolPermiso(models.Model):
    """Permiso por defecto de un rol en un módulo. Misma forma que PermisoModulo."""

    rol = models.ForeignKey(Rol, on_delete=models.CASCADE, related_name="permisos")
    modulo = models.CharField(max_length=20, choices=PermisoModulo.Modulo.choices)
    nivel = models.CharField(max_length=20, choices=PermisoModulo.Nivel.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["rol", "modulo"], name="permiso_unico_por_rol_y_modulo")
        ]

    def __str__(self):
        return f"{self.rol} - {self.modulo}: {self.nivel}"
