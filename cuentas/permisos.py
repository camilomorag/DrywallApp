"""Control de acceso. Contrato para el resto de apps:

    from cuentas.permisos import requiere_permiso, PermisoRequeridoMixin, proyectos_visibles

    @requiere_permiso("asistencia", "modificacion")
    def mi_vista(request): ...

    class MiVista(PermisoRequeridoMixin, View):
        permiso_modulo = "asistencia"
        permiso_nivel = "consulta"
"""
from functools import wraps

from django.apps import apps
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from .models import PermisoModulo

CONSULTA = PermisoModulo.Nivel.CONSULTA
MODIFICACION = PermisoModulo.Nivel.MODIFICACION
_ORDEN = {CONSULTA: 1, MODIFICACION: 2}

# Permisos que recibe un usuario nuevo según su rol (el Master tiene todo sin filas).
PERMISOS_POR_ROL = {
    "SUPERVISOR": {"asistencia": MODIFICACION, "materiales": MODIFICACION, "proyectos": CONSULTA},
    "ADMINISTRADOR": {"finanzas": MODIFICACION, "dashboard": CONSULTA, "proyectos": CONSULTA},
    "MASTER": {},
}


def tiene_permiso(usuario, modulo, nivel=CONSULTA):
    if not usuario.is_authenticated or not usuario.is_active:
        return False
    if usuario.es_master:
        return True
    fila = usuario.permisos.filter(modulo=modulo).first()
    return bool(fila and _ORDEN[fila.nivel] >= _ORDEN[nivel])


def nivel_de(usuario, modulo):
    """Nivel efectivo del usuario en un módulo: 'modificacion', 'consulta' o ''."""
    if usuario.es_master:
        return MODIFICACION
    fila = usuario.permisos.filter(modulo=modulo).first()
    return fila.nivel if fila else ""


def aplicar_permisos_por_defecto(usuario):
    """Reemplaza la matriz del usuario por la de su rol."""
    usuario.permisos.all().delete()
    PermisoModulo.objects.bulk_create(
        PermisoModulo(usuario=usuario, modulo=m, nivel=n)
        for m, n in PERMISOS_POR_ROL.get(usuario.rol, {}).items()
    )


def requiere_permiso(modulo, nivel=CONSULTA):
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not tiene_permiso(request.user, modulo, nivel):
                raise PermissionDenied
            return vista(request, *args, **kwargs)

        return envoltura

    return decorador


class PermisoRequeridoMixin(LoginRequiredMixin):
    permiso_modulo = None
    permiso_nivel = CONSULTA

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not tiene_permiso(
            request.user, self.permiso_modulo, self.permiso_nivel
        ):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


def solo_master(vista):
    @wraps(vista)
    def envoltura(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.es_master:
            raise PermissionDenied
        return vista(request, *args, **kwargs)

    return envoltura


def proyectos_visibles(usuario):
    """Master y Administrador ven todos; el Supervisor solo los asignados.

    Depende de proyectos.Proyecto y proyectos.AsignacionSupervisor (T0).
    Si aún no existen devuelve una lista vacía.
    """
    try:
        Proyecto = apps.get_model("proyectos", "Proyecto")
        Asignacion = apps.get_model("proyectos", "AsignacionSupervisor")
    except LookupError:
        return []
    if not usuario.is_authenticated:
        return Proyecto.objects.none()
    if usuario.es_master or usuario.rol == "ADMINISTRADOR":
        return Proyecto.objects.all()
    ids = Asignacion.objects.filter(usuario=usuario).values("proyecto_id")
    return Proyecto.objects.filter(pk__in=ids)
