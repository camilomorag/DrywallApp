from django.shortcuts import get_object_or_404, render

from cuentas.permisos import proyectos_visibles, requiere_permiso

from . import services

ESTADOS = ("rojo", "amarillo", "verde")


@requiere_permiso("dashboard", "consulta")
def home(request):
    estado = request.GET.get("estado", "")
    if estado not in ESTADOS:
        estado = ""
    q = request.GET.get("q", "").strip()
    return render(request, "dashboard/home.html", {
        "tarjetas": services.tarjetas(request.user, estado or None, q),
        "estado_actual": estado,
        "q": q,
        "estados": ESTADOS,
    })


@requiere_permiso("dashboard", "consulta")
def detalle(request, pk):
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    return render(request, "dashboard/detalle.html", services.detalle(proyecto))