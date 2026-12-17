"""Conferido fora do Separa (2026-12-03, pedido do usuário).

Nota ou pedido que o galpão conferiu sem o Separa (no papel, em outro sistema). Sem uma saída,
o documento ficava parado em Vendas ou no Pátio e travava a sequência. A situação existe só no
Separa (o Senior não tem).

- Marca de Pendente, Selecionado ou Atribuído — Atribuído só sem volume (com volume a conferência
  já começou no Separa: o caminho é terminar ou o Não conforme). Guarda a anterior em
  `status_anterior` para o "Desfazer"; seleção, sequência e conferente ficam como estão.
- Conta como final na sequência (`Sequencia.recalcular_status`, `sequencias.views.STATUS_FINAIS`).
- Quando a nota embarca no Senior vira Embarcado como qualquer outra (`embarque.STATUS_VIRAM_EMBARCADO`;
  desfeito o embarque, volta para cá). Cancelado no Senior continua sendo acompanhado.
- Etiqueta de volume não sai (o Separa não tem os volumes); não entra no painel de desempenho.
- Sup. Pátio e admin, só web.
"""
from django.db import transaction
from django.utils import timezone

from .models import Pedido, PedidoLog, Sequencia

PERFIS = ('supervisor_patio', 'admin')

STATUS_PERMITIDOS = (Pedido.Status.PENDENTE, Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO)

# Na volta: situações que não são finais reabrem a sequência concluída
_NAO_FINAIS = (Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO)

LOTE_MAX = 500


class ErroConferidoFora(Exception):
    pass


def _rotulo(p: Pedido) -> str:
    return f"{'NF' if p.tipo == Pedido.Tipo.NOTA_FISCAL else 'Pedido'} {p.numero_externo}"


def _validar(pedido: Pedido) -> None:
    if pedido.status == Pedido.Status.CONFERIDO_FORA:
        raise ErroConferidoFora(f'{_rotulo(pedido)} já está como conferido fora do Separa')
    if pedido.status not in STATUS_PERMITIDOS:
        raise ErroConferidoFora(
            f'{_rotulo(pedido)} está "{pedido.get_status_display()}" — só Pendente, Selecionado ou Atribuído'
        )
    if pedido.status == Pedido.Status.ATRIBUIDO and pedido.volumes.exists():
        raise ErroConferidoFora(f'{_rotulo(pedido)} já tem volume aberto no Separa — a conferência começou aqui')


@transaction.atomic
def marcar(pedido: Pedido, usuario, motivo: str = '') -> Pedido:
    pedido = Pedido.objects.select_for_update(of=('self',)).select_related('sequencia', 'conferente').get(pk=pedido.pk)
    _validar(pedido)
    anterior = pedido.status
    pedido.status = Pedido.Status.CONFERIDO_FORA
    pedido.status_anterior = anterior
    pedido.conferido_fora_em = timezone.now()
    pedido.conferido_fora_por = usuario
    pedido.conferido_fora_motivo = ' '.join((motivo or '').split())[:255]
    pedido.save(update_fields=['status', 'status_anterior', 'conferido_fora_em', 'conferido_fora_por',
                               'conferido_fora_motivo'])
    PedidoLog.objects.create(
        pedido=pedido, usuario=usuario, acao='conferido_fora_marcado',
        payload={'status_anterior': anterior, 'motivo': pedido.conferido_fora_motivo,
                 'conferente': pedido.conferente.username if pedido.conferente else None,
                 'sequencia': pedido.sequencia.numero if pedido.sequencia else None},
    )
    if pedido.sequencia_id:
        pedido.sequencia.recalcular_status()
    return pedido


def marcar_lote(ids, usuario, motivo: str = '') -> dict:
    """Marca vários (seleção do Pátio, lista colada). Cada um na sua transação: o que não pode
    volta em `recusados` com o motivo, o resto é marcado."""
    marcados, recusados = [], []
    from apps.core.empresas import pedidos_de
    # só o que o usuário enxerga (2026-12-17): id de outra empresa = não encontrado
    docs = {p.id: p for p in pedidos_de(usuario).filter(id__in=ids)}
    for i in ids:
        p = docs.get(i)
        if p is None:
            recusados.append({'id': i, 'numero_externo': None, 'erro': 'documento não encontrado'})
            continue
        try:
            marcar(p, usuario, motivo)
            marcados.append(i)
        except ErroConferidoFora as e:
            recusados.append({'id': i, 'numero_externo': p.numero_externo, 'erro': str(e)})
    return {'marcados': marcados, 'recusados': recusados}


def _de_onde_veio(pedido: Pedido) -> str:
    """`status_anterior` vazio (um embarque desfeito no Senior apaga): deduz pelos campos que
    a marcação não mexe — conferente → Atribuído; selecionado/sequência → Selecionado."""
    if pedido.conferente_id and pedido.sequencia_id:
        return Pedido.Status.ATRIBUIDO
    if pedido.sequencia_id or pedido.selecionado_em:
        return Pedido.Status.SELECIONADO
    return Pedido.Status.PENDENTE


@transaction.atomic
def desfazer(pedido: Pedido, usuario) -> Pedido:
    pedido = Pedido.objects.select_for_update(of=('self',)).select_related('sequencia').get(pk=pedido.pk)
    if pedido.status != Pedido.Status.CONFERIDO_FORA:
        raise ErroConferidoFora(f'{_rotulo(pedido)} não está como conferido fora do Separa')
    volta = pedido.status_anterior if pedido.status_anterior in STATUS_PERMITIDOS else _de_onde_veio(pedido)
    # Atribuído sem conferente (conferente apagado do documento por outro caminho) volta sem conferente
    if volta == Pedido.Status.ATRIBUIDO and not pedido.conferente_id:
        volta = Pedido.Status.SELECIONADO if pedido.sequencia_id else Pedido.Status.PENDENTE
    pedido.status = volta
    pedido.status_anterior = ''
    pedido.save(update_fields=['status', 'status_anterior'])
    PedidoLog.objects.create(
        pedido=pedido, usuario=usuario, acao='conferido_fora_desfeito',
        payload={'voltou_para': volta, 'motivo_da_marcacao': pedido.conferido_fora_motivo},
    )
    seq = pedido.sequencia
    if seq is not None and volta in _NAO_FINAIS and seq.status == Sequencia.Status.CONCLUIDA:
        seq.status = Sequencia.Status.EM_ANDAMENTO
        seq.concluida_em = None
        seq.save(update_fields=['status', 'concluida_em'])
    return pedido
