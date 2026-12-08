"""Traducción de los nombres de rol.

Los roles viven en la base de datos (cuentas.Rol) y su nombre se puede editar, así que
makemessages no los ve. Aquí se declaran los nombres que vienen de fábrica
(migración 0003_cargar_roles): si el nombre guardado sigue siendo el de fábrica se
muestra traducido; si alguien lo renombró, se respeta tal cual.
"""
from django.utils.translation import gettext_lazy as _

NOMBRES_DE_FABRICA = {
    "MASTER": ("Master / Superusuario", _("Master / Superusuario")),
    "SUPERVISOR": ("Supervisor", _("Supervisor")),
    "ADMINISTRADOR": ("Administrador", _("Administrador")),
}


def nombre_rol(rol):
    """Nombre del rol en el idioma activo (acepta un Rol o None)."""
    if rol is None:
        return ""
    de_fabrica = NOMBRES_DE_FABRICA.get(rol.codigo)
    if de_fabrica and rol.nombre == de_fabrica[0]:
        return str(de_fabrica[1])
    return rol.nombre
