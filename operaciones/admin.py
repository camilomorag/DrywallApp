from django.contrib import admin

from .models import Asistencia, RecepcionItem, RecepcionMaterial, Trabajador

admin.site.register(Trabajador)
admin.site.register(Asistencia)
admin.site.register(RecepcionMaterial)
admin.site.register(RecepcionItem)