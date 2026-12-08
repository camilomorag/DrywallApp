from django import template

from cuentas.traducciones import nombre_rol as _nombre_rol

register = template.Library()


@register.filter
def nombre_rol(rol):
    """{{ usuario.rol|nombre_rol }} -> nombre del rol traducido al idioma activo."""
    return _nombre_rol(rol)
