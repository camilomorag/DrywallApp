from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "cuentas"

urlpatterns = [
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
