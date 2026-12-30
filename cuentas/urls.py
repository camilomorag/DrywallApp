from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LogoutView
from django.urls import path, reverse_lazy

from . import views

app_name = "cuentas"

urlpatterns = [
    path("recuperar/", auth_views.PasswordResetView.as_view(
        template_name="cuentas/recuperar.html",
        email_template_name="cuentas/recuperar_email.txt",
        subject_template_name="cuentas/recuperar_asunto.txt",
        success_url=reverse_lazy("cuentas:recuperar_enviado")), name="recuperar"),
    path("recuperar/enviado/", auth_views.PasswordResetDoneView.as_view(
        template_name="cuentas/recuperar_enviado.html"), name="recuperar_enviado"),
    path("recuperar/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="cuentas/recuperar_nueva.html",
        success_url=reverse_lazy("cuentas:recuperar_listo")), name="recuperar_nueva"),
    path("recuperar/listo/", auth_views.PasswordResetCompleteView.as_view(
        template_name="cuentas/recuperar_listo.html"), name="recuperar_listo"),
    path("usuarios/<int:pk>/eliminar/", views.usuario_eliminar, name="usuario_eliminar"),
    path("login/", views.IngresarView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("", views.inicio, name="inicio"),
    path("usuarios/", views.usuarios_lista, name="usuarios_lista"),
    path("usuarios/nuevo/", views.usuario_crear, name="usuario_crear"),
    path("usuarios/<int:pk>/editar/", views.usuario_editar, name="usuario_editar"),
    path("usuarios/<int:pk>/activar/", views.usuario_toggle_activo, name="usuario_toggle"),
    path("usuarios/<int:pk>/password/", views.usuario_password, name="usuario_password"),
    path("usuarios/<int:pk>/permisos/", views.usuario_permisos, name="usuario_permisos"),
]
