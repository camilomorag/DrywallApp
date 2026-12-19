import shutil
import tempfile
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import AsignacionSupervisor, PresupuestoMaterial, Proyecto

from .facturacion import comparar_precios, gasto_materiales
from .models import Factura, FacturaItem, Proveedor
from .services import gasto_real

Usuario = get_user_model()
D = Decimal


def _usuario(username, rol, **extra):
    u = Usuario.objects.create_user(username, password="x", rol_id=rol, **extra)
    aplicar_permisos_por_defecto(u)
    return u


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = _usuario("admin1", "ADMINISTRADOR")
        cls.proyecto = Proyecto.objects.create(nombre="Torre A")
        cls.otro_proyecto = Proyecto.objects.create(nombre="Torre B")
        cls.lamina = PresupuestoMaterial.objects.create(
            proyecto=cls.proyecto, codigo="L1", descripcion="Lámina 1/2", unidad="u",
            cantidad_presupuestada=D("100"), costo_unitario=D("10.00"))
        cls.tornillo = PresupuestoMaterial.objects.create(
            proyecto=cls.proyecto, codigo="T1", descripcion="Tornillos", unidad="caja",
            cantidad_presupuestada=D("50"), costo_unitario=D("4.00"))
        cls.material_b = PresupuestoMaterial.objects.create(
            proyecto=cls.otro_proyecto, codigo="L1", descripcion="Lámina B",
            cantidad_presupuestada=D("10"), costo_unitario=D("10"))
        cls.prov = Proveedor.objects.create(nombre="Ferretería Sol")
        cls.prov2 = Proveedor.objects.create(nombre="Depósito Luna")

    def setUp(self):
        self.client.force_login(self.admin)

    def crear_factura(self, numero="F-1", proveedor=None, proyecto=None, items=()):
        f = Factura.objects.create(
            proyecto=proyecto or self.proyecto, proveedor=proveedor or self.prov,
            numero=numero, fecha=date(2026, 12, 1))
        for material, cant, precio in items:
            FacturaItem.objects.create(
                factura=f, material=material, descripcion="" if material else "Pintura",
                cantidad=D(cant), precio_unitario=D(precio))
        f.recalcular_total()
        return f

    def datos_post(self, items, **extra):
        datos = {
            "proveedor": self.prov.pk, "numero": "F-100", "fecha": "2026-12-02",
            "items-TOTAL_FORMS": len(items), "items-INITIAL_FORMS": 0,
            "items-MIN_NUM_FORMS": 1, "items-MAX_NUM_FORMS": 1000,
        }
        for i, (material, desc, cant, precio) in enumerate(items):
            datos.update({
                f"items-{i}-material": material.pk if material else "",
                f"items-{i}-descripcion": desc,
                f"items-{i}-cantidad": cant, f"items-{i}-precio_unitario": precio,
            })
        datos.update(extra)
        return datos


class UnicidadTests(Base):
    def test_db_rechaza_proveedor_y_numero_repetidos(self):
        self.crear_factura("F-1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Factura.objects.create(proyecto=self.proyecto, proveedor=self.prov, numero="F-1", fecha=date.today())

    def test_mismo_numero_con_otro_proveedor_es_valido(self):
        self.crear_factura("F-1")
        self.crear_factura("F-1", proveedor=self.prov2)
        self.assertEqual(Factura.objects.filter(numero="F-1").count(), 2)

    def test_formulario_muestra_error_claro_y_no_guarda(self):
        self.crear_factura("F-100")
        url = reverse("finanzas:factura_crear") + f"?proyecto={self.proyecto.pk}"
        r = self.client.post(url, self.datos_post([(self.lamina, "", "5", "10")], numero=" f-100 "))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Ya existe una factura de este proveedor con ese número.")
        self.assertEqual(Factura.objects.count(), 1)


class CrearFacturaTests(Base):
    def url(self):
        return reverse("finanzas:factura_crear") + f"?proyecto={self.proyecto.pk}"

    def test_sin_proyecto_pide_elegirlo(self):
        r = self.client.get(reverse("finanzas:factura_crear"))
        self.assertContains(r, "Continuar")

    def test_ingresar_factura_actualiza_gasto_de_materiales(self):
        self.assertEqual(gasto_materiales(self.proyecto), 0)
        r = self.client.post(self.url(), self.datos_post([
            (self.lamina, "", "20", "11.50"), (self.tornillo, "", "3", "4.25"), (None, "Pintura", "2", "30.10"),
        ]))
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["formset"].errors)
        f = Factura.objects.get()
        self.assertEqual(f.total, D("302.95"))  # 230.00 + 12.75 + 60.20
        self.assertEqual(f.creado_por, self.admin)
        self.assertEqual(str(f.total), "302.95")  # sin ceros de más (SQLite devolvía 302.950000000000)
        self.assertEqual(gasto_materiales(self.proyecto).as_tuple().exponent, -2)
        self.assertEqual(gasto_materiales(self.proyecto), D("302.95"))
        self.assertEqual(gasto_real(self.proyecto), {"materiales": D("302.95"), "mano_obra": D("0"), "total": D("302.95")})
        self.assertEqual(gasto_materiales(self.otro_proyecto), 0)

    def test_item_con_material_toma_su_descripcion(self):
        self.client.post(self.url(), self.datos_post([(self.lamina, "", "1", "10")]))
        self.assertEqual(FacturaItem.objects.get().descripcion, "L1 Lámina 1/2")

    def test_no_acepta_material_de_otro_proyecto(self):
        r = self.client.post(self.url(), self.datos_post([(self.material_b, "", "1", "10")]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Factura.objects.count(), 0)

    def test_exige_al_menos_un_item(self):
        datos = self.datos_post([(None, "", "", "")])
        r = self.client.post(self.url(), datos)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Agrega al menos 1 ítem")
        self.assertEqual(Factura.objects.count(), 0)

    def test_item_sin_material_ni_descripcion_es_error(self):
        r = self.client.post(self.url(), self.datos_post([(None, "", "2", "5")]))
        self.assertContains(r, "Elige un material del presupuesto o escribe una descripción.")

    def test_cantidad_debe_ser_positiva(self):
        r = self.client.post(self.url(), self.datos_post([(self.lamina, "", "0", "5")]))
        self.assertEqual(Factura.objects.count(), 0)
        self.assertEqual(r.status_code, 200)

    def test_la_transaccion_no_deja_facturas_a_medias(self):
        self.client.post(self.url(), self.datos_post([(self.lamina, "", "1", "-5")]))
        self.assertEqual(Factura.objects.count(), 0)

    def test_subida_de_archivo_y_validaciones(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        with override_settings(MEDIA_ROOT=tmp):
            ok = SimpleUploadedFile("f.pdf", b"%PDF-1.4 x", content_type="application/pdf")
            r = self.client.post(self.url(), self.datos_post([(self.lamina, "", "1", "10")], archivo=ok))
            self.assertEqual(r.status_code, 302)
            self.assertTrue(Factura.objects.get().archivo.name.endswith("f.pdf"))
            malo = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")
            r = self.client.post(self.url(), self.datos_post([(self.lamina, "", "1", "10")], numero="F-2", archivo=malo))
            self.assertEqual(r.status_code, 200)
            self.assertEqual(Factura.objects.count(), 1)


class EditarYEliminarTests(Base):
    def test_editar_recalcula_total_y_gasto(self):
        f = self.crear_factura("F-1", items=[(self.lamina, "10", "10")])
        item = f.items.get()
        datos = {
            "proveedor": self.prov.pk, "numero": "F-1", "fecha": "2026-12-01",
            "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 1, "items-MIN_NUM_FORMS": 1, "items-MAX_NUM_FORMS": 1000,
            "items-0-id": item.pk, "items-0-factura": f.pk, "items-0-material": self.lamina.pk,
            "items-0-descripcion": item.descripcion, "items-0-cantidad": "10", "items-0-precio_unitario": "12",
        }
        r = self.client.post(reverse("finanzas:factura_editar", args=[f.pk]), datos)
        self.assertEqual(r.status_code, 302)
        f.refresh_from_db()
        self.assertEqual(f.total, D("120.00"))
        self.assertEqual(gasto_materiales(self.proyecto), D("120.00"))

    def test_eliminar_requiere_post_y_baja_el_gasto(self):
        f = self.crear_factura("F-1", items=[(self.lamina, "10", "10")])
        url = reverse("finanzas:factura_eliminar", args=[f.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.assertEqual(gasto_materiales(self.proyecto), 0)

    def test_proveedor_inactivo_no_se_ofrece_pero_se_conserva_al_editar(self):
        f = self.crear_factura("F-1", items=[(self.lamina, "1", "1")])
        self.prov.activo = False
        self.prov.save()
        r = self.client.get(reverse("finanzas:factura_editar", args=[f.pk]))
        self.assertContains(r, "Ferretería Sol")
        r = self.client.get(reverse("finanzas:factura_crear") + f"?proyecto={self.proyecto.pk}")
        self.assertNotContains(r, "Ferretería Sol")


class ListadoTests(Base):
    def setUp(self):
        super().setUp()
        self.f1 = self.crear_factura("A-1", items=[(self.lamina, "1", "10")])
        self.f2 = self.crear_factura("B-1", proveedor=self.prov2, proyecto=self.otro_proyecto, items=[(self.material_b, "1", "20")])
        Factura.objects.filter(pk=self.f2.pk).update(fecha=date(2026, 6, 1))

    def numeros(self, **params):
        r = self.client.get(reverse("finanzas:factura_lista"), params)
        return {f.numero for f in r.context["pagina"]}

    def test_sin_filtros_muestra_todo(self):
        self.assertEqual(self.numeros(), {"A-1", "B-1"})

    def test_filtra_por_proyecto_proveedor_y_fechas(self):
        self.assertEqual(self.numeros(proyecto=self.proyecto.pk), {"A-1"})
        self.assertEqual(self.numeros(proveedor=self.prov2.pk), {"B-1"})
        self.assertEqual(self.numeros(desde="2026-11-01"), {"A-1"})
        self.assertEqual(self.numeros(hasta="2026-07-01"), {"B-1"})
        self.assertEqual(self.numeros(proyecto=self.proyecto.pk, proveedor=self.prov2.pk), set())

    def test_rango_invalido_no_muestra_datos(self):
        self.assertEqual(self.numeros(desde="2026-12-31", hasta="2026-01-01"), set())

    def test_total_filtrado(self):
        r = self.client.get(reverse("finanzas:factura_lista"), {"proyecto": self.proyecto.pk})
        self.assertEqual(r.context["total"], D("10.00"))


class ComparacionTests(Base):
    def test_precio_real_promedio_ponderado_y_estado(self):
        # Lámina presupuestada a 10.00: 10 u a 9 y 30 u a 13 -> (90+390)/40 = 12.00 -> rojo, +2 x 40 = 80 de sobrecosto
        self.crear_factura("F-1", items=[(self.lamina, "10", "9"), (self.lamina, "30", "13"), (None, "5", "7")])
        datos = comparar_precios(self.proyecto)
        fila = next(f for f in datos["filas"] if f["material"] == self.lamina)
        self.assertEqual(fila["cantidad_facturada"], D("40"))
        self.assertEqual(fila["precio_real"], D("12.00"))
        self.assertEqual(fila["diferencia"], D("2.00"))
        self.assertEqual(fila["porcentaje"], D("120.00"))
        self.assertEqual(fila["estado"], "rojo")
        self.assertEqual(fila["sobrecosto"], D("80.00"))
        self.assertEqual(datos["fuera_presupuesto"], D("35.00"))
        self.assertEqual(datos["gasto_materiales"], D("515.00"))
        self.assertEqual(datos["presupuesto_materiales"], D("1200.00"))  # 100*10 + 50*4

    def test_estados_verde_amarillo_y_sin_facturas(self):
        self.crear_factura("F-1", items=[(self.lamina, "1", "8"), (self.tornillo, "1", "3.80")])
        filas = {f["material"].codigo: f for f in comparar_precios(self.proyecto)["filas"]}
        self.assertEqual(filas["L1"]["estado"], "verde")      # 8 < 90% de 10
        self.assertEqual(filas["T1"]["estado"], "amarillo")   # 3.80 >= 90% de 4
        Factura.objects.all().delete()
        filas = comparar_precios(self.proyecto)["filas"]
        self.assertTrue(all(f["precio_real"] is None and f["estado"] is None for f in filas))

    def test_pagina_de_comparacion_responde(self):
        self.crear_factura("F-1", items=[(self.lamina, "10", "12")])
        r = self.client.get(reverse("finanzas:comparacion_precios"), {"proyecto": self.proyecto.pk})
        self.assertContains(r, "Excedido")
        r = self.client.get(reverse("finanzas:comparacion_precios"))
        self.assertContains(r, "Ver comparación")

    def test_comparacion_muestra_mano_obra(self):
        from .models import PagoManoObra
        PagoManoObra.objects.create(proyecto=self.proyecto, monto=D("1500"))
        r = self.client.get(reverse("finanzas:comparacion_precios"), {"proyecto": self.proyecto.pk})
        self.assertEqual(r.context["gasto_mano_obra"], D("1500.00"))
        self.assertContains(r, "Mano de obra")


class ProveedorTests(Base):
    def test_crud_basico(self):
        r = self.client.post(reverse("finanzas:proveedor_crear"), {"nombre": "Nuevo SA", "activo": "on"})
        self.assertEqual(r.status_code, 302)
        p = Proveedor.objects.get(nombre="Nuevo SA")
        self.client.post(reverse("finanzas:proveedor_editar", args=[p.pk]), {"nombre": "Nuevo SAS", "activo": "on"})
        p.refresh_from_db()
        self.assertEqual(p.nombre, "Nuevo SAS")
        self.client.post(reverse("finanzas:proveedor_toggle", args=[p.pk]))
        p.refresh_from_db()
        self.assertFalse(p.activo)

    def test_nombre_duplicado_sin_importar_mayusculas(self):
        r = self.client.post(reverse("finanzas:proveedor_crear"), {"nombre": "ferretería sol", "activo": "on"})
        self.assertContains(r, "Ya existe un proveedor con ese nombre.")


class PermisosTests(Base):
    def test_anonimo_va_al_login(self):
        self.client.logout()
        r = self.client.get(reverse("finanzas:factura_lista"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r["Location"])

    def test_supervisor_sin_modulo_recibe_403(self):
        sup = _usuario("sup", "SUPERVISOR")
        self.client.force_login(sup)
        for nombre in ("factura_lista", "proveedor_lista", "comparacion_precios", "factura_crear"):
            self.assertEqual(self.client.get(reverse(f"finanzas:{nombre}")).status_code, 403, nombre)

    def test_consulta_puede_ver_pero_no_escribir(self):
        lector = _usuario("lector", "ADMINISTRADOR")
        lector.permisos.filter(modulo="finanzas").update(nivel="consulta")
        f = self.crear_factura("F-1", items=[(self.lamina, "1", "1")])
        self.client.force_login(lector)
        self.assertEqual(self.client.get(reverse("finanzas:factura_lista")).status_code, 200)
        self.assertEqual(self.client.get(reverse("finanzas:factura_detalle", args=[f.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("finanzas:factura_crear")).status_code, 403)
        self.assertEqual(self.client.post(reverse("finanzas:factura_eliminar", args=[f.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("finanzas:proveedor_crear"), {"nombre": "X"}).status_code, 403)
        self.assertTrue(Factura.objects.filter(pk=f.pk).exists())

    def test_supervisor_con_finanzas_solo_ve_sus_proyectos(self):
        sup = _usuario("sup2", "SUPERVISOR")
        sup.permisos.create(modulo="finanzas", nivel="modificacion")
        AsignacionSupervisor.objects.create(proyecto=self.proyecto, usuario=sup)
        propia = self.crear_factura("P-1", items=[(self.lamina, "1", "1")])
        ajena = self.crear_factura("Q-1", proyecto=self.otro_proyecto, items=[(self.material_b, "1", "1")])
        self.client.force_login(sup)
        r = self.client.get(reverse("finanzas:factura_lista"))
        self.assertEqual({f.numero for f in r.context["pagina"]}, {"P-1"})
        self.assertEqual(self.client.get(reverse("finanzas:factura_detalle", args=[ajena.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("finanzas:factura_editar", args=[ajena.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("finanzas:factura_crear") + f"?proyecto={self.otro_proyecto.pk}").context.get("formset"), None)

    def test_menu_muestra_finanzas_solo_a_quien_corresponde(self):
        self.assertContains(self.client.get(reverse("cuentas:inicio")), "Proveedores")
        self.client.force_login(_usuario("sup3", "SUPERVISOR"))
        self.assertNotContains(self.client.get(reverse("cuentas:inicio")), "Proveedores")
