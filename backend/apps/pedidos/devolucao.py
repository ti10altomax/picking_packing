"""Devolução (2026-12-01, pedido do usuário).

Nota que vai ser devolvida: a conferência não deve continuar. O Senior não tem essa
situação — existe só no Separa. Marcar leva o documento para `Devolução` de qualquer
situação do fluxo (menos Cancelado e Embarcado), guardando a anterior em `status_anterior`;
volumes, quantidades e conferente ficam como estão (a caixa pode já estar montada).
Na mão do conferente a tela vira bloqueio (409 `pedido_devolucao`, como no cancelamento).
Conta como final na sequência. "Desfazer" volta para a situação anterior.
"""
from django.db import transaction
from django.utils import timezone

from .models import Pedido, PedidoLog, Sequencia

PERFIS = ('supervisor_vendas', 'supervisor_patio', 'admin')

# Situações de onde pode ir para Devolução — o fluxo atual inteiro, menos o que já saiu
# dele (Cancelado, Embarcado) e o escopo antigo congelado.
STATUS_PERMITIDOS = (
    Pedido.Status.PENDENTE, Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO,
    Pedido.Status.CONFERINDO, Pedido.Status.AGUARDANDO_FECHAMENTO,
    Pedido.Status.CONFERIDO, Pedido.Status.NAO_CONFORME,
)

# Na volta: situações que não são finais reabrem a sequência concluída
_NAO_FINAIS = (Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO, Pedido.Status.CONFERINDO)


class ErroDevolucao(Exception):
    pass


@transaction.atomic
def marcar(pedido: Pedido, usuario, motivo: str = '') -> Pedido:
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
    if pedido.status == Pedido.Status.DEVOLUCAO:
        raise ErroDevolucao('o documento já está em devolução')
    if pedido.status not in STATUS_PERMITIDOS:
        raise ErroDevolucao(f'documento "{pedido.get_status_display()}" não pode ir para devolução')
    anterior = pedido.status
    pedido.status = Pedido.Status.DEVOLUCAO
    pedido.status_anterior = anterior
    pedido.devolucao_em = timezone.now()
    pedido.devolucao_por = usuario
    pedido.devolucao_motivo = ' '.join((motivo or '').split())[:255]
    pedido.save(update_fields=['status', 'status_anterior', 'devolucao_em', 'devolucao_por', 'devolucao_motivo'])
    PedidoLog.objects.create(
        pedido=pedido, usuario=usuario, acao='devolucao_marcada',
        payload={'status_anterior': anterior, 'motivo': pedido.devolucao_motivo,
                 'conferente': pedido.conferente.username if pedido.conferente else None,
                 'volumes': pedido.volumes.count()},
    )
    if pedido.sequencia_id:
        pedido.sequencia.recalcular_status()
    return pedido


@transaction.atomic
def desfazer(pedido: Pedido, usuario) -> Pedido:
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
    if pedido.status != Pedido.Status.DEVOLUCAO:
        raise ErroDevolucao('o documento não está em devolução')
    volta = pedido.status_anterior if pedido.status_anterior in STATUS_PERMITIDOS else Pedido.Status.PENDENTE
    # conferente que saiu do caminho (desativado) não trava a volta: o documento fica
    # na mão dele e o Pátio reatribui como em qualquer outro caso
    pedido.status = volta
    pedido.status_anterior = ''
    pedido.save(update_fields=['status', 'status_anterior'])
    PedidoLog.objects.create(
        pedido=pedido, usuario=usuario, acao='devolucao_desfeita',
        payload={'voltou_para': volta, 'motivo_da_devolucao': pedido.devolucao_motivo},
    )
    seq = pedido.sequencia
    if seq is not None and volta in _NAO_FINAIS and seq.status == Sequencia.Status.CONCLUIDA:
        seq.status = Sequencia.Status.EM_ANDAMENTO
        seq.concluida_em = None
        seq.save(update_fields=['status', 'concluida_em'])
    return pedido
