from django.db import migrations, models


def ligar_nas_existentes(apps, schema_editor):
    """As empresas que já estavam no Separa continuam como sempre foram: com etiqueta de volume
    e carta de correção. Só empresa cadastrada daqui em diante nasce com as duas desligadas."""
    apps.get_model('core', 'Empresa').objects.update(etiqueta_volume=True, carta_correcao=True)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0021_empresa_leitura_senior'),
    ]

    operations = [
        migrations.AddField(
            model_name='empresa',
            name='etiqueta_volume',
            field=models.BooleanField(
                default=False, verbose_name='etiqueta de volume',
                help_text='Ligado: os documentos desta empresa imprimem a etiqueta de volume 10x15 do Separa '
                          '(com a marca ALTOMAX e as regras de Admin → Impressoras). Desligado: nenhuma '
                          'etiqueta de volume sai para ela — nem automática, nem pelo botão.',
            ),
        ),
        migrations.AddField(
            model_name='empresa',
            name='carta_correcao',
            field=models.BooleanField(
                default=False, verbose_name='carta de correção',
                help_text='Ligado: as notas desta empresa podem receber carta de correção pelo Separa '
                          '(Corrigir NF e a carta automática dos volumes). Desligado: o Separa não faz '
                          'carta de correção para ela.',
            ),
        ),
        migrations.RunPython(ligar_nas_existentes, migrations.RunPython.noop),
    ]
