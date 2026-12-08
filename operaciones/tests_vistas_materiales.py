from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import AsignacionSupervisor, PresupuestoMaterial, Proyecto

from .models import RecepcionItem, RecepcionMaterial
from .services import materiales_recibidos

D = Decimal
Usuario = get_user_model()


def _usuario(username, rol):
    u = Usuario.objects.create_user(username, password="x", rol_id=rol)
    aplicar_permisos_por_defecto(u)
    return u


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = _usuario("admin1", "ADMINISTRADOR")
        cls.admin.permisos.update_or_create(modulo="materiales", defaults={"nivel": "modificacion"})
        cls.proyecto = Proyecto.objects.create(nombre="Torre A")
        cls.otro = Proyecto.objects.create(nombre="Torre B")
        cls.lamina = PresupuestoMaterial.objects.create(
            proyecto=cls.proyecto, codigo="L1", descripcion="Lámina", unidad="u",
            cantidad_presupuestada=D("100"), costo_unitario=D("10"))
        cls.material_b = PresupuestoMaterial.objects.create(
            proyecto=cls.otro, codigo="B1", descripcion="Lámina B", unidad="u",
            cantidad_presupuestada=D("10"), costo_unitario=D("10"))

    def setUp(self):
        self.client.force_login(self.admin)

    def recepcion(self, proyecto=None, material=None, cantidad="5"):
        proyecto = proyecto or self.proyecto
        r = RecepcionMaterial.objects.create(
            proyecto=proyecto, fecha=date(2026, 12, 1), registrado_por=self.admin)
        RecepcionItem.objects.create(
            recepcion=r, material=material or self.lamina, cantidad=D(cantidad))
        return r

    def datos_post(self, items):
        datos = {
            "fecha": "2026-12-02", "lugar": "BODEGA",
            "items-TOTAL_FORMS": len(items), "items-INITIAL_FORMS": 0,
            "items-MIN_NUM_FORMS": 1, "items-MAX_NUM_FORMS": 1000,
        }
        for i, (material, desc, cant) in enumerate(items):
            datos.update({
                f"items-{i}-material": material.pk if material else "",
                f"items-{i}-descripcion": desc,
                f"items-{i}-cantidad": cant,
            })
        return datos

    def url_crear(self, proyecto=None):
        return reverse("operaciones:recepcion_crear") + f"?proyecto={(proyecto or self.proyecto).pk}"

    def fila(self):
        r = self.client.get(reverse("operaciones:materiales_proyecto", args=[self.proyecto.pk]))
        return next(f for f in r.context["contraste"] if f["material"] == self.lamina), r


class RegistrarTests(Base):
    def test_sin_proyecto_pide_elegirlo(self):
        r = self.client.get(reverse("operaciones:recepcion_crear"))
        self.assertContains(r, "Continuar")

    def test_120_sobre_100_muestra_excedente_20_en_rojo(self):
        r = self.client.post(self.url_crear(), self.datos_post([(self.lamina, "", "120")]))
        self.assertEqual(r.status_code, 302)
        fila, resp = self.fila()
        self.assertEqual(fila["excedente"], D("20"))
        self.assertEqual(fila["estado"], "rojo")
        self.assertContains(resp, "table-danger")
        self.assertContains(resp, "Excedido")
        self.assertEqual(RecepcionMaterial.objects.get().registrado_por, self.admin)

    def test_item_libre_aparece_fuera_de_presupuesto(self):
        self.client.post(self.url_crear(), self.datos_post([(None, "Pintura blanca", "3")]))
        _, resp = self.fila()
        self.assertContains(resp, "Pintura blanca")
        self.assertEqual(materiales_recibidos(self.proyecto), {})

    def test_exige_al_menos_un_item(self):
        r = self.client.post(self.url_crear(), self.datos_post([(None, "", "")]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Agrega al menos 1 ítem")
        self.assertEqual(RecepcionMaterial.objects.count(), 0)

    def test_item_sin_material_ni_descripcion_es_error(self):
        r = self.client.post(self.url_crear(), self.datos_post([(None, "", "2")]))
        self.assertContains(r, "Elige un material del presupuesto o escribe una descripción.")

    def test_no_acepta_material_de_otro_proyecto_ni_cantidad_cero(self):
        self.client.post(self.url_crear(), self.datos_post([(self.material_b, "", "1")]))
        self.client.post(self.url_crear(), self.datos_post([(self.lamina, "", "0")]))
        self.assertEqual(RecepcionMaterial.objects.count(), 0)

    def test_editar_cambia_la_cantidad(self):
        rec = self.recepcion(cantidad="5")
        item = rec.items.get()
        datos = {
            "fecha": "2026-12-01", "lugar": "OBRA",
            "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 1,
            "items-MIN_NUM_FORMS": 1, "items-MAX_NUM_FORMS": 1000,
            "items-0-id": item.pk, "items-0-recepcion": rec.pk,
            "items-0-material": self.lamina.pk, "items-0-descripcion": item.descripcion,
            "items-0-cantidad": "30",
        }
        r = self.client.post(reverse("operaciones:recepcion_editar", args=[rec.pk]), datos)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(materiales_recibidos(self.proyecto), {self.lamina.pk: D("30.00")})


class AnularTests(Base):
    def test_anular_excluye_la_recepcion_del_contraste(self):
        rec = self.recepcion(cantidad="120")
        fila, _ = self.fila()
        self.assertEqual(fila["excedente"], D("20"))
        r = self.client.post(reverse("operaciones:recepcion_anular", args=[rec.pk]), {"motivo": "Error de digitación"})
        self.assertEqual(r.status_code, 302)
        rec.refresh_from_db()
        self.assertTrue(rec.anulada)
        self.assertEqual(rec.anulada_por, self.admin)
        fila, resp = self.fila()
        self.assertEqual(fila["excedente"], D("0"))
        self.assertEqual(materiales_recibidos(self.proyecto), {})
        self.assertContains(resp, "Error de digitación")  # sigue en el historial

    def test_anular_sin_motivo_no_hace_nada(self):
        rec = self.recepcion()
        self.client.post(reverse("operaciones:recepcion_anular", args=[rec.pk]), {"motivo": "   "})
        rec.refresh_from_db()
        self.assertFalse(rec.anulada)

    def test_anular_exige_post(self):
        rec = self.recepcion()
        self.assertEqual(self.client.get(reverse("operaciones:recepcion_anular", args=[rec.pk])).status_code, 405)

    def test_recepcion_anulada_no_se_edita(self):
        rec = self.recepcion()
        rec.anular(self.admin, "x")
        r = self.client.get(reverse("operaciones:recepcion_editar", args=[rec.pk]))
        self.assertEqual(r.status_code, 302)


class PermisosTests(Base):
    def supervisor(self, username="sup"):
        sup = _usuario(username, "SUPERVISOR")
        AsignacionSupervisor.objects.create(proyecto=self.proyecto, usuario=sup)
        return sup

    def test_anonimo_va_al_login(self):
        self.client.logout()
        r = self.client.get(reverse("operaciones:materiales_proyecto", args=[self.proyecto.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r["Location"])

    def test_supervisor_solo_ve_sus_proyectos(self):
        self.client.force_login(self.supervisor())
        propio = reverse("operaciones:materiales_proyecto", args=[self.proyecto.pk])
        ajeno = reverse("operaciones:materiales_proyecto", args=[self.otro.pk])
        self.assertEqual(self.client.get(propio).status_code, 200)
        self.assertEqual(self.client.get(ajeno).status_code, 404)

    def test_supervisor_no_registra_ni_anula_en_proyecto_ajeno(self):
        self.client.force_login(self.supervisor())
        rec_ajena = self.recepcion(proyecto=self.otro, material=self.material_b)
        self.assertEqual(self.client.get(reverse("operaciones:recepcion_editar", args=[rec_ajena.pk])).status_code, 404)
        r = self.client.post(reverse("operaciones:recepcion_anular", args=[rec_ajena.pk]), {"motivo": "x"})
        self.assertEqual(r.status_code, 404)
        rec_ajena.refresh_from_db()
        self.assertFalse(rec_ajena.anulada)
        # y en el paso 1 no puede elegir el proyecto ajeno: se le vuelve a pedir
        r = self.client.get(self.url_crear(self.otro))
        self.assertContains(r, "Continuar")

    def test_sin_permiso_recibe_403(self):
        sup = self.supervisor("sup2")
        sup.permisos.filter(modulo="materiales").delete()
        self.client.force_login(sup)
        self.assertEqual(self.client.get(reverse("operaciones:materiales_proyecto", args=[self.proyecto.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("operaciones:recepcion_crear")).status_code, 403)

    def test_consulta_ve_pero_no_modifica(self):
        sup = self.supervisor("sup3")
        sup.permisos.filter(modulo="materiales").update(nivel="consulta")
        rec = self.recepcion()
        self.client.force_login(sup)
        r = self.client.get(reverse("operaciones:materiales_proyecto", args=[self.proyecto.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Registrar materiales recibidos")
        self.assertEqual(self.client.get(reverse("operaciones:recepcion_crear")).status_code, 403)
        self.assertEqual(self.client.post(reverse("operaciones:recepcion_anular", args=[rec.pk]), {"motivo": "x"}).status_code, 403)
        rec.refresh_from_db()
        self.assertFalse(rec.anulada)