"""Embalagens do Senior na conferência (2026-12-01).

O conferente escolhe a embalagem ao abrir cada volume (obrigatório nos clientes novos); o
sistema já deixa marcada a do produto (E075DER.CODEMB). Na tela do conferente o volume é só
"Volume N"; a embalagem real (descrição + medidas) aparece em Conferidos para o setor de
cotação de frete, que antes precisava ir ao pátio ver o tipo de caixa.

- `sincronizar()` — beat `sincronizar_embalagens`: copia a E059EMB (codemb 1–90 desde
  2026-12-08, `senior.oracle.EMBALAGEM_CODIGO_MAX`; antes 1–98) para `Embalagem` e refaz o
  espelho `EmbalagemDerivacao`. A que some da leitura vira inativa (sai da lista do conferente;
  volume que já a usa continua com ela). Oracle fora → não mexe em nada.
- `sugestoes(itens)` — {item_id: codemb} pela derivação do item, lido na hora (o cadastro
  ainda está sendo preenchido; nada fica copiado no PedidoItem).
- `exige_embalagem(request)` — web e APK ≥ `VERSAO_APP_MINIMA` têm que mandar a embalagem;
  APK antigo continua abrindo volume do jeito antigo até ser atualizado.
"""
import logging
from decimal import Decimal, InvalidOperation

from django.db import transaction

from .models import Embalagem, EmbalagemDerivacao

logger = logging.getLogger(__name__)

# Primeira versão do coletor com a escolha de embalagem
VERSAO_APP_MINIMA = '0.15.22'


def _cm(valor_m):
    """Metros (Senior) → cm com 2 casas; zero/vazio → None."""
    try:
        d = Decimal(str(valor_m))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return (d * 100).quantize(Decimal('0.01')) if d > 0 else None


def sincronizar() -> dict:
    from apps.senior.oracle import CODEMP_CADASTRO, QUERY_EMBALAGEM_DERIVACOES, QUERY_EMBALAGENS, sql
    from apps.senior.tasks import _oracle_fetch_safe

    linhas = _oracle_fetch_safe(QUERY_EMBALAGENS)
    # a cópia não tem empresa na chave: lê o cadastro de referência (2026-12-18)
    derivacoes = _oracle_fetch_safe(sql(QUERY_EMBALAGEM_DERIVACOES, CODEMP_CADASTRO))
    # Leitura vazia é tratada como falha: desativaria todas as embalagens e, com a escolha
    # obrigatória, ninguém conseguiria abrir volume. Fica o que já estava copiado.
    if not linhas or derivacoes is None:
        logger.warning('sincronizar_embalagens: leitura vazia ou Oracle fora — nada alterado')
        return {'falha_oracle': True}

    novas = atualizadas = 0
    vistos = set()
    with transaction.atomic():
        for r in linhas:
            codigo = int(r['codemb'])
            vistos.add(codigo)
            dados = {
                'descricao': str(r.get('desemb') or '').strip()[:60] or f'Embalagem {codigo}',
                'abreviacao': str(r.get('abremb') or '').strip()[:20],
                'comprimento': _cm(r.get('comemb')),
                'largura': _cm(r.get('laremb')),
                'altura': _cm(r.get('altemb')),
                'ativa': True,
            }
            emb = Embalagem.objects.filter(codigo=codigo).first()
            if emb is None:
                Embalagem.objects.create(codigo=codigo, **dados)
                novas += 1
            elif any(getattr(emb, k) != v for k, v in dados.items()):
                for k, v in dados.items():
                    setattr(emb, k, v)
                emb.save()
                atualizadas += 1
        inativadas = Embalagem.objects.filter(ativa=True).exclude(codigo__in=vistos).update(ativa=False)

        espelho = {}
        for r in derivacoes:
            codpro = str(r.get('codpro') or '').strip()
            codder = str(r.get('codder') or '').strip()
            if codpro:
                espelho[(codpro, codder)] = int(r['codemb'])
        EmbalagemDerivacao.objects.all().delete()
        EmbalagemDerivacao.objects.bulk_create(
            EmbalagemDerivacao(codpro=p, codder=d, codemb=c) for (p, d), c in espelho.items()
        )

    resultado = {'embalagens': len(vistos), 'novas': novas, 'atualizadas': atualizadas,
                 'inativadas': inativadas, 'derivacoes': len(espelho)}
    if novas or atualizadas or inativadas:
        logger.info('sincronizar_embalagens: %s', resultado)
    return resultado


def sugestoes(itens) -> dict[int, int]:
    """{item_id: codemb} das derivações com embalagem ativa no cadastro."""
    itens = [i for i in itens if i.codpro]
    if not itens:
        return {}
    produtos = {i.codpro for i in itens}
    mapa = {
        (p, d): c for p, d, c in
        EmbalagemDerivacao.objects.filter(codpro__in=produtos).values_list('codpro', 'codder', 'codemb')
    }
    ativas = set(Embalagem.objects.filter(ativa=True).values_list('codigo', flat=True))
    saida = {}
    for i in itens:
        c = mapa.get((i.codpro, i.codder))
        if c in ativas:
            saida[i.id] = c
    return saida


def serializar(emb: Embalagem | None) -> dict | None:
    if emb is None:
        return None
    return {
        'codigo': emb.codigo,
        'descricao': emb.descricao,
        'abreviacao': emb.abreviacao,
        'tipo': emb.tipo,
        'comprimento': float(emb.comprimento) if emb.comprimento is not None else None,
        'largura': float(emb.largura) if emb.largura is not None else None,
        'altura': float(emb.altura) if emb.altura is not None else None,
    }


def exige_embalagem(request) -> bool:
    """Web (sem X-App-Versao) e coletor a partir de VERSAO_APP_MINIMA têm que escolher."""
    from apps.app_mobile.services import CABECALHO_VERSAO, tupla
    versao = request.META.get(CABECALHO_VERSAO)
    if not versao:
        return True
    return tupla(versao) >= tupla(VERSAO_APP_MINIMA)


class EmbalagemInvalida(Exception):
    pass


def resolver(codigo, request=None, *, obrigatoria: bool | None = None) -> Embalagem | None:
    """Embalagem ativa pelo código vindo do cliente. Sem código: None se o cliente é antigo
    (`exige_embalagem` falso), senão EmbalagemInvalida."""
    if codigo in (None, ''):
        if obrigatoria is None:
            obrigatoria = exige_embalagem(request) if request is not None else True
        if obrigatoria:
            raise EmbalagemInvalida('escolha a embalagem do volume (se a lista não aparece, atualize a página)')
        return None
    try:
        codigo = int(codigo)
    except (TypeError, ValueError):
        raise EmbalagemInvalida('embalagem inválida')
    emb = Embalagem.objects.filter(codigo=codigo, ativa=True).first()
    if emb is None:
        raise EmbalagemInvalida(f'embalagem {codigo} não existe ou foi desativada no Senior')
    return emb
