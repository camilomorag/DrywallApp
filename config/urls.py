from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='cuentas:inicio', permanent=False)),
    path('admin/', admin.site.urls),
    path('cuentas/', include('cuentas.urls')),
    path('proyectos/', include('proyectos.urls')),
    path('finanzas/', include('finanzas.urls')),
    path("dashboard/", include("dashboard.urls")),
    path('operaciones/', include('operaciones.urls')),
]

# Los archivos subidos (facturas) solo se sirven así en desarrollo.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL,
                          document_root=settings.MEDIA_ROOT)
