from datetime import date, time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import AsignacionSupervisor, Proyecto

from .models import Asistencia, Trabajador
from .services import horas_trabajadas, resumen_horas

D = Decimal
Usuario = get_user_model()


def _usuario(username, rol):
    u = Usuario.objects.create_user(username, password="x", rol_id=rol)
    aplicar_permisos_por_defecto(u)
    return u


class CalculoHorasTests(TestCase):
    def setUp(self):
        self.proyecto = Proyecto.objects.create(nombre="Torre Asistencia", horas_presupuestadas=D("100.00"))
        self.t1 = Trabajador.objects.create(nombre="Carlos Ruiz", documento="123")
        self.t2 = Trabajador.objects.create(nombre="Ana Gómez")

    def test_entrada_y_salida_suman_horas_correctas(self):
        r1 = Asistencia.objects.create(
            proyecto=self.proyecto, trabajador=self.t1, fecha=date(2026, 12, 10),
            hora_entrada=time(7, 30), hora_salida=time(16, 0),
        )
        r2 = Asistencia.objects.create(
            proyecto=self.proyecto, trabajador=self.t2, fecha=date(2026, 12, 10),
            hora_entrada=time(8, 0), hora_salida=time(12, 30),
        )
        self.assertEqual(r1.horas, D("8.50"))
        self.assertEqual(r2.horas, D("4.50"))
        self.assertEqual(horas_trabajadas(self.proyecto), D("13.00"))

    def test_registro_abierto_no_suma_horas(self):
        Asistencia.objects.create(
            proyecto=self.proyecto, trabajador=self.t1, fecha=date(2026, 12, 10),
            hora_entrada=time(8, 0), hora_salida=None,
        )
        self.assertEqual(horas_trabajadas(self.proyecto), D("0.00"))

    def test_no_permite_dos_entradas_abiertas_mismo_dia(self):
        Asistencia.objects.create(
            proyecto=self.proyecto, trabajador=self.t1, fecha=date(2026, 12, 10),
            hora_entrada=time(8, 0), hora_salida=None,
        )
        duplicada = Asistencia(
            proyecto=self.proyecto, trabajador=self.t1, fecha=date(2026, 12, 10),
            hora_entrada=time(9, 0), hora_salida=None,
        )
        with self.assertRaises(ValidationError):
            duplicada.full_clean()

    def test_salida_anterior_o_igual_a_entrada_es_invalida(self):
        invalida = Asistencia(
            proyecto=self.proyecto, trabajador=self.t1, fecha=date(2026, 12, 10),
            hora_entrada=time(14, 0), hora_salida=time(13, 0),
        )
        with self.assertRaises(ValidationError):
            invalida.full_clean()

    def test_superar_horas_presupuestadas_muestra_estado_rojo(self):
        # 11 días x 10 horas = 110 h sobre 100 h presupuestadas
        for dia in range(1, 12):
            Asistencia.objects.create(
                proyecto=self.proyecto, trabajador=self.t1, fecha=date(2026, 12, dia),
                hora_entrada=time(7, 0), hora_salida=time(17, 0),
            )
        res = resumen_horas(self.proyecto)
        self.assertEqual(res["trabajadas"], D("110.00"))
        self.assertEqual(res["estado"], "rojo")
        self.assertEqual(res["excedente"], D("10.00"))


class VistasAsistenciaTests(TestCase):
    def setUp(self):
        self.sup = _usuario("sup_asist", "SUPERVISOR")
        self.sup.permisos.update_or_create(modulo="asistencia", defaults={"nivel": "modificacion"})
        self.proyecto = Proyecto.objects.create(nombre="Obra Norte", horas_presupuestadas=D("10.00"))
        self.otro = Proyecto.objects.create(nombre="Obra Sur")
        AsignacionSupervisor.objects.create(proyecto=self.proyecto, usuario=self.sup)
        self.trabajador = Trabajador.objects.create(nombre="Pedro López")
        self.client.force_login(self.sup)

    def test_supervisor_solo_ve_proyecto_asignado(self):
        r_ok = self.client.get(reverse("operaciones:asistencia_proyecto", args=[self.proyecto.pk]))
        r_no = self.client.get(reverse("operaciones:asistencia_proyecto", args=[self.otro.pk]))
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_no.status_code, 404)

    def test_flujo_entrada_salida_y_semaforo_rojo_en_vista(self):
        url_ent = reverse("operaciones:asistencia_entrada", args=[self.proyecto.pk, self.trabajador.pk])
        r1 = self.client.post(url_ent, {"fecha": "2026-12-10", "hora": "07:00"})
        self.assertEqual(r1.status_code, 302)
        asist = Asistencia.objects.get()

        url_sal = reverse("operaciones:asistencia_salida", args=[asist.pk])
        r2 = self.client.post(url_sal, {"hora": "19:00"})
        self.assertEqual(r2.status_code, 302)
        self.assertEqual(horas_trabajadas(self.proyecto), D("12.00"))

        r3 = self.client.get(reverse("operaciones:asistencia_proyecto", args=[self.proyecto.pk]))
        self.assertContains(r3, "border-danger")
        self.assertContains(r3, "12,00 h")
