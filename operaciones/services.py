from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum
from django.utils import timezone

from proyectos.models import PresupuestoMaterial
from proyectos.semaforo import comparar_material

from .models import Asistencia, RecepcionItem, RecepcionMaterial, Trabajador

CERO = Decimal("0")
DOS = Decimal("0.01")


def _calcular_estado_horas(trabajadas, presupuestadas, umbral):
    """Calcula estado semáforo (verde/amarillo/rojo/sin_datos) usando proyectos.semaforo si existe."""
    if presupuestadas is None or presupuestadas <= 0:
        return "sin_datos"
    try:
        from proyectos.semaforo import calcular_estado
        return calcular_estado(trabajadas, presupuestadas, umbral)
    except (ImportError, TypeError):
        pass
    try:
        from proyectos.semaforo import comparar
        return comparar(trabajadas, presupuestadas, umbral)["estado"]
    except (ImportError, TypeError, KeyError):
        pass

    porcentaje = (trabajadas / presupuestadas) * Decimal("100")
    if trabajadas > presupuestadas:
        return "rojo"
    if porcentaje >= umbral:
        return "amarillo"
    return "verde"


# ==============================================================================
# MATERIALES (T7 - existente)
# ==============================================================================
def _items_vigentes(proyecto):
    """Ítems de recepciones NO anuladas del proyecto."""
    return RecepcionItem.objects.filter(recepcion__proyecto=proyecto, recepcion__anulada=False)


def materiales_recibidos(proyecto):
    """{material_id: Decimal} con lo recibido por material del presupuesto.

    No cuenta recepciones anuladas ni ítems libres (sin material)."""
    filas = (
        _items_vigentes(proyecto)
        .filter(material__isnull=False)
        .values("material_id")
        .annotate(total=Sum("cantidad"))
    )
    return {f["material_id"]: Decimal(str(f["total"])).quantize(DOS) for f in filas}


def fuera_de_presupuesto(proyecto):
    """Ítems recibidos sin material del presupuesto (no anulados)."""
    return (
        _items_vigentes(proyecto)
        .filter(material__isnull=True)
        .select_related("recepcion")
        .order_by("-recepcion__fecha", "-id")
    )


def contraste_materiales(proyecto):
    """Una fila por material presupuestado: {"material": ..., **comparar_material(...)}."""
    recibidos = materiales_recibidos(proyecto)
    filas = []
    for material in PresupuestoMaterial.objects.filter(proyecto=proyecto).order_by("codigo", "id"):
        comp = comparar_material(
            recibidos.get(
                material.pk, CERO), material.cantidad_presupuestada, proyecto.umbral_alerta
        )
        filas.append({"material": material, **comp})
    return filas


def datos_panel(proyecto):
    """Todo lo que necesita el panel de materiales (página y pestaña del proyecto)."""
    return {
        "proyecto": proyecto,
        "contraste": contraste_materiales(proyecto),
        "fuera": fuera_de_presupuesto(proyecto),
        "recepciones": RecepcionMaterial.objects.filter(proyecto=proyecto)
        .select_related("registrado_por", "anulada_por")
        .prefetch_related("items__material"),
    }


# ==============================================================================
# ASISTENCIA Y HORAS (T6)
# ==============================================================================
def horas_trabajadas(proyecto):
    """Suma total de horas trabajadas (registros cerrados) de un proyecto."""
    registros = Asistencia.objects.filter(
        proyecto=proyecto,
        hora_salida__isnull=False,
    ).only("fecha", "hora_entrada", "hora_salida")
    total = sum((r.horas for r in registros), Decimal("0.00"))
    return total.quantize(DOS, rounding=ROUND_HALF_UP)


def resumen_horas(proyecto):
    """Compara horas acumuladas del proyecto vs. horas presupuestadas con semáforo."""
    trabajadas = horas_trabajadas(proyecto)
    presupuestadas = proyecto.horas_presupuestadas
    umbral = proyecto.umbral_alerta
    estado = _calcular_estado_horas(trabajadas, presupuestadas, umbral)

    if presupuestadas is not None and presupuestadas > 0:
        porcentaje = ((trabajadas / presupuestadas) * Decimal("100")).quantize(
            DOS, rounding=ROUND_HALF_UP
        )
        excedente = max(Decimal("0.00"), trabajadas - presupuestadas).quantize(
            DOS, rounding=ROUND_HALF_UP
        )
        restante = max(Decimal("0.00"), presupuestadas - trabajadas).quantize(
            DOS, rounding=ROUND_HALF_UP
        )
    else:
        porcentaje = None
        excedente = Decimal("0.00")
        restante = Decimal("0.00")

    return {
        "trabajadas": trabajadas,
        "presupuestadas": presupuestadas,
        "umbral": umbral,
        "estado": estado,
        "porcentaje": porcentaje,
        "excedente": excedente,
        "restante": restante,
    }


def datos_panel_asistencia(proyecto, fecha=None):
    """Arma el contexto completo para la pantalla 'Asistencia de hoy' de un proyecto."""
    fecha = fecha or timezone.localdate()
    hora_actual = timezone.localtime().strftime("%H:%M")

    trabajadores = list(Trabajador.objects.filter(
        activo=True).order_by("nombre"))
    asistencias_dia = list(
        Asistencia.objects.filter(proyecto=proyecto, fecha=fecha)
        .select_related("trabajador", "registrado_por")
        .order_by("trabajador__nombre", "hora_entrada")
    )

    # Entradas abiertas del día (en cualquier proyecto) para bloquear doble entrada
    abiertas_global = {
        a.trabajador_id: a
        for a in Asistencia.objects.filter(fecha=fecha, hora_salida__isnull=True).select_related("proyecto")
    }

    registros_por_trabajador = {}
    for a in asistencias_dia:
        registros_por_trabajador.setdefault(a.trabajador_id, []).append(a)

    filas_trabajadores = []
    for t in trabajadores:
        abierta = abiertas_global.get(t.pk)
        en_este_proyecto = abierta is not None and abierta.proyecto_id == proyecto.pk
        en_otro_proyecto = abierta is not None and abierta.proyecto_id != proyecto.pk
        regs = registros_por_trabajador.get(t.pk, [])
        horas_dia = sum((r.horas for r in regs), Decimal(
            "0.00")).quantize(DOS, rounding=ROUND_HALF_UP)
        filas_trabajadores.append({
            "trabajador": t,
            "abierta": abierta if en_este_proyecto else None,
            "abierta_otro_proyecto": abierta if en_otro_proyecto else None,
            "registros": regs,
            "horas_dia": horas_dia,
        })

    horas_del_dia = sum((a.horas for a in asistencias_dia), Decimal("0.00")).quantize(
        DOS, rounding=ROUND_HALF_UP
    )

    return {
        "proyecto": proyecto,
        "fecha": fecha,
        "hora_actual": hora_actual,
        "filas_trabajadores": filas_trabajadores,
        "asistencias_dia": asistencias_dia,
        "horas_del_dia": horas_del_dia,
        "resumen_horas": resumen_horas(proyecto),
        "historial_reciente": Asistencia.objects.filter(proyecto=proyecto)
        .select_related("trabajador", "registrado_por")
        .order_by("-fecha", "-hora_entrada")[:25],
    }
