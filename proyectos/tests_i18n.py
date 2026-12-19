from django.test import TestCase
from django.urls import reverse

from cuentas.models import Usuario
from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import Proyecto

# Requiere locale/en/LC_MESSAGES/django.mo compilado (python manage.py compilemessages).


class ProyectosIdiomaTests(TestCase):
    def setUp(self):
        self.master = Usuario.objects.create_user(
            "ana", password="x", rol_id="MASTER")
        aplicar_permisos_por_defecto(self.master)
        self.proyecto = Proyecto.objects.create(
            nombre="Torre Mirador", cliente="Constructora Horizonte")
        self.client.force_login(self.master)

    def idioma(self, codigo):
        self.client.post(reverse("set_language"), {
                         "language": codigo, "next": "/"})

    def test_lista_en_espanol_y_en_ingles(self):
        r = self.client.get(reverse("proyectos:lista"))
        self.assertContains(r, "Proyectos y edificios")
        self.assertContains(r, "Nuevo proyecto")
        self.idioma("en")
        r = self.client.get(reverse("proyectos:lista"))
        self.assertContains(r, "Projects and buildings")
        self.assertContains(r, "New project")
        self.assertContains(r, "Alert threshold")
        self.assertContains(r, "Active")  # estado traducido (choices lazy)
        self.assertNotContains(r, "Proyectos y edificios")

    def test_contenido_del_usuario_no_se_traduce(self):
        self.idioma("en")
        r = self.client.get(reverse("proyectos:lista"))
        self.assertContains(r, "Torre Mirador")
        self.assertContains(r, "Constructora Horizonte")

    def test_detalle_y_pestanas_en_ingles(self):
        self.idioma("en")
        r = self.client.get(
            reverse("proyectos:detalle", args=[self.proyecto.pk]))
        self.assertContains(r, "Summary and Supervisors")
        self.assertContains(r, "General information")
        self.assertContains(r, "Assigned supervisors")
        r = self.client.get(reverse("proyectos:detalle", args=[
                            self.proyecto.pk]) + "?tab=costos")
        self.assertContains(r, "View project costs")

    def test_formulario_y_mensajes_en_ingles(self):
        self.idioma("en")
        r = self.client.get(reverse("proyectos:crear"))
        self.assertContains(r, "Project name")
        self.assertContains(r, "Save project")
        self.assertContains(r, "E.g. Mirador Tower Phase 2")
        self.assertContains(r, "← Back")
        sup = Usuario.objects.create_user("sup", password="x", rol_id="SUPERVISOR")
        r = self.client.post(reverse("proyectos:crear"), {
            "nombre": "Edificio Sol", "estado": "ACTIVO", "umbral_alerta": "90.00",
            "supervisores": [sup.pk]}, follow=True)
