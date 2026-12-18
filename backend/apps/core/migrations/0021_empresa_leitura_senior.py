from django.db import migrations, models


def ligar_altomax(apps, schema_editor):
    """A empresa que o Separa já lia (código 1, a Altomax) continua lida, com todas as filiais —
    é o que as consultas faziam com o CODEMP fixo. Qualquer outra fica desligada."""
    Empresa = apps.get_model('core', 'Empresa')
    Empresa.objects.filter(codigo=1).update(senior_ler=True, senior_filiais='todas')


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0020_empresa'),
    ]

    operations = [
        migrations.AddField(
            model_name='empresa',
            name='senior_ler',
            field=models.BooleanField(
                default=False,
                help_text='Ligado: o Separa importa os pedidos, as notas e os embarques desta empresa. '
                          'Desligado: nada novo entra (o que já está no Separa continua sendo acompanhado: '
                          'cancelamento, transportadora, nota).',
                verbose_name='ler do Senior'),
        ),
        migrations.AddField(
            model_name='empresa',
            name='senior_filiais',
            field=models.CharField(
                blank=True, max_length=60,
                help_text='Códigos das filiais no Senior separados por vírgula (ex.: 1), ou a palavra '
                          '"todas". Obrigatório para ligar a leitura — em branco nada é lido.',
                verbose_name='filiais lidas'),
        ),
        migrations.RunPython(ligar_altomax, migrations.RunPython.noop),
    ]
