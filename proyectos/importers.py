"""Importador de presupuestos aprobados desde archivos Excel (.xlsx).

Soporta DOS formatos automáticamente:
1. Formato simple de 2 hojas: 'Materiales' y 'Mano de Obra'.
2. Formato real de estimación Diaza (ej. Little River): hojas por área
   ('Perimeter', 'Amenities', 'Corridor & Tenants', 'Drop Ceiling', 'Units',
   'Shaft', 'Ext. Ceiling') + 'Resumen'.

Política al reimportar un Excel en el mismo proyecto:
- Se actualiza en sitio cualquier material presupuestado que coincida por código
  (o descripción si no tiene código) para preservar relaciones con recepciones
  de materiales ya registradas en `operaciones`.
- Los materiales agregados a mano (origen MANUAL) nunca se eliminan al reimportar.
- Los materiales anteriores del Excel que ya no figuren en el nuevo Excel se eliminan solo
  si no tienen recepciones asociadas; si tienen recepciones registradas, se bloquea
  la eliminación con un mensaje claro para no romper la auditoría.
- Se actualiza `Proyecto.horas_presupuestadas` y `finanzas.PresupuestoManoObra`.
- Cada importación confirmada queda registrada en `ImportacionPresupuesto`
  como historial auditable (archivo, fecha, usuario y totales).
"""
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import openpyxl
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models.deletion import ProtectedError

from finanzas.models import PresupuestoManoObra

from .models import ImportacionPresupuesto, PresupuestoMaterial

CENTAVOS = Decimal("0.01")

# ==============================================================================
# MAPEO FORMATO SIMPLE ('Materiales' y 'Mano de Obra')
# ==============================================================================
CONFIG_EXCEL = {
    "hoja_materiales": {
        "nombres_aceptados": ("materiales", "presupuesto materiales", "insumos"),
        "columnas": {
            "codigo": ("codigo", "cod", "item", "ref", "referencia"),
            "descripcion": ("descripcion", "material", "nombre", "concepto"),
            "unidad": ("unidad", "und", "u.m.", "um"),
            "cantidad": ("cantidad", "cant", "cantidad presupuestada"),
            "costo_unitario": (
                "costo unitario",
                "valor unitario",
                "precio unitario",
                "precio",
                "costo",
            ),
        },
        "obligatorias": ("descripcion", "cantidad", "costo_unitario"),
    },
    "hoja_mano_obra": {
        "nombres_aceptados": ("mano de obra", "mano_obra", "personal", "horas"),
        "columnas": {
            "concepto": ("concepto", "descripcion", "rol", "cargo", "actividad"),
            "horas": ("horas", "horas presupuestadas", "cant horas", "cantidad horas"),
            "costo": ("costo", "costo total", "monto", "valor", "presupuesto"),
        },
        "obligatorias": ("horas", "costo"),
    },
}

# ==============================================================================
# MAPEO FORMATO REAL DIAZA (Little River / Estimaciones multi-hoja)
# ==============================================================================
HOJAS_DIAZA_DETALLE = (
    "perimeter",
    "amenities",
    "corridor & tenants",
    "drop ceiling",
    "units",
    "shaft",
    "ext. ceiling",
)

PALABRAS_LABOR_DIAZA = (
    "labor",
    "lay out",
    "layout",
    "punch out",
    "hanging",
    "finish",
    "caulking",
    "backing labor",
    "insulation labor",
    "instalation",
    "installation",
)


def _normalizar(texto):
    """Normaliza encabezados: minúsculas, sin tildes y sin espacios extra."""
    if texto is None:
        return ""
    s = str(texto).strip().lower()
    s = "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )
    return " ".join(s.split())


def _a_decimal(valor):
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, bool):
        raise InvalidOperation("Booleano no es número")
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    return Decimal(texto)


def _a_decimal_seguro(valor):
    try:
        return _a_decimal(valor)
    except InvalidOperation:
        return None


def _q(valor):
    return Decimal(valor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def _buscar_hoja(wb, nombres_aceptados):
    aceptados = {_normalizar(n) for n in nombres_aceptados}
    for nombre in wb.sheetnames:
        if _normalizar(nombre) in aceptados:
            return wb[nombre]
    return None


def _es_formato_diaza(wb):
    """Detecta si el libro corresponde al formato multi-hoja de estimación Diaza."""
    nombres_norm = {_normalizar(n) for n in wb.sheetnames}
    coincidencias = sum(1 for h in HOJAS_DIAZA_DETALLE if h in nombres_norm)
    return coincidencias >= 2 or "resumen" in nombres_norm


def _detectar_columnas_diaza(ws, max_filas=12):
    mapa = {}
    fila_header = None
    columnas_validas = (
        "name", "lineal feet", "high", "tracks", "studs", "hi hat runner",
        "hi hat channel", "corridor / tenant rippers", "drywall", "rc-1",
        "fire caulking lineal feet", "qty", "units", "cost each", "price each",
        "cost", "ripper labor", "rc-1 material / labor",
        "fire caulking material / labor", "skim coat", "insulation /material",
        "hollow metal frames",
    )
    for r in range(1, min(ws.max_row, max_filas) + 1):
        temp = {}
        for c in range(1, ws.max_column + 1):
            val = _normalizar(ws.cell(r, c).value)
            if val in columnas_validas:
                temp[val] = c
        if "name" in temp and ("cost" in temp or "price each" in temp):
            mapa = temp
            fila_header = r
            break
    return fila_header, mapa


def _es_mano_obra_diaza(nombre):
    n = _normalizar(nombre)
    if "fire caulking top and bottom" in n:
        return False
    return any(p in n for p in PALABRAS_LABOR_DIAZA)


def _obtener_qty_y_costo_diaza(ws, r, cols):
    qty = _a_decimal_seguro(
        ws.cell(r, cols["qty"]).value) if "qty" in cols else None
    if qty is None or qty == 0:
        for alt in ("tracks", "studs", "drywall", "corridor / tenant rippers", "rc-1", "fire caulking lineal feet"):
            if alt in cols:
                v = _a_decimal_seguro(ws.cell(r, cols[alt]).value)
                if v is not None and v != 0:
                    qty = v
                    break

    costo_total_fila = Decimal("0")
    cols_costo = (
        "cost",
        "ripper labor",
        "rc-1 material / labor",
        "fire caulking material / labor",
        "skim coat",
        "insulation /material",
        "hollow metal frames",
    )
    for col_nombre in cols_costo:
        if col_nombre in cols:
            v = _a_decimal_seguro(ws.cell(r, cols[col_nombre]).value)
            if v is not None:
                costo_total_fila += v

    return qty or Decimal("0"), costo_total_fila


def _parsear_formato_diaza(wb, resultado):
    """Extrae y consolida materiales y mano de obra del formato real de Diaza."""
    materiales_map = {}
    mano_obra_map = {}
    hojas_procesadas = 0

    for nombre_hoja_norm in HOJAS_DIAZA_DETALLE:
        ws = next((wb[sh] for sh in wb.sheetnames if _normalizar(
            sh) == nombre_hoja_norm), None)
        if ws is None:
            continue

        fila_hdr, cols = _detectar_columnas_diaza(ws)
        if not fila_hdr:
            continue
        hojas_procesadas += 1

        col_name = cols["name"]
        col_lf = cols.get("lineal feet")
        col_high = cols.get("high")
        col_price = cols.get("price each")
        col_units = cols.get("units")

        bloques = []
        items_actuales = []
        titulo_bloque = ws.title.strip()

        for r in range(fila_hdr + 1, ws.max_row + 1):
            nombre_raw = ws.cell(r, col_name).value
            nombre_str = str(nombre_raw).strip(
            ) if nombre_raw is not None else ""
            n_norm = _normalizar(nombre_str)

            if "material & labor cost" in n_norm or "general conditions" in n_norm:
                break

            qty, costo = _obtener_qty_y_costo_diaza(ws, r, cols)
            lf = _a_decimal_seguro(
                ws.cell(r, col_lf).value) if col_lf else None
            high = _a_decimal_seguro(
                ws.cell(r, col_high).value) if col_high else None
            precio = _a_decimal_seguro(
                ws.cell(r, col_price).value) if col_price else None
            unidad = str(ws.cell(r, col_units).value or "").strip(
            ) if col_units else ""

            if not nombre_str:
                continue

            if n_norm in (_normalizar(ws.title), "total", "totales", "subtotal", "shafts", "exterior ceiling", "drop ceilings corridors"):
                continue

            if nombre_str and costo == 0 and precio is None and (lf is None or high is None):
                if items_actuales:
                    bloques.append(
                        (titulo_bloque, Decimal("1"), items_actuales))
                    items_actuales = []
                titulo_bloque = nombre_str
                continue

            es_cierre_bloque = (
                n_norm == _normalizar(titulo_bloque)
                or "total unit material" in n_norm
                or (
                    precio is None
                    and costo > 0
                    and (
                        "floor" in n_norm
                        or "unit" in n_norm
                        or n_norm in (
                            "a4", "a5", "a6", "a7", "b1", "b2", "b3", "b4",
                            "b5", "b6", "b7", "b8", "b9", "c1", "c2", "c3", "c4", "c5", "s1",
                        )
                    )
                )
            )

            if es_cierre_bloque:
                if items_actuales:
                    mult = lf if (lf is not None and lf > 0) else Decimal("1")
                    bloques.append((titulo_bloque, mult, items_actuales))
                    items_actuales = []
                elif bloques and bloques[-1][0] == titulo_bloque and lf is not None and lf > 1:
                    prev_tit, _, prev_items = bloques[-1]
                    bloques[-1] = (prev_tit, lf, prev_items)
                continue

            if costo > 0 or qty > 0:
                items_actuales.append({
                    "nombre": nombre_str,
                    "unidad": unidad,
                    "qty": qty,
                    "costo": costo,
                    "precio": precio,
                })

        if items_actuales:
            bloques.append((titulo_bloque, Decimal("1"), items_actuales))

        for _tit, mult, items in bloques:
            for it in items:
                costo_real = it["costo"] * mult
                qty_real = it["qty"] * mult
                if costo_real <= 0 and qty_real <= 0:
                    continue
                destino = mano_obra_map if _es_mano_obra_diaza(
                    it["nombre"]) else materiales_map
                clave = (_normalizar(it["nombre"]), _normalizar(it["unidad"]))
                if clave not in destino:
                    destino[clave] = {
                        "nombre": it["nombre"],
                        "unidad": it["unidad"],
                        "cantidad": Decimal("0"),
                        "costo_total": Decimal("0"),
                        "precio_ref": it["precio"],
                    }
                destino[clave]["cantidad"] += qty_real
                destino[clave]["costo_total"] += costo_real

    if hojas_procesadas == 0 or not materiales_map:
        resultado["errores_globales"].append(
            "Se detectó el formato multi-hoja de Diaza, pero no se encontraron filas válidas de materiales."
        )
        return resultado

    # Pasar materiales consolidados a la estructura que espera la vista y el modelo
    for item in sorted(materiales_map.values(), key=lambda x: x["costo_total"], reverse=True):
        cant_q = _q(item["cantidad"])
        if cant_q <= 0:
            cant_q = Decimal("1.00")
        subtotal_q = _q(item["costo_total"])
        costo_unit_q = _q(
            subtotal_q / cant_q) if cant_q > 0 else Decimal("0.00")
        resultado["materiales"].append({
            "codigo": "",
            "descripcion": item["nombre"][:250],
            "unidad": item["unidad"][:20],
            "cantidad": str(cant_q),
            "costo_unitario": str(costo_unit_q),
            "subtotal": str(subtotal_q),
        })

    # Pasar mano de obra consolidada (este formato no trae horas, se dejan en 0.00)
    for item in sorted(mano_obra_map.values(), key=lambda x: x["costo_total"], reverse=True):
        resultado["mano_obra_filas"].append({
            "concepto": item["nombre"][:250],
            "horas": "0.00",
            "costo": str(_q(item["costo_total"])),
        })

    total_mat = sum((Decimal(m["subtotal"])
                    for m in resultado["materiales"]), Decimal("0"))
    total_mo = sum((Decimal(mo["costo"])
                   for mo in resultado["mano_obra_filas"]), Decimal("0"))

    resultado["formato"] = "DIAZA"
    resultado["totales"] = {
        "cantidad_materiales": len(resultado["materiales"]),
        "total_materiales": str(_q(total_mat)),
        "horas_mano_obra": "0.00",
        "costo_mano_obra": str(_q(total_mo)),
        "total_general": str(_q(total_mat + total_mo)),
    }
    resultado["valido"] = len(resultado["materiales"]) > 0
    return resultado


def _mapear_encabezados(ws, config_hoja):
    """Detecta la fila de encabezados (primeras 5 filas) y devuelve {campo: col_idx}."""
    aliases = {
        campo: {_normalizar(alias) for alias in lista}
        for campo, lista in config_hoja["columnas"].items()
    }
    mejor_fila = None
    mejor_mapa = {}

    for row_idx in range(1, min(ws.max_row, 5) + 1):
        mapa = {}
        for col_idx in range(1, ws.max_column + 1):
            val = _normalizar(ws.cell(row=row_idx, column=col_idx).value)
            if not val:
                continue
            for campo, opciones in aliases.items():
                if val in opciones and campo not in mapa:
                    mapa[campo] = col_idx
                    break
        if len(mapa) > len(mejor_mapa):
            mejor_mapa = mapa
            mejor_fila = row_idx

    faltantes = [c for c in config_hoja["obligatorias"] if c not in mejor_mapa]
    return mejor_fila or 1, mejor_mapa, faltantes


def _fila_vacia(ws, row_idx, columnas):
    for col_idx in columnas.values():
        val = ws.cell(row=row_idx, column=col_idx).value
        if val is not None and str(val).strip() != "":
            return False
    return True


def _es_fila_total(texto):
    t = _normalizar(texto)
    return t in {
        "total",
        "totales",
        "subtotal",
        "total general",
        "total materiales",
        "total mano de obra",
    }


def parsear_excel_presupuesto(archivo_obj):
    """Lee y valida un .xlsx sin escribir en base de datos.

    Detecta automáticamente si es el formato simple ('Materiales' / 'Mano de Obra')
    o el formato multi-hoja real de estimación Diaza.
    """
    resultado = {
        "valido": False,
        "formato": "SIMPLE",
        "errores_globales": [],
        "errores_filas": [],
        "materiales": [],
        "mano_obra_filas": [],
        "totales": {
            "cantidad_materiales": 0,
            "total_materiales": "0.00",
            "horas_mano_obra": "0.00",
            "costo_mano_obra": "0.00",
            "total_general": "0.00",
        },
    }

    try:
        wb = openpyxl.load_workbook(archivo_obj, data_only=True)
    except Exception as exc:
        resultado["errores_globales"].append(
            f"No se pudo abrir el archivo Excel (.xlsx). Verifica que no esté corrupto. ({exc})"
        )
        return resultado

    # Si es el formato real de Diaza (multi-hoja), usar el parser especializado
    if _es_formato_diaza(wb):
        return _parsear_formato_diaza(wb, resultado)

    # --- 1. Formato simple: Hoja de Materiales ---
    cfg_mat = CONFIG_EXCEL["hoja_materiales"]
    ws_mat = _buscar_hoja(wb, cfg_mat["nombres_aceptados"])
    if ws_mat is None:
        resultado["errores_globales"].append(
            "Falta la hoja 'Materiales' en el archivo Excel (o las hojas del formato de estimación Diaza)."
        )
    else:
        header_row, mapa, faltantes = _mapear_encabezados(ws_mat, cfg_mat)
        if faltantes:
            resultado["errores_globales"].append(
                f"En la hoja '{ws_mat.title}' faltan columnas obligatorias: {', '.join(faltantes)}."
            )
        else:
            for r in range(header_row + 1, ws_mat.max_row + 1):
                if _fila_vacia(ws_mat, r, mapa):
                    continue
                codigo = (
                    str(ws_mat.cell(r, mapa["codigo"]).value or "").strip()
                    if "codigo" in mapa
                    else ""
                )
                descripcion = str(
                    ws_mat.cell(r, mapa["descripcion"]).value or ""
                ).strip()
                unidad = (
                    str(ws_mat.cell(r, mapa["unidad"]).value or "").strip()
                    if "unidad" in mapa
                    else ""
                )
                raw_cant = ws_mat.cell(r, mapa["cantidad"]).value
                raw_costo = ws_mat.cell(r, mapa["costo_unitario"]).value

                if _es_fila_total(codigo) or _es_fila_total(descripcion):
                    continue

                errores_esta_fila = []
                if not descripcion:
                    errores_esta_fila.append("la descripción es obligatoria")

                try:
                    cantidad = _a_decimal(raw_cant)
                    if cantidad is None or cantidad <= 0:
                        errores_esta_fila.append(
                            "la cantidad debe ser mayor que 0")
                except InvalidOperation:
                    cantidad = None
                    errores_esta_fila.append(
                        f"cantidad inválida ({raw_cant!r})")

                try:
                    costo = _a_decimal(raw_costo)
                    if costo is None or costo < 0:
                        errores_esta_fila.append(
                            "el costo unitario debe ser mayor o igual a 0"
                        )
                except InvalidOperation:
                    costo = None
                    errores_esta_fila.append(
                        f"costo unitario inválido ({raw_costo!r})")

                if errores_esta_fila:
                    resultado["errores_filas"].append({
                        "hoja": ws_mat.title,
                        "fila": r,
                        "mensaje": "; ".join(errores_esta_fila).capitalize() + ".",
                    })
                else:
                    cant_q = _q(cantidad)
                    costo_q = _q(costo)
                    subtotal = _q(cant_q * costo_q)
                    resultado["materiales"].append({
                        "codigo": codigo[:50],
                        "descripcion": descripcion[:250],
                        "unidad": unidad[:20],
                        "cantidad": str(cant_q),
                        "costo_unitario": str(costo_q),
                        "subtotal": str(subtotal),
                    })

            if not resultado["materiales"] and not resultado["errores_filas"]:
                resultado["errores_globales"].append(
                    f"La hoja '{ws_mat.title}' no contiene filas de materiales válidas."
                )

    # --- 2. Formato simple: Hoja de Mano de Obra ---
    cfg_mo = CONFIG_EXCEL["hoja_mano_obra"]
    ws_mo = _buscar_hoja(wb, cfg_mo["nombres_aceptados"])
    if ws_mo is None:
        resultado["errores_globales"].append(
            "Falta la hoja 'Mano de Obra' en el archivo Excel."
        )
    else:
        header_row, mapa, faltantes = _mapear_encabezados(ws_mo, cfg_mo)
        if faltantes:
            resultado["errores_globales"].append(
                f"En la hoja '{ws_mo.title}' faltan columnas obligatorias: {', '.join(faltantes)}."
            )
        else:
            for r in range(header_row + 1, ws_mo.max_row + 1):
                if _fila_vacia(ws_mo, r, mapa):
                    continue
                concepto = (
                    str(ws_mo.cell(r, mapa["concepto"]).value or "").strip()
                    if "concepto" in mapa
                    else f"Mano de obra (fila {r})"
                )
                raw_horas = ws_mo.cell(r, mapa["horas"]).value
                raw_costo = ws_mo.cell(r, mapa["costo"]).value

                if _es_fila_total(concepto):
                    continue

                errores_esta_fila = []
                try:
                    horas = _a_decimal(raw_horas)
                    if horas is None or horas < 0:
                        errores_esta_fila.append(
                            "las horas deben ser mayores o iguales a 0"
                        )
                except InvalidOperation:
                    horas = None
                    errores_esta_fila.append(
                        f"horas inválidas ({raw_horas!r})")

                try:
                    costo = _a_decimal(raw_costo)
                    if costo is None or costo < 0:
                        errores_esta_fila.append(
                            "el costo debe ser mayor o igual a 0"
                        )
                except InvalidOperation:
                    costo = None
                    errores_esta_fila.append(f"costo inválido ({raw_costo!r})")

                if errores_esta_fila:
                    resultado["errores_filas"].append({
                        "hoja": ws_mo.title,
                        "fila": r,
                        "mensaje": "; ".join(errores_esta_fila).capitalize() + ".",
                    })
                else:
                    resultado["mano_obra_filas"].append({
                        "concepto": concepto or f"Mano de obra (fila {r})",
                        "horas": str(_q(horas)),
                        "costo": str(_q(costo)),
                    })

    # --- 3. Totales ---
    total_mat = sum(
        (Decimal(m["subtotal"]) for m in resultado["materiales"]), Decimal("0")
    )
    total_horas = sum(
        (Decimal(mo["horas"])
         for mo in resultado["mano_obra_filas"]), Decimal("0")
    )
    total_mo = sum(
        (Decimal(mo["costo"])
         for mo in resultado["mano_obra_filas"]), Decimal("0")
    )

    resultado["totales"] = {
        "cantidad_materiales": len(resultado["materiales"]),
        "total_materiales": str(_q(total_mat)),
        "horas_mano_obra": str(_q(total_horas)),
        "costo_mano_obra": str(_q(total_mo)),
        "total_general": str(_q(total_mat + total_mo)),
    }
    resultado["valido"] = (
        not resultado["errores_globales"]
        and not resultado["errores_filas"]
        and len(resultado["materiales"]) > 0
    )
    return resultado


def guardar_presupuesto_importado(
    proyecto, datos_parseados, usuario, nombre_archivo="", contenido_bytes=None
):
    """Guarda de forma atómica materiales, horas, mano de obra y el registro de importación."""
    if not datos_parseados.get("valido"):
        raise ValueError(
            "No se puede guardar un presupuesto con errores de validación."
        )

    totales = datos_parseados["totales"]
    total_mat = Decimal(totales["total_materiales"])
    horas_mo = Decimal(totales["horas_mano_obra"])
    costo_mo = Decimal(totales["costo_mano_obra"])

    with transaction.atomic():
        existentes = list(proyecto.materiales_presupuestados.all())
        por_clave = {}
        for m in existentes:
            clave = (
                _normalizar(m.codigo) if m.codigo else "",
                _normalizar(m.descripcion),
            )
            por_clave[clave] = m
            if m.codigo:
                por_clave[(_normalizar(m.codigo), None)] = m

        usados_ids = set()
        for item in datos_parseados["materiales"]:
            cod_norm = _normalizar(item["codigo"])
            desc_norm = _normalizar(item["descripcion"])
            existente = None
            if cod_norm:
                existente = por_clave.get((cod_norm, None))
            if existente is None:
                existente = por_clave.get((cod_norm, desc_norm))

            if existente and existente.pk not in usados_ids:
                existente.codigo = item["codigo"]
                existente.descripcion = item["descripcion"]
                existente.unidad = item["unidad"]
                existente.cantidad_presupuestada = Decimal(item["cantidad"])
                existente.costo_unitario = Decimal(item["costo_unitario"])
                existente.origen = PresupuestoMaterial.Origen.EXCEL
                existente.save()
                usados_ids.add(existente.pk)
            else:
                nuevo = PresupuestoMaterial.objects.create(
                    proyecto=proyecto,
                    codigo=item["codigo"],
                    descripcion=item["descripcion"],
                    unidad=item["unidad"],
                    cantidad_presupuestada=Decimal(item["cantidad"]),
                    costo_unitario=Decimal(item["costo_unitario"]),
                )
                usados_ids.add(nuevo.pk)

        # Los materiales agregados a mano no vienen del Excel: nunca se borran aquí.
        obsoletos = proyecto.materiales_presupuestados.exclude(
            pk__in=usados_ids
        ).filter(origen=PresupuestoMaterial.Origen.EXCEL)
        try:
            obsoletos.delete()
        except ProtectedError as exc:
            raise ValueError(
                "No se pueden eliminar materiales anteriores que ya tienen recepciones registradas en obra/bodega. "
                "Incluye sus códigos en el nuevo Excel para actualizarlos."
            ) from exc

        proyecto.horas_presupuestadas = horas_mo
        proyecto.save(update_fields=["horas_presupuestadas", "actualizado_en"])

        PresupuestoManoObra.objects.update_or_create(
            proyecto=proyecto,
            defaults={"monto": costo_mo},
        )

        importacion = ImportacionPresupuesto(
            proyecto=proyecto,
            nombre_archivo=nombre_archivo[:255],
            usuario=usuario if getattr(
                usuario, "is_authenticated", False) else None,
            cantidad_materiales=int(totales["cantidad_materiales"]),
            total_materiales=total_mat,
            horas_mano_obra=horas_mo,
            costo_mano_obra=costo_mo,
        )
        if contenido_bytes is not None and nombre_archivo:
            importacion.archivo.save(
                nombre_archivo, ContentFile(contenido_bytes), save=False
            )
        importacion.save()
        return importacion
