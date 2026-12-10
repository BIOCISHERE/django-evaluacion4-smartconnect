from django.db import migrations, models


def normalizar_datos(apps, schema_editor):
    RegistroAcceso = apps.get_model("smartconnect", "RegistroAcceso")
    CredencialRFID = apps.get_model("smartconnect", "CredencialRFID")
    Vivienda = apps.get_model("smartconnect", "Vivienda")

    RegistroAcceso.objects.filter(medio="rfid").update(medio="uid")
    RegistroAcceso.objects.filter(medio="app").update(medio="movil")
    sin_motivo = models.Q(motivo__isnull=True) | models.Q(motivo="")
    RegistroAcceso.objects.filter(sin_motivo, resultado="permitido").update(
        motivo="Acceso autorizado."
    )
    RegistroAcceso.objects.filter(sin_motivo).update(motivo="Acceso denegado.")

    for credencial in CredencialRFID.objects.all():
        estado = (credencial.estado or "").strip().casefold()
        credencial.estado = "activa" if estado == "activa" else "bloqueada"
        credencial.save(update_fields=("estado",))

    for vivienda in Vivienda.objects.all():
        tipo = (vivienda.tipo or "").strip().casefold()
        vivienda.tipo = "departamento" if "depart" in tipo else "casa"
        vivienda.save(update_fields=("tipo",))


class Migration(migrations.Migration):

    dependencies = [
        ("smartconnect", "0009_puntoacceso_activo"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="registroacceso",
            name="registro_denegado_requiere_motivo",
        ),
        migrations.RenameField(
            model_name="registroacceso",
            old_name="canal",
            new_name="medio",
        ),
        migrations.RenameField(
            model_name="registroacceso",
            old_name="motivo_denegacion",
            new_name="motivo",
        ),
        migrations.RunPython(normalizar_datos, migrations.RunPython.noop),
    ]
