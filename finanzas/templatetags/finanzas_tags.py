from django import template

from cuentas.permisos import tiene_permiso

register = template.Library()


@register.simple_tag(takes_context=True)
def puede_finanzas(context):
    """True si el usuario puede ver el módulo de facturas (para mostrar el menú)."""
    request = context.get("request")
    return bool(request and tiene_permiso(request.user, "finanzas"))
