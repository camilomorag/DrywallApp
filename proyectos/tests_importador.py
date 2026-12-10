from decimal import Decimal
from io import BytesIO

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from cuentas.models import Usuario
from cuentas.permisos import aplicar_permisos_por_defecto
from finanzas.models import PresupuestoManoObra
from proyectos.importers import parsear_excel_presupuesto
from proyectos.models import ImportacionPresupuesto, PresupuestoMaterial, Proyecto
from proyectos.services import resumen_presupuesto


def _crear_usuario(username, rol):
    u = Usuario.objects.create_user(
        username, password="clave-segura-123", rol_id=rol)
    aplicar_permisos_por_defecto(u)
    return u


def _excel_bytes(materiales, mano_obra, hoja_mat="Materiales", hoja_mo="Mano de Obra"):
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = hoja_mat
    ws1.append(["Código", "Descripción", "Unidad",
               "Cantidad", "Costo Unitario"])
    for fila in materiales:
        ws1.append(fila)

    if hoja_mo:
        ws2 = wb.create_sheet(hoja_mo)
        ws2.append(["Concepto", "Horas", "Costo"])
        for fila in mano_obra:
            ws2.append(fila)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


class ImportadorPresupuestoTests(TestCase):
    def setUp(self):
        self.admin = _crear_usuario("admin_t4", "MASTER")
        self.proyecto = Proyecto.objects.create(nombre="Edificio Prueba T4")
        self.client.force_login(self.admin)

    def test_parsear_excel_valido(self):
        data = _excel_bytes(
            [
                ["MAT-01", "Lámina Drywall 1/2", "UND", 100, 32000],
                ["MAT-02", "Perfil Paral 90", "UND", 50, 18000],
            ],
            [
                ["Instalación Drywall", 120, 4800000],
                ["Masillado y acabado", 40, 1600000],
            ],
        )
        res = parsear_excel_presupuesto(BytesIO(data))
        self.assertTrue(res["valido"])
        self.assertEqual(res["totales"]["cantidad_materiales"], 2)
        self.assertEqual(res["totales"]["total_materiales"], "4100000.00")
        self.assertEqual(res["totales"]["horas_mano_obra"], "160.00")
        self.assertEqual(res["totales"]["costo_mano_obra"], "6400000.00")

    def test_excel_mal_formado_muestra_errores_y_no_guarda(self):
        data = _excel_bytes(
            [["MAT-01", "Lámina", "UND", -5, "no_numero"]],
            [["Instalación", 10, 500]],
        )
        archivo = SimpleUploadedFile(
            "malo.xlsx",
            data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        r = self.client.post(
            reverse("proyectos:importar_presupuesto", args=[self.proyecto.pk]),
            {"archivo": archivo},
        )
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "no se guardó ningún dato")
        self.assertEqual(PresupuestoMaterial.objects.count(), 0)
        self.assertEqual(ImportacionPresupuesto.objects.count(), 0)

    def test_flujo_completo_previsualizar_y_confirmar(self):
        data = _excel_bytes(
            [["MAT-01", "Lámina 1/2", "UND", 10, 500]],
            [["Cuadrilla Drywall", 80, 2000]],
        )
        archivo = SimpleUploadedFile(
            "ok.xlsx",
            data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        url_imp = reverse("proyectos:importar_presupuesto",
                          args=[self.proyecto.pk])
        url_conf = reverse(
            "proyectos:confirmar_importacion_presupuesto", args=[self.proyecto.pk]
        )

        r1 = self.client.post(url_imp, {"archivo": archivo})
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, "Confirmar e importar presupuesto")
        self.assertEqual(PresupuestoMaterial.objects.count(), 0)

        r2 = self.client.post(url_conf)
        self.assertEqual(r2.status_code, 302)

        self.proyecto.refresh_from_db()
        self.assertEqual(self.proyecto.horas_presupuestadas, Decimal("80.00"))
        self.assertEqual(
            PresupuestoMaterial.objects.filter(
                proyecto=self.proyecto).count(), 1
        )
        self.assertEqual(
            PresupuestoManoObra.objects.get(proyecto=self.proyecto).monto,
            Decimal("2000.00"),
        )
        self.assertEqual(
            ImportacionPresupuesto.objects.filter(
                proyecto=self.proyecto).count(), 1
        )

        res = resumen_presupuesto(self.proyecto)
        self.assertEqual(res["horas"], Decimal("80.00"))
        self.assertEqual(res["materiales"], Decimal("5000.00"))
        self.assertEqual(res["mano_obra"], Decimal("2000.00"))
        self.assertEqual(res["total"], Decimal("7000.00"))

    def test_reimportacion_actualiza_existentes_sin_duplicar(self):
        url_imp = reverse("proyectos:importar_presupuesto",
                          args=[self.proyecto.pk])
        url_conf = reverse(
            "proyectos:confirmar_importacion_presupuesto", args=[self.proyecto.pk]
        )
        for cant, horas in ((10, 50), (25, 95)):
            data = _excel_bytes(
                [["MAT-01", "Lámina 1/2", "UND", cant, 500]],
                [["Cuadrilla", horas, 2000]],
            )
            f = SimpleUploadedFile(
                f"v_{cant}.xlsx",
                data,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            self.client.post(url_imp, {"archivo": f})
            self.client.post(url_conf)

        self.assertEqual(
            PresupuestoMaterial.objects.filter(
                proyecto=self.proyecto).count(), 1
        )
        mat = PresupuestoMaterial.objects.get(
            proyecto=self.proyecto, codigo="MAT-01")
        self.assertEqual(mat.cantidad_presupuestada, Decimal("25.00"))
        self.assertEqual(
            ImportacionPresupuesto.objects.filter(
                proyecto=self.proyecto).count(), 2
        )

    def test_supervisor_sin_permiso_recibe_403(self):
        sup = _crear_usuario("sup_t4", "SUPERVISOR")
        self.client.force_login(sup)
        r = self.client.get(
            reverse("proyectos:importar_presupuesto", args=[self.proyecto.pk])
        )
        self.assertEqual(r.status_code, 403)
