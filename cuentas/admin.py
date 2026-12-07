from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import PermisoModulo, Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Rol", {"fields": ("rol",)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Rol", {"fields": ("rol",)}),)
    list_display = ("username", "email", "rol", "is_active")


admin.site.register(PermisoModulo)
