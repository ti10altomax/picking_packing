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

Empresa (2026-12-18): o cadastro de produto do Senior é por empresa. O item é procurado no
cadastro da empresa do documento e, se lá não tem barra, no cadastro de referência
(`oracle.CODEMP_CADASTRO`, a empresa 1) — o da empresa 8 é uma cópia incompleta do da 1
(458 derivações com barra só na 1, nenhuma barra diferente; medido em 18/12).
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
    from apps.core.empresas import codigo_senior
    from apps.pedidos.models import PedidoItem
    from .oracle import CODEMP_CADASTRO, QUERY_DERIVACOES, fetch, sql
    from .tasks import codigo_barras

    # (id, produto, derivação, empresa do documento)
    itens = [(pk, codpro, (codder or '').strip(), empresa_id)
             for pk, codpro, codder, empresa_id in itens.values_list('id', 'codpro', 'codder', 'pedido__empresa_id')]
    resultado = {'itens': len(itens), 'produtos': len({i[1] for i in itens}), 'atualizados': 0}
    if not itens:
        return resultado

    def _ler(codemp, produtos) -> dict:
        derivacoes: dict[tuple[str, str], tuple] = {}
        consulta = sql(QUERY_DERIVACOES, codemp)
        for n in range(0, len(produtos), LOTE):
            lote = produtos[n:n + LOTE]
            for r in fetch(consulta.format(marcadores=', '.join(f':{k + 1}' for k in range(len(lote)))), lote):
                chave = (str(r['codpro']).strip(), str(r['codder'] or '').strip())
                derivacoes[chave] = (r.get('codbar'), r.get('codgtn'))
        return derivacoes

    def _codigo(derivacoes, codpro, codder) -> str:
        proprio = derivacoes.get((codpro, codder), (None, None))
        base = derivacoes.get((codpro, re.sub(r'\d+$', '', codder)), (None, None))
        return codigo_barras(proprio[0], proprio[1], base[0])

    por_empresa: dict[int, list] = {}
    for item in itens:
        por_empresa.setdefault(codigo_senior(item[3]), []).append(item)

    achados: dict[int, str] = {}
    da_referencia = 0
    try:
        for codemp, grupo in sorted(por_empresa.items()):
            derivacoes = _ler(codemp, sorted({i[1] for i in grupo}))
            faltam = []
            for item in grupo:
                ean = _codigo(derivacoes, item[1], item[2])
                if ean:
                    achados[item[0]] = ean
                else:
                    faltam.append(item)
            if faltam and codemp != CODEMP_CADASTRO:
                referencia = _ler(CODEMP_CADASTRO, sorted({i[1] for i in faltam}))
                for item in faltam:
                    ean = _codigo(referencia, item[1], item[2])
                    if ean:
                        achados[item[0]] = ean
                        da_referencia += 1
    except Exception as e:
        logger.error(f'preencher_vazios: Oracle falhou: {e}')
        return {**resultado, 'falha_oracle': True}

    for pk, codpro, codder, _ in itens:
        ean = achados.get(pk)
        if ean:
            # O filtro repete a condição: se outro processo já preencheu, não sobrescreve.
            feitos = PedidoItem.objects.filter(pk=pk).filter(Q(ean='') | Q(ean='0')).update(ean=ean[:20])
            if feitos:
                resultado['atualizados'] += 1
                logger.info(f'item {pk} ({codpro}-{codder}) ganhou código {ean}',
                            extra={'pedido_item': pk})
    if da_referencia:
        resultado['do_cadastro_de_referencia'] = da_referencia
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
