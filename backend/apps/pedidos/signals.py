"""Signals do app pedidos.

Cotação de frete (2026-11-26): qualquer caminho que grave uma transportadora diferente da que o
documento tinha quando entrou em cotação encerra a cotação — carta de correção, "Corrigir NF"
(que relê a nota), beats do Senior. Ver apps/pedidos/cotacao.py.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Pedido


@receiver(post_save, sender=Pedido, dispatch_uid='pedidos_troca_transportadora')
def registrar_troca_transportadora(sender, instance, created=False, update_fields=None, **kwargs):
    """Transportadora trocada depois que o documento já tinha uma (2026-12-01, NF 152700 e
    150885) — por qualquer caminho: beat do Senior, carta de correção do Separa, "Corrigir NF",
    cotação. Grava `transportadora_alterada`; a lista de Conferidos compara com a última
    etiqueta impressa e pede reimpressão. Quem troca pode dizer de onde veio em
    `instance._origem_troca` ('senior', 'carta_correcao'…)."""
    if created or not hasattr(instance, '_codtra_carregado'):
        return
    if update_fields is not None and 'codtra' not in update_fields:
        return
    antes = (instance._codtra_carregado or '').strip()
    depois = (instance.codtra or '').strip()
    nome_antes = getattr(instance, '_transportadora_carregada', None)
    instance._codtra_carregado = instance.codtra
    if not antes or antes == depois:
        return
    from .models import PedidoLog
    PedidoLog.objects.create(
        pedido=instance, usuario=None, acao='transportadora_alterada',
        payload={
            'antes': {'codtra': antes, 'transportadora': nome_antes or antes},
            'depois': {'codtra': depois, 'transportadora': instance.transportadora or ''},
            'origem': getattr(instance, '_origem_troca', '') or '',
            'etiqueta_impressa': instance.impressoes_etiqueta.filter(status='ok').exists(),
        },
    )
    instance._transportadora_carregada = instance.transportadora


@receiver(post_save, sender=Pedido, dispatch_uid='pedidos_cotacao_transportadora')
def encerrar_cotacao_se_transportadora_mudou(sender, instance, created=False, update_fields=None, **kwargs):
    if created or not instance.em_cotacao:
        return
    if update_fields is not None and 'codtra' not in update_fields:
        return
    if (instance.codtra or '') == (instance.cotacao_codtra or ''):
        return
    from . import cotacao  # lazy: cotacao importa os models
    cotacao.encerrar(instance, motivo=cotacao.MOTIVO_TRANSPORTADORA)
