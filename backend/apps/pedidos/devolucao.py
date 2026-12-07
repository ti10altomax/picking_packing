"""Devolução (2026-12-01, pedido do usuário).

Nota que vai ser devolvida: a conferência não deve continuar. O Senior não tem essa
situação — existe só no Separa. Marcar leva o documento para `Devolução` de qualquer
situação do fluxo (menos Cancelado), guardando a anterior em `status_anterior`;
volumes, quantidades e conferente ficam como estão (a caixa pode já estar montada).
Na mão do conferente a tela vira bloqueio (409 `pedido_devolucao`, como no cancelamento).
Conta como final na sequência. "Desfazer" volta para a situação anterior.

2026-12-07 (pedido do usuário — OP de nota devolvida não entrava em nota nova):
  - **a devolução libera as OPs** da nota: o volume lacrado voltou a estar livre no galpão e
    pode ser lido em outra nota (`conferencia.fardo.STATUS_LIBERAM_OP`);
  - **nota Embarcada também pode ser marcada** — a que saiu no caminhão e voltou. Os dados do
    embarque ficam; a situação de antes do embarque vai no log e volta no "Desfazer";
  - **"Desfazer" é recusado** quando alguma OP da nota já foi lida em outra que continua
    valendo: a mesma caixa ficaria em duas notas.
"""
from django.db import transaction
from django.utils import timezone

from .models import Pedido, PedidoLog, Sequencia

PERFIS = ('supervisor_vendas', 'supervisor_patio', 'admin')

# Situações de onde pode ir para Devolução — o fluxo atual inteiro, menos o Cancelado e o
# escopo antigo congelado. Embarcado entrou em 2026-12-07 (nota que saiu e voltou).
STATUS_PERMITIDOS = (
    Pedido.Status.PENDENTE, Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO,
    Pedido.Status.CONFERINDO, Pedido.Status.AGUARDANDO_FECHAMENTO,
    Pedido.Status.CONFERIDO, Pedido.Status.NAO_CONFORME,
    Pedido.Status.EMBARCADO,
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
    # Embarcado guarda em `status_anterior` de onde veio (Conferido = teve conferência); a
    # devolução vai ocupar o campo, então a informação segue no log para o "Desfazer".
    antes_do_embarque = pedido.status_anterior if anterior == Pedido.Status.EMBARCADO else ''
    pedido.status = Pedido.Status.DEVOLUCAO
    pedido.status_anterior = anterior
    pedido.devolucao_em = timezone.now()
    pedido.devolucao_por = usuario
    pedido.devolucao_motivo = ' '.join((motivo or '').split())[:255]
    pedido.save(update_fields=['status', 'status_anterior', 'devolucao_em', 'devolucao_por', 'devolucao_motivo'])
    payload = {
        'status_anterior': anterior, 'motivo': pedido.devolucao_motivo,
        'conferente': pedido.conferente.username if pedido.conferente else None,
        'volumes': pedido.volumes.count(),
        'ops_liberadas': pedido.volumes.exclude(op='').count(),
    }
    if anterior == Pedido.Status.EMBARCADO:
        payload.update({'antes_do_embarque': antes_do_embarque, 'embarque': pedido.embarque_numero})
    PedidoLog.objects.create(pedido=pedido, usuario=usuario, acao='devolucao_marcada', payload=payload)
    if pedido.sequencia_id:
        pedido.sequencia.recalcular_status()
    return pedido


def _antes_do_embarque(pedido: Pedido) -> str:
    """De onde a nota tinha vindo quando embarcou: o que a marcação guardou no log; sem isso,
    deduz (conferida no Separa, conferida fora, ou saiu sem conferência)."""
    from .embarque import STATUS_VIRAM_EMBARCADO
    log = (PedidoLog.objects.filter(pedido=pedido, acao='devolucao_marcada')
           .order_by('-criado_em', '-id').first())
    guardado = (log.payload or {}).get('antes_do_embarque') if log else ''
    if guardado in STATUS_VIRAM_EMBARCADO:
        return guardado
    if pedido.conferido_em:
        return Pedido.Status.CONFERIDO
    if pedido.conferido_fora_em:
        return Pedido.Status.CONFERIDO_FORA
    return Pedido.Status.PENDENTE


@transaction.atomic
def desfazer(pedido: Pedido, usuario) -> Pedido:
    from apps.conferencia.fardo import ops_em_outro_documento

    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
    if pedido.status != Pedido.Status.DEVOLUCAO:
        raise ErroDevolucao('o documento não está em devolução')
    # A devolução liberou as OPs desta nota. Se alguma já entrou em outra, a caixa está lá.
    usadas = ops_em_outro_documento(pedido)
    if usadas:
        op, numero = usadas[0]
        resto = len(usadas) - 1
        raise ErroDevolucao(
            f'não dá para desfazer: a OP {op} desta nota já foi lida no documento {numero}'
            + (f' (e mais {resto} OP{"s" if resto > 1 else ""} em outras notas)' if resto else '')
            + ' — a mercadoria está lá. Desfaça a OP lá ou deixe esta nota em devolução.'
        )
    volta = pedido.status_anterior if pedido.status_anterior in STATUS_PERMITIDOS else Pedido.Status.PENDENTE
    # conferente que saiu do caminho (desativado) não trava a volta: o documento fica
    # na mão dele e o Pátio reatribui como em qualquer outro caso
    pedido.status = volta
    # Embarcado: `status_anterior` volta a dizer de onde a nota veio (selo "sem conferência",
    # filtro de Embarcados e reimpressão da etiqueta dependem disso)
    pedido.status_anterior = _antes_do_embarque(pedido) if volta == Pedido.Status.EMBARCADO else ''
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
