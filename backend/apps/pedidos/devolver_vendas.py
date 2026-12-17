"""Devolver para Vendas pelo Pátio (2026-12-03, pedido do usuário).

Documento que Vendas mandou para o Pátio e não deve ser conferido agora (enviado por engano,
nota que vai esperar): volta a **Pendente**, como se nunca tivesse sido enviado — sai da fila do
Pátio e da sequência, perde a seleção e o conferente. Não há trabalho de conferência a perder:

- vale para **Selecionado** (na fila "a sequenciar" ou dentro de uma sequência) e **Atribuído**,
  sempre **sem volume** (o conferente ainda não começou; um Não conforme "solto na sequência" é
  Selecionado com volumes e fica de fora). Em conferência em diante, não: lá o caminho é
  terminar, o Não conforme ou o "Devolver para Vendas" de Conferidos (admin, apaga volumes).
- a sequência de onde saiu é recalculada (pode concluir, se só faltava ele).
- Sup. Pátio e admin, só web. Log `pedido_devolvido_vendas` → "Devolvido para Vendas" no Histórico.
"""
from django.db import transaction

from .models import Pedido, PedidoLog

PERFIS = ('supervisor_patio', 'admin')

STATUS_PERMITIDOS = (Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO)

LOTE_MAX = 500


class ErroDevolverVendas(Exception):
    pass


def _rotulo(p: Pedido) -> str:
    return f"{'NF' if p.tipo == Pedido.Tipo.NOTA_FISCAL else 'Pedido'} {p.numero_externo}"


def _validar(pedido: Pedido) -> None:
    if pedido.status not in STATUS_PERMITIDOS:
        raise ErroDevolverVendas(
            f'{_rotulo(pedido)} está "{pedido.get_status_display()}" — só Selecionado ou Atribuído'
        )
    # Qualquer volume recusa: um Não conforme "solto na sequência" volta Selecionado COM os volumes
    if pedido.volumes.exists():
        raise ErroDevolverVendas(f'{_rotulo(pedido)} já tem volume aberto no Separa — a conferência começou')


@transaction.atomic
def devolver(pedido: Pedido, usuario, motivo: str = '') -> Pedido:
    pedido = (Pedido.objects.select_for_update(of=('self',))
              .select_related('sequencia', 'conferente').get(pk=pedido.pk))
    _validar(pedido)
    anterior = pedido.status
    seq = pedido.sequencia
    payload = {
        'status_anterior': anterior,
        'motivo': ' '.join((motivo or '').split())[:255],
        'sequencia': seq.numero if seq else None,
        'conferente': pedido.conferente.username if pedido.conferente else None,
    }
    pedido.status = Pedido.Status.PENDENTE
    pedido.selecionado_em = None
    pedido.selecionado_por = None
    pedido.atribuido_em = None
    pedido.atribuido_por = None
    pedido.sequencia = None
    pedido.conferente = None
    pedido.save(update_fields=['status', 'selecionado_em', 'selecionado_por',
                               'atribuido_em', 'atribuido_por', 'sequencia', 'conferente'])
    PedidoLog.objects.create(pedido=pedido, usuario=usuario, acao='pedido_devolvido_vendas', payload=payload)
    if seq is not None:
        seq.recalcular_status()
    return pedido


def devolver_lote(ids, usuario, motivo: str = '') -> dict:
    """Cada documento na sua transação: o que não pode volta em `recusados` com o motivo."""
    devolvidos, recusados = [], []
    from apps.core.empresas import pedidos_de
    # só o que o usuário enxerga (2026-12-17): id de outra empresa = não encontrado
    docs = {p.id: p for p in pedidos_de(usuario).filter(id__in=ids)}
    for i in ids:
        p = docs.get(i)
        if p is None:
            recusados.append({'id': i, 'numero_externo': None, 'erro': 'documento não encontrado'})
            continue
        try:
            devolver(p, usuario, motivo)
            devolvidos.append(i)
        except ErroDevolverVendas as e:
            recusados.append({'id': i, 'numero_externo': p.numero_externo, 'erro': str(e)})
    return {'devolvidos': devolvidos, 'recusados': recusados}
