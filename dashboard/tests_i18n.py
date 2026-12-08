from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from cuentas.models import Usuario
from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import Proyecto

# Requiere locale/en/LC_MESSAGES/django.mo compilado (python manage.py compilemessages).


class DashboardIdiomaTests(TestCase):
    def setUp(self):
        call_command("seed_dashboard", verbosity=0)
        self.admin = Usuario.objects.create_user("adm", password="x", rol_id="ADMINISTRADOR")
        aplicar_permisos_por_defecto(self.admin)
        self.client.force_login(self.admin)

    def idioma(self, codigo):
        self.client.post(reverse("set_language"), {"language": codigo, "next": "/"})

    def test_home_en_ingles(self):
        r = self.client.get(reverse("dashboard:home"))
        self.assertContains(r, "Cerca del límite")
        self.assertContains(r, "Horas")
        self.idioma("en")
        r = self.client.get(reverse("dashboard:home"))
        self.assertContains(r, "Near the limit")
        self.assertContains(r, "Within limit")
        self.assertContains(r, "Hours")
        self.assertContains(r, "Costs")
        self.assertContains(r, "Demo Verde")  # nombre del proyecto: no se traduce

    def test_detalle_en_ingles(self):
        self.idioma("en")
        p = Proyecto.objects.get(nombre="Demo Rojo")
        r = self.client.get(reverse("dashboard:detalle", args=[p.pk]))
        self.assertContains(r, "Dashboard · Demo Rojo")
        self.assertContains(r, "Actual spending")
        self.assertContains(r, "Labor")  # rubro "Mano de obra"
        self.assertContains(r, "Exceeded")
