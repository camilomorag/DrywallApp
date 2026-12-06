from django.contrib import admin

from .models import AsignacionSupervisor, Proyecto


class AsignacionSupervisorInline(admin.TabularInline):
    model = AsignacionSupervisor
    extra = 1


@admin.register(Proyecto)
class ProyectoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "edificio_direccion", "cliente",
                    "estado", "umbral_alerta", "creado_en")
    list_filter = ("estado",)
    search_fields = ("nombre", "edificio_direccion", "cliente")
    inlines = [AsignacionSupervisorInline]


@admin.register(AsignacionSupervisor)
class AsignacionSupervisorAdmin(admin.ModelAdmin):
    list_display = ("proyecto", "usuario", "asignado_en")
    list_filter = ("proyecto",)
    search_fields = ("proyecto__nombre", "usuario__username",
                     "usuario__first_name", "usuario__last_name")
