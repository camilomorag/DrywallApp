import tempfile
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from cuentas.models import PermisoModulo, Usuario
from cuentas.permisos import aplicar_permisos_por_defecto

from .importers import guardar_presupuesto_importado
from .models import AsignacionSupervisor, PresupuestoMaterial, Proyecto


def usuario(username, rol):
    u = Usuario.objects.create_user(username, password="clave-segura-123", rol_id=rol)
    aplicar_permisos_por_defecto(u)
    return u


class MaterialesManualesTests(TestCase):
    def setUp(self):
        self.proyecto = Proyecto.objects.create(nombre="Torre Test")
        self.master = usuario("m", "MASTER")
        self.client.force_login(self.master)
        self.datos = {
            "codigo": "A-1", "descripcion": "Tornillo 1 pulgada", "unidad": "ea",
            "cantidad_presupuestada": "10.00", "costo_unitario": "2.25",
        }

    def crear(self, **extra):
        return self.client.post(
            reverse("proyectos:material_crear", args=[self.proyecto.pk]), {**self.datos, **extra}
        )

    def test_crear_material_manual(self):
        r = self.crear()
        self.assertRedirects(r, reverse("proyectos:detalle", args=[self.proyecto.pk]) + "?tab=presupuesto")
        m = self.proyecto.materiales_presupuestados.get()
        self.assertEqual(m.origen, "MANUAL")
        self.assertEqual(m.cantidad_presupuestada, Decimal("10.00"))
        self.assertEqual(m.subtotal, Decimal("22.50"))

    def test_codigo_y_unidad_son_opcionales(self):
        self.crear(codigo="", unidad="")
        self.assertEqual(self.proyecto.materiales_presupuestados.count(), 1)

    def test_rechaza_cantidad_cero_y_costo_negativo(self):
        self.crear(cantidad_presupuestada="0")
        self.crear(costo_unitario="-1")
        self.assertEqual(self.proyecto.materiales_presupuestados.count(), 0)

    def test_rechaza_codigo_duplicado(self):
        self.crear()
        self.crear(descripcion="Otro")
        self.assertEqual(self.proyecto.materiales_presupuestados.count(), 1)

    def test_editar_material(self):
        self.crear()
        m = self.proyecto.materiales_presupuestados.get()
        self.client.post(
            reverse("proyectos:material_editar", args=[self.proyecto.pk, m.pk]),
            {**self.datos, "cantidad_presupuestada": "20"},
        )
        m.refresh_from_db()
        self.assertEqual(m.cantidad_presupuestada, Decimal("20.00"))
        self.assertEqual(m.origen, "MANUAL")

    def test_eliminar_material(self):
        self.crear()
        m = self.proyecto.materiales_presupuestados.get()
        self.client.post(reverse("proyectos:material_eliminar", args=[self.proyecto.pk, m.pk]))
        self.assertEqual(self.proyecto.materiales_presupuestados.count(), 0)

    def test_eliminar_requiere_post(self):
        self.crear()
        m = self.proyecto.materiales_presupuestados.get()
        r = self.client.get(reverse("proyectos:material_eliminar", args=[self.proyecto.pk, m.pk]))
        self.assertEqual(r.status_code, 405)

    def test_no_elimina_si_tiene_facturas(self):
        from finanzas.models import Factura, FacturaItem, Proveedor
        self.crear()
        m = self.proyecto.materiales_presupuestados.get()
        prov = Proveedor.objects.create(nombre="P")
        fac = Factura.objects.create(
            proyecto=self.proyecto, proveedor=prov, numero="1", fecha="2026-01-01",
        )
        FacturaItem.objects.create(factura=fac, material=m, descripcion="x",
                                   cantidad=1, precio_unitario=1)
        self.client.post(reverse("proyectos:material_eliminar", args=[self.proyecto.pk, m.pk]))
        self.assertTrue(PresupuestoMaterial.objects.filter(pk=m.pk).exists())

    def test_boton_visible_para_master(self):
        r = self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]), {"tab": "presupuesto"})
        self.assertContains(r, reverse("proyectos:material_crear", args=[self.proyecto.pk]))

    def test_consulta_no_puede_modificar_ni_ve_botones(self):
        sup = usuario("s", "SUPERVISOR")
        AsignacionSupervisor.objects.create(proyecto=self.proyecto, usuario=sup)
        self.client.force_login(sup)
        url = reverse("proyectos:material_crear", args=[self.proyecto.pk])
        self.assertEqual(self.client.post(url, self.datos).status_code, 403)
        r = self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]), {"tab": "presupuesto"})
        self.assertNotContains(r, url)

    def test_no_se_toca_material_de_otro_proyecto(self):
        otro = Proyecto.objects.create(nombre="Otro")
        m = PresupuestoMaterial.objects.create(proyecto=otro, descripcion="x", origen="MANUAL")
        r = self.client.post(reverse("proyectos:material_eliminar", args=[self.proyecto.pk, m.pk]))
        self.assertEqual(r.status_code, 404)

    def test_formulario_en_ingles(self):
        self.client.cookies["django_language"] = "en"
        r = self.client.get(reverse("proyectos:material_crear", args=[self.proyecto.pk]))
        self.assertContains(r, "Add material")
        self.assertContains(r, "Unit cost")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ReimportarConManualesTests(TestCase):
    def datos(self, items):
        return {
            "valido": True,
            "totales": {"cantidad_materiales": len(items), "total_materiales": "0",
                        "horas_mano_obra": "0", "costo_mano_obra": "0"},
            "materiales": items,
        }

    def item(self, codigo, desc):
        return {"codigo": codigo, "descripcion": desc, "unidad": "ea",
                "cantidad": "1.00", "costo_unitario": "1.00", "subtotal": "1.00"}

    def test_reimportar_no_borra_los_manuales_pero_si_los_obsoletos_del_excel(self):
        p = Proyecto.objects.create(nombre="P")
        u = usuario("m2", "MASTER")
        guardar_presupuesto_importado(p, self.datos([self.item("X1", "Uno"), self.item("X2", "Dos")]), u)
        PresupuestoMaterial.objects.create(proyecto=p, descripcion="A mano", origen="MANUAL")
        guardar_presupuesto_importado(p, self.datos([self.item("X1", "Uno")]), u)
        descs = sorted(p.materiales_presupuestados.values_list("descripcion", flat=True))
        self.assertEqual(descs, ["A mano", "Uno"])
