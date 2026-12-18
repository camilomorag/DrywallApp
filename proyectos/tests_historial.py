import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from cuentas.models import Usuario
from cuentas.permisos import aplicar_permisos_por_defecto
from proyectos.models import AsignacionSupervisor, Proyecto, VersionPlano

MEDIA_TMP = tempfile.mkdtemp(prefix="plano_test_")


def pdf(contenido="v1"):
    """PDF mínimo (solo importa que empiece con %PDF-)."""
    return SimpleUploadedFile(
        "plano.pdf",
        f"%PDF-1.4\n% {contenido}\n%%EOF\n".encode(),
        content_type="application/pdf",
    )


def usuario(username, rol):
    u = Usuario.objects.create_user(username, password="x", rol_id=rol)
    aplicar_permisos_por_defecto(u)
    return u


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class HistorialPlanosTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        self.master = usuario("ana", "MASTER")
        self.sup = usuario("sup", "SUPERVISOR")
        self.sup_ajeno = usuario("sup2", "SUPERVISOR")
        self.proyecto = Proyecto.objects.create(nombre="Torre A")
        self.otro = Proyecto.objects.create(nombre="Torre B")
        AsignacionSupervisor.objects.create(proyecto=self.proyecto, usuario=self.sup)
        self.client.force_login(self.master)

    def subir(self, contenido="v1", nota="", proyecto=None):
        proyecto = proyecto or self.proyecto
        return self.client.post(
            reverse("proyectos:plano_subir", args=[proyecto.pk]),
            {"archivo": pdf(contenido), "nota": nota},
            follow=True,
        )

    def historial(self, **params):
        params = {"tab": "historial", **params}
        return self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]), params)

    # --- subir ---------------------------------------------------------
    def test_subir_crea_version_1_con_fecha_usuario_y_nota(self):
        r = self.subir(nota="Revisión inicial")
        self.assertContains(r, "Plano subido: versión 1.")
        v = VersionPlano.objects.get()
        self.assertEqual((v.version, v.subido_por, v.nota), (1, self.master, "Revisión inicial"))
        self.assertTrue(v.sha256)
        self.assertTrue(v.archivo.name.startswith(f"planos/{self.proyecto.pk}/"))
        self.assertNotIn("plano.pdf", v.archivo.name)  # nombre interno aleatorio
        self.assertEqual(v.nombre_archivo, "plano.pdf")
        r = self.historial()
        self.assertContains(r, "Revisión inicial")
        self.assertContains(r, "v1")
        self.assertContains(r, "ana")

    def test_versiones_se_numeran_por_proyecto_y_la_ultima_es_vigente(self):
        self.subir("a")
        self.subir("b")
        self.subir("otro", proyecto=self.otro)
        self.assertEqual(
            list(VersionPlano.objects.filter(proyecto=self.proyecto).order_by("version").values_list("version", flat=True)),
            [1, 2],
        )
        self.assertEqual(VersionPlano.objects.get(proyecto=self.otro).version, 1)
        r = self.historial()
        self.assertContains(r, "Vigente", count=1)

    def test_rechaza_pdf_identico_al_vigente(self):
        self.subir("igual")
        r = self.subir("igual")
        self.assertContains(r, "Este PDF es idéntico a la versión 1 ya subida.")
        self.assertEqual(VersionPlano.objects.count(), 1)

    def test_rechaza_archivo_que_no_es_pdf(self):
        falso = SimpleUploadedFile("plano.pdf", b"esto no es un pdf", content_type="application/pdf")
        r = self.client.post(reverse("proyectos:plano_subir", args=[self.proyecto.pk]), {"archivo": falso}, follow=True)
        self.assertContains(r, "El archivo no parece ser un PDF válido.")
        txt = SimpleUploadedFile("plano.txt", b"%PDF-1.4", content_type="text/plain")
        r = self.client.post(reverse("proyectos:plano_subir", args=[self.proyecto.pk]), {"archivo": txt}, follow=True)
        self.assertEqual(VersionPlano.objects.count(), 0)

    def test_get_a_subir_no_esta_permitido(self):
        r = self.client.get(reverse("proyectos:plano_subir", args=[self.proyecto.pk]))
        self.assertEqual(r.status_code, 405)

    # --- permisos ------------------------------------------------------
    def test_supervisor_con_solo_consulta_ve_pero_no_sube(self):
        self.subir()
        self.client.force_login(self.sup)
        r = self.historial()
        self.assertContains(r, "v1")
        self.assertNotContains(r, "Subir nueva versión")
        r = self.client.post(reverse("proyectos:plano_subir", args=[self.proyecto.pk]), {"archivo": pdf("x")})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(VersionPlano.objects.count(), 1)

    def test_supervisor_no_asignado_no_ve_el_proyecto_ni_el_pdf(self):
        self.subir()
        v = VersionPlano.objects.get()
        self.client.force_login(self.sup_ajeno)
        self.assertEqual(self.historial().status_code, 404)
        r = self.client.get(reverse("proyectos:plano_archivo", args=[self.proyecto.pk, v.pk]))
        self.assertEqual(r.status_code, 404)

    def test_pdf_requiere_iniciar_sesion(self):
        self.subir()
        v = VersionPlano.objects.get()
        self.client.logout()
        r = self.client.get(reverse("proyectos:plano_archivo", args=[self.proyecto.pk, v.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])

    # --- ver / descargar ------------------------------------------------
    def test_entrega_el_pdf_incrustable_y_descargable(self):
        self.subir("contenido-unico")
        v = VersionPlano.objects.get()
        url = reverse("proyectos:plano_archivo", args=[self.proyecto.pk, v.pk])
        r = self.client.get(url)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertEqual(r["X-Frame-Options"], "SAMEORIGIN")  # permite el <iframe> propio
        self.assertTrue(r["Content-Disposition"].startswith("inline"))
        self.assertIn(b"contenido-unico", b"".join(r.streaming_content))
        r = self.client.get(url, {"descargar": "1"})
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))

    def test_pdf_de_otro_proyecto_no_se_entrega(self):
        self.subir(proyecto=self.otro)
        v = VersionPlano.objects.get()
        r = self.client.get(reverse("proyectos:plano_archivo", args=[self.proyecto.pk, v.pk]))
        self.assertEqual(r.status_code, 404)

    # --- comparar -------------------------------------------------------
    def test_comparar_por_defecto_muestra_anterior_y_vigente(self):
        self.subir("a")
        self.subir("b")
        v1, v2 = VersionPlano.objects.order_by("version")
        r = self.historial()
        self.assertContains(r, "Comparar versiones")
        self.assertContains(r, f"/{v1.pk}/archivo/#view=Fit")
        self.assertContains(r, f"/{v2.pk}/archivo/#view=Fit")

    def test_comparar_con_seleccion_y_ids_ajenos(self):
        for c in ("a", "b", "c"):
            self.subir(c)
        v1, v2, v3 = VersionPlano.objects.order_by("version")
        self.subir("z", proyecto=self.otro)
        ajeno = VersionPlano.objects.get(proyecto=self.otro)
        r = self.historial(a=v1.pk, b=v3.pk)
        self.assertEqual(r.context["version_a"], v1)
        self.assertEqual(r.context["version_b"], v3)
        r = self.historial(a=ajeno.pk, b="basura")  # se ignoran y se usan los de por defecto
        self.assertEqual(r.context["version_a"], v2)
        self.assertEqual(r.context["version_b"], v3)

    def test_con_una_sola_version_no_hay_comparador(self):
        self.subir()
        r = self.historial()
        self.assertNotContains(r, "<iframe")
        self.assertContains(r, "Sube al menos dos versiones")

    def test_historial_vacio(self):
        self.assertContains(self.historial(), "Aún no hay planos subidos para este proyecto.")

    # --- idioma ---------------------------------------------------------
    def test_historial_en_ingles(self):
        self.subir("a", nota="Nota de prueba")
        self.subir("b")
        self.client.post(reverse("set_language"), {"language": "en", "next": "/"})
        r = self.historial()
        for texto in ("Plan history", "Upload new version", "Upload date", "Uploaded by",
                      "Current", "Compare versions", "Previous version (left)", "Download"):
            self.assertContains(r, texto)
        self.assertContains(r, "Nota de prueba")  # contenido del usuario intacto
        self.assertNotContains(r, "Historial de planos")
        r = self.subir("c")
        self.assertContains(r, "Plan uploaded: version 3.")

    def test_detalle_traducido_ya_no_depende_de_la_pestana(self):
        self.client.post(reverse("set_language"), {"language": "en", "next": "/"})
        r = self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]))
        for texto in ("Summary and Supervisors", "General information", "Assigned supervisors", "History"):
            self.assertContains(r, texto)
        r = self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]), {"tab": "presupuesto"})
        self.assertContains(r, "Approved budget")
        self.assertContains(r, "Import budget Excel file")
        r = self.client.get(reverse("proyectos:detalle", args=[self.proyecto.pk]), {"tab": "asistencia"})
        self.assertContains(r, "Manage workers")
