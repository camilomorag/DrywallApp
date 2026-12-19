"""Arma los datos del dashboard. Las plantillas solo pintan lo que devuelve este módulo."""
from decimal import Decimal
from importlib import import_module

from django.db.models import Q
from django.utils.translation import gettext as _

from cuentas.permisos import proyectos_visibles
from finanzas.services import resumen_costos
from proyectos.semaforo import comparar, comparar_material, peor_estado

CLASE_BARRA = {"verde": "bg-success", "amarillo": "bg-warning", "rojo": "bg-danger"}


def _opcional(modulo, nombre):
    """Devuelve la función si ya existe (la tarea de otro compañero); si no, None."""
    try:
        return getattr(import_module(modulo), nombre)
    except (ImportError, AttributeError):
        return None


def _indicador(datos):
    """Añade lo que la plantilla necesita para dibujar la barra."""
    pct = datos["porcentaje"]
    tope = 100 if pct is None else min(pct, Decimal("100"))
    return {**datos, "ancho": int(tope), "clase": CLASE_BARRA[datos["estado"]]}


def indicador_costos(proyecto):
    return _indicador(resumen_costos(proyecto)["total"])


def indicador_horas(proyecto):
    horas = _opcional("operaciones.services", "horas_trabajadas")
    resumen = _opcional("proyectos.services", "resumen_presupuesto")
    if not horas or not resumen:
        return None
    presupuestadas = resumen(proyecto).get("horas")
    if presupuestadas is None:
        return None
    return _indicador(comparar(horas(proyecto), presupuestadas, proyecto.umbral_alerta))


def tabla_materiales(proyecto):
    """Filas por material con faltante/excedente; None si T7 aún no existe."""
    recibidos = _opcional("operaciones.services", "materiales_recibidos")
    if not recibidos:
        return None
    por_material = recibidos(proyecto)
    filas = []
    for m in proyecto.materiales_presupuestados.all():
        datos = comparar_material(
            por_material.get(m.pk, 0), m.cantidad_presupuestada, proyecto.umbral_alerta
        )
        filas.append({"material": m, **datos})
    return filas


def indicador_materiales(proyecto):
    filas = tabla_materiales(proyecto)
    if filas is None:
        return None
    total = comparar(
        sum((f["real"] for f in filas), Decimal("0")),
        sum((f["presupuestado"] for f in filas), Decimal("0")),
        proyecto.umbral_alerta,
    )
    total["estado"] = peor_estado(f["estado"] for f in filas)
    return _indicador(total)


def tarjeta(proyecto):
    indicadores = [
        (_("Horas"), indicador_horas(proyecto)),
        (_("Materiales"), indicador_materiales(proyecto)),
        (_("Costos"), indicador_costos(proyecto)),
    ]
    estado = peor_estado(i["estado"] for _nombre, i in indicadores if i)
    return {"proyecto": proyecto, "estado": estado, "indicadores": indicadores}


def tarjetas(usuario, estado=None, busqueda=None):
    proyectos = proyectos_visibles(usuario)
    busqueda = (busqueda or "").strip()
    if busqueda and hasattr(proyectos, "filter"):
        criterio = Q(nombre__icontains=busqueda)
        sin_numeral = busqueda.lstrip("#").strip()  # acepta "12" o "#12" para buscar por ID
        if sin_numeral.isdigit():
            criterio |= Q(pk=int(sin_numeral))
        proyectos = proyectos.filter(criterio)
    resultado = [tarjeta(p) for p in proyectos]
    if estado:
        resultado = [t for t in resultado if t["estado"] == estado]
    return resultado


def detalle(proyecto):
    return {
        **tarjeta(proyecto),
        "materiales": tabla_materiales(proyecto),
        "costos": resumen_costos(proyecto),
    }