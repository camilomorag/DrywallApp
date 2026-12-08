from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import LoginView
from django.db.models import ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .forms import PermisosForm, UsuarioCrearForm, UsuarioEditarForm
from .models import PermisoModulo, Usuario
from .permisos import aplicar_permisos_por_defecto, nivel_de, solo_master


class IngresarView(LoginView):
    template_name = "cuentas/login.html"
    redirect_authenticated_user = True


@solo_master
@require_POST
def usuario_eliminar(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    if usuario.pk == request.user.pk:
        messages.error(request, _("No puedes eliminar tu propio usuario."))
    elif _quedaria_sin_master(usuario, sigue_activo=False, sigue_master=False):
        messages.error(request, _("No puedes eliminar al último Master activo."))
    else:
        nombre = usuario.username
        try:
            usuario.delete()
            messages.success(request, _("Usuario %(nombre)s eliminado.") % {"nombre": nombre})
        except ProtectedError:
            messages.error(
                request,
                _("%(nombre)s tiene registros asociados y no se puede eliminar. "
                  "Desactívalo en su lugar.") % {"nombre": nombre},
            )
    return redirect("cuentas:usuarios_lista")

@login_required
def inicio(request):
    """Pantalla de entrada tras el login: muestra los módulos disponibles según rol."""
    modulos = [
        (etiqueta, nivel_de(request.user, clave))
        for clave, etiqueta in PermisoModulo.Modulo.choices
        if nivel_de(request.user, clave)
    ]
    return render(request, "cuentas/inicio.html", {"modulos": modulos})


# ---- Panel de usuarios (solo Master) ----

def _quedaria_sin_master(usuario, *, sigue_activo, sigue_master):
    """True si el cambio dejaría al sistema sin ningún Master activo."""
    if not usuario.es_master:
        return False
    if sigue_activo and sigue_master:
        return False
    otros = Usuario.objects.exclude(pk=usuario.pk).filter(is_active=True)
    return not any(u.es_master for u in otros)


@solo_master
def usuarios_lista(request):
    return render(request, "cuentas/usuarios_lista.html", {"usuarios": Usuario.objects.select_related("rol").order_by("username")})


@solo_master
def usuario_crear(request):
    form = UsuarioCrearForm(request.POST or None)
    if form.is_valid():
        usuario = form.save()
        aplicar_permisos_por_defecto(usuario)
        messages.success(
            request,
            _("Usuario %(usuario)s creado con los permisos de su rol.") % {"usuario": usuario.username},
        )
        return redirect("cuentas:usuario_permisos", pk=usuario.pk)
    return render(request, "cuentas/usuario_form.html", {"form": form, "titulo": _("Nuevo usuario")})


@solo_master
def usuario_editar(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    era_master = usuario.es_master  # leer antes: el formulario modifica la instancia al validar
    form = UsuarioEditarForm(request.POST or None, instance=usuario)
    if form.is_valid():
        nuevo = form.save(commit=False)
        sigue_master = nuevo.rol_id == Usuario.Rol.MASTER or nuevo.is_superuser
        if era_master and not (nuevo.is_active and sigue_master) and not Usuario.objects.exclude(
            pk=usuario.pk
        ).filter(is_active=True).filter(Q(rol=Usuario.Rol.MASTER) | Q(is_superuser=True)).exists():
            form.add_error(None, _("No puedes dejar al sistema sin un Master activo."))
        else:
            nuevo.save()
            messages.success(request, _("Usuario actualizado."))
            return redirect("cuentas:usuarios_lista")
    titulo = _("Editar %(usuario)s") % {"usuario": usuario.username}
    return render(request, "cuentas/usuario_form.html", {"form": form, "titulo": titulo, "usuario": usuario})


@solo_master
@require_POST
def usuario_toggle_activo(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    if _quedaria_sin_master(usuario, sigue_activo=not usuario.is_active, sigue_master=True):
        messages.error(request, _("No puedes desactivar al último Master activo."))
    else:
        usuario.is_active = not usuario.is_active
        usuario.save(update_fields=["is_active"])
        if usuario.is_active:
            texto = _("%(usuario)s activado.")
        else:
            texto = _("%(usuario)s desactivado.")
        messages.success(request, texto % {"usuario": usuario.username})
    return redirect("cuentas:usuarios_lista")


@solo_master
def usuario_password(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    form = SetPasswordForm(usuario, request.POST or None)
    if form.is_valid():
        form.save()
        messages.success(request, _("Contraseña restablecida."))
        return redirect("cuentas:usuarios_lista")
    titulo = _("Contraseña de %(usuario)s") % {"usuario": usuario.username}
    return render(request, "cuentas/usuario_form.html", {"form": form, "titulo": titulo, "usuario": usuario})


@solo_master
def usuario_permisos(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    if request.method == "POST" and "restaurar" in request.POST:
        aplicar_permisos_por_defecto(usuario)
        messages.success(request, _("Permisos restaurados a los valores por defecto del rol."))
        return redirect("cuentas:usuario_permisos", pk=pk)
    form = PermisosForm(request.POST or None, usuario=usuario)
    if form.is_valid():
        form.guardar(usuario)
        messages.success(request, _("Permisos guardados."))
        return redirect("cuentas:usuarios_lista")
    return render(request, "cuentas/usuario_permisos.html", {"form": form, "usuario": usuario})
