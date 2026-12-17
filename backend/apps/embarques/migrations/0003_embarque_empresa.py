# Etapa 1 do multiempresa (2026-12-17): empresa no embarque do Separa (os que já existem são
# da Altomax). Pode ficar vazio: embarque aberto por quem tem mais de uma empresa só ganha
# a empresa na primeira nota.

import django.db.models.deletion
from django.db import migrations, models


def preencher(apps, schema_editor):
    altomax = apps.get_model('core', 'Empresa').objects.get(codigo=1)
    apps.get_model('embarques', 'EmbarqueSepara').objects.filter(empresa__isnull=True).update(empresa=altomax)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0020_empresa'),
        ('embarques', '0002_doca'),
    ]

    operations = [
        migrations.AddField(
            model_name='embarquesepara',
            name='empresa',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='embarques_separa', to='core.empresa'),
        ),
        migrations.RunPython(preencher, migrations.RunPython.noop),
    ]
