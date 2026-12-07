from django.db import migrations

ROLES = {
    "MASTER": ("Master / Superusuario", {}),
    "SUPERVISOR": ("Supervisor", {"asistencia": "modificacion", "materiales": "modificacion", "proyectos": "consulta"}),
    "ADMINISTRADOR": ("Administrador", {"finanzas": "modificacion", "dashboard": "consulta", "proyectos": "consulta"}),
}


def cargar_roles(apps, schema_editor):
    Rol = apps.get_model("cuentas", "Rol")
    RolPermiso = apps.get_model("cuentas", "RolPermiso")
    for codigo, (nombre, permisos) in ROLES.items():
        rol, _ = Rol.objects.get_or_create(codigo=codigo, defaults={"nombre": nombre})
        for modulo, nivel in permisos.items():
            RolPermiso.objects.get_or_create(rol=rol, modulo=modulo, defaults={"nivel": nivel})


class Migration(migrations.Migration):

    dependencies = [
        ("cuentas", "0002_rol_rolpermiso"),
    ]

    operations = [
        migrations.RunPython(cargar_roles, migrations.RunPython.noop),
    ]