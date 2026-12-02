from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('carta_correcao', '0005_carta_automatica'),
        ('pedidos', '0026_devolucao'),
    ]

    operations = [
        migrations.AddField(
            model_name='cartacorrecao',
            name='etiqueta_impressora',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name='+', to='pedidos.impressora'),
        ),
        migrations.AddField(
            model_name='cartacorrecao',
            name='etiqueta_nao_imprimir',
            field=models.BooleanField(default=False),
        ),
    ]
