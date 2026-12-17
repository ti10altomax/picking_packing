# Etapa 1 do multiempresa (2026-12-17): empresa no documento e na sequência.
# Aqui o campo entra vazio e é preenchido com a Altomax; a 0031 torna obrigatório e troca a
# identidade do documento (em migration separada: o Postgres não deixa alterar a tabela na
# mesma transação do UPDATE).

import django.db.models.deletion
from django.db import migrations, models


def preencher(apps, schema_editor):
    Empresa = apps.get_model('core', 'Empresa')
    altomax = Empresa.objects.get(codigo=1)
    # Padrão NO BANCO enquanto o deploy troca os containers: o worker do Celery com o código
    # antigo pode importar um documento entre esta migration e a 0031 — sem o padrão ele
    # entraria sem empresa e a 0031 (obrigatório) falharia na subida do backend. A 0031 tira o
    # padrão. Vem antes do UPDATE: o Postgres não altera a tabela depois dele na mesma transação.
    for nome in ('Pedido', 'Sequencia'):
        tabela = schema_editor.quote_name(apps.get_model('pedidos', nome)._meta.db_table)
        schema_editor.execute(f'ALTER TABLE {tabela} ALTER COLUMN "empresa_id" SET DEFAULT {int(altomax.pk)}')
    apps.get_model('pedidos', 'Pedido').objects.filter(empresa__isnull=True).update(empresa=altomax)
    apps.get_model('pedidos', 'Sequencia').objects.filter(empresa__isnull=True).update(empresa=altomax)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0020_empresa'),
        ('pedidos', '0029_previsao_conferencia'),
    ]

    operations = [
        migrations.AddField(
            model_name='pedido',
            name='empresa',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='pedidos', to='core.empresa'),
        ),
        migrations.AddField(
            model_name='sequencia',
            name='empresa',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='sequencias', to='core.empresa'),
        ),
        migrations.RunPython(preencher, migrations.RunPython.noop),
    ]
