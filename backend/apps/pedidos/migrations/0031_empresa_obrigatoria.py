# Etapa 1 do multiempresa (2026-12-17): empresa obrigatória e dentro da identidade do
# documento — a mesma numeração pode existir em duas empresas do Senior.

import django.db.models.deletion
from django.db import migrations, models


def tirar_padrao(apps, schema_editor):
    """O padrão no banco (0030) só cobria a troca dos containers no deploy: daqui em diante
    todo documento diz a empresa; quem não disser é recusado pelo banco."""
    for nome in ('Pedido', 'Sequencia'):
        tabela = schema_editor.quote_name(apps.get_model('pedidos', nome)._meta.db_table)
        schema_editor.execute(f'ALTER TABLE {tabela} ALTER COLUMN "empresa_id" DROP DEFAULT')


class Migration(migrations.Migration):

    dependencies = [
        ('pedidos', '0030_empresa'),
    ]

    operations = [
        migrations.AlterField(
            model_name='pedido',
            name='empresa',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='pedidos', to='core.empresa'),
        ),
        migrations.AlterField(
            model_name='sequencia',
            name='empresa',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sequencias', to='core.empresa'),
        ),
        migrations.RemoveConstraint(
            model_name='pedido',
            name='pedido_identidade_senior',
        ),
        migrations.AddConstraint(
            model_name='pedido',
            # empresa no fim: mesma unicidade, e o índice continua começando por tipo + filial + série +
            # número, como antes — as buscas dos beats, que não dizem a empresa, seguem usando
            constraint=models.UniqueConstraint(fields=('tipo', 'codfil', 'codsnf', 'numero_externo', 'empresa'), name='pedido_identidade_senior'),
        ),
        migrations.RunPython(tirar_padrao, migrations.RunPython.noop),
    ]
