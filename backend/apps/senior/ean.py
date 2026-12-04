"""Código de barras que chega no Senior depois do item importado (2026-12-04).

O sync copia o código de barras (`PedidoItem.ean`) só quando cria o item. Produto que ganha
barra no Senior depois (caso da SACOLA DE PAPEL KRAFT RAFA PARIZE CRU, 000533: cadastrada em
03/12, 67 itens no Separa sem código, duas NFs em Não conforme por "item ausente") ficava sem
código para sempre e não dava para bipar.

`preencher_vazios` relê na E075DER os itens SEM código e grava o que o Senior já tem, pela
mesma regra do sync (CODBAR → CODGTN → CODBAR do tamanho base). Só preenche vazio — trocar um
código que já existe no meio da conferência confundiria quem está bipando. Usado pelo beat
`preencher_eans_vazios` (documentos em andamento), pela abertura do documento na conferência
(`para_pedido`) e pelo comando `preencher_ean_itens`.
"""
import logging
import re

from django.core.cache import cache
from django.db.models import Q

logger = logging.getLogger(__name__)

LOTE = 500
# A tela da conferência relê o detalhe a cada 15 s; o Senior é consultado no máximo uma vez
# a cada `INTERVALO_PEDIDO_S` por documento (produto que nunca teve barra não martela o Oracle).
INTERVALO_PEDIDO_S = 300


def em_andamento():
    from apps.pedidos.models import Pedido
    return (
        Pedido.Status.PENDENTE, Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO,
        Pedido.Status.CONFERINDO, Pedido.Status.AGUARDANDO_FECHAMENTO,
        Pedido.Status.NAO_CONFORME,
    )


def itens_sem_codigo():
    from apps.pedidos.models import PedidoItem
    return PedidoItem.objects.filter(Q(ean='') | Q(ean='0')).exclude(codpro='')


def preencher_vazios(itens) -> dict:
    """Preenche o `ean` dos itens (queryset) que o Senior já tem. Devolve
    `{itens, produtos, atualizados}` ou `{falha_oracle: True, ...}` se o Oracle não respondeu
    (nada é alterado)."""
    from apps.pedidos.models import PedidoItem
    from .oracle import QUERY_DERIVACOES, fetch
    from .tasks import codigo_barras

    itens = list(itens.only('id', 'codpro', 'codder'))
    produtos = sorted({i.codpro for i in itens})
    resultado = {'itens': len(itens), 'produtos': len(produtos), 'atualizados': 0}
    if not itens:
        return resultado

    derivacoes: dict[tuple[str, str], tuple] = {}
    try:
        for n in range(0, len(produtos), LOTE):
            lote = produtos[n:n + LOTE]
            sql = QUERY_DERIVACOES.format(marcadores=', '.join(f':{k + 1}' for k in range(len(lote))))
            for r in fetch(sql, lote):
                chave = (str(r['codpro']).strip(), str(r['codder'] or '').strip())
                derivacoes[chave] = (r.get('codbar'), r.get('codgtn'))
    except Exception as e:
        logger.error(f'preencher_vazios: Oracle falhou: {e}')
        return {**resultado, 'falha_oracle': True}

    for item in itens:
        codder = (item.codder or '').strip()
        proprio = derivacoes.get((item.codpro, codder), (None, None))
        base = derivacoes.get((item.codpro, re.sub(r'\d+$', '', codder)), (None, None))
        ean = codigo_barras(proprio[0], proprio[1], base[0])
        if ean:
            # O filtro repete a condição: se outro processo já preencheu, não sobrescreve.
            feitos = PedidoItem.objects.filter(pk=item.pk).filter(Q(ean='') | Q(ean='0')).update(ean=ean[:20])
            if feitos:
                resultado['atualizados'] += 1
                logger.info(f'item {item.pk} ({item.codpro}-{codder}) ganhou código {ean}',
                            extra={'pedido_item': item.pk})
    return resultado


def para_pedido(pedido) -> bool:
    """Na abertura do documento pelo conferente: se ele tem item sem código, agenda a releitura
    no Senior (task `preencher_eans_pedido`, no máximo uma vez a cada `INTERVALO_PEDIDO_S`). Não
    consulta o Oracle dentro da requisição — a tela relê o detalhe a cada 15 s e o pool do Oracle
    não tem timeout; o código aparece na próxima atualização. Nunca levanta. True = agendou."""
    try:
        if not itens_sem_codigo().filter(pedido=pedido).exists():
            return False
        if not cache.add(f'ean_vazio_pedido_{pedido.pk}', 1, INTERVALO_PEDIDO_S):
            return False
        from .tasks import preencher_eans_pedido
        preencher_eans_pedido.delay(pedido.pk)
        return True
    except Exception as e:
        logger.error(f'para_pedido({pedido.pk}): {e}')
        return False
