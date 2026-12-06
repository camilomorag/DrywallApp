"""
URL configuration for config project.
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='cuentas:inicio', permanent=False)),
    path('admin/', admin.site.urls),
    path('cuentas/', include('cuentas.urls')),
    path('proyectos/', include('proyectos.urls')),
]
