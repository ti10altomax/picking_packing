# Etapa 1 do multiempresa (2026-12-17): cadastro de empresas + empresas liberadas por usuário.
# A Altomax (empresa 1 do Senior) nasce aqui e todo usuário existente fica liberado para ela.

import django.db.models.deletion  # noqa: F401
from django.db import migrations, models


def criar_altomax(apps, schema_editor):
    Empresa = apps.get_model('core', 'Empresa')
    User = apps.get_model('core', 'User')
    altomax, _ = Empresa.objects.get_or_create(codigo=1, defaults={'nome': 'Altomax'})
    Vinculo = User.empresas.through
    Vinculo.objects.bulk_create(
        [Vinculo(user_id=uid, empresa_id=altomax.id) for uid in User.objects.values_list('id', flat=True)],
        ignore_conflicts=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0019_user_genero'),
    ]

    operations = [
        migrations.CreateModel(
            name='Empresa',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('codigo', models.PositiveIntegerField(unique=True, verbose_name='código no Senior')),
                ('nome', models.CharField(max_length=80)),
                ('ativa', models.BooleanField(default=True)),
                ('criado_em', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Empresa',
                'verbose_name_plural': 'Empresas',
                'ordering': ['codigo'],
            },
        ),
        migrations.AddField(
            model_name='user',
            name='empresas',
            field=models.ManyToManyField(blank=True, related_name='usuarios', to='core.empresa', verbose_name='empresas liberadas'),
        ),
        migrations.RunPython(criar_altomax, migrations.RunPython.noop),
    ]
