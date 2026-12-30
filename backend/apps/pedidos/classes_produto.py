"""Família e marca de cada produto (2026-12-30) — filtro das notas do e-commerce.

O conferente do e-commerce não tem a nota na mão: escolhe na tela por marketplace → família →
marca (ex.: Shopee → cueca → Reebok). O Separa não guardava nenhuma das duas; ficam aqui, numa
cópia do cadastro do Senior com a chave só no produto:

- `sincronizar()` — beat `sincronizar_classes_produto` (30 min): relê E075PRO + E012FAM + E076MAR
  do cadastro de referência e acerta a cópia (cria, atualiza, apaga o que saiu do Senior);
- `mapa(codpros)` — o que a tela precisa: `{codpro: (codfam, familia, codmar, marca)}`;
- `pedir_sincronia()` — a tela achou produto sem cópia (logo depois do deploy, ou produto novo):
  agenda a tarefa, no máximo uma vez a cada 5 min, sem esperar o Senior dentro da requisição.
  Se a cópia já foi refeita com sucesso na última meia hora, não agenda: o produto que continua
  sem cópia não está no cadastro de referência, e pedir de novo não o traria (a tela ficaria
  pedindo a leitura do Senior a cada 5 min enquanto a nota estivesse na lista).

Medido nas vendas da empresa 8 / filial 1 em 30 dias (2.215 linhas): todo item tinha família e
marca, iguais às da empresa 1 — por isso a leitura é só do cadastro de referência.
"""
import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from .models import ProdutoClasse

logger = logging.getLogger(__name__)

CAMPOS = ('codfam', 'familia', 'codmar', 'marca')
_CHAVE_PEDIDO = 'classes_produto:sincronia_pedida'
ESPERA_PEDIDO_S = 300
TAREFA = 'sincronizar_classes_produto'
# intervalo do beat: com uma cópia boa mais nova que isso, a tela não pede outra
COPIA_RECENTE_S = 1800


def _texto(valor, tamanho) -> str:
    return str(valor or '').strip()[:tamanho]


def sincronizar() -> dict:
    from apps.senior.oracle import CODEMP_CADASTRO, QUERY_PRODUTO_CLASSES, sql
    from apps.senior.tasks import _oracle_fetch_safe

    linhas = _oracle_fetch_safe(sql(QUERY_PRODUTO_CLASSES, CODEMP_CADASTRO))
    # Leitura vazia = falha (Oracle fora): apagaria a cópia e o filtro ficaria sem família
    if not linhas:
        logger.warning('sincronizar_classes_produto: leitura vazia ou Oracle fora — nada alterado')
        return {'falha_oracle': True}

    lidos = {}
    for r in linhas:
        codpro = _texto(r.get('codpro'), 20)
        if codpro:
            lidos[codpro] = {
                'codfam': _texto(r.get('codfam'), 10),
                'familia': _texto(r.get('desfam'), 60),
                'codmar': _texto(r.get('codmar'), 10),
                'marca': _texto(r.get('nommar'), 60),
            }

    novos, mudados = [], []
    agora = timezone.now()
    with transaction.atomic():
        atuais = {c.codpro: c for c in ProdutoClasse.objects.all()}
        for codpro, dados in lidos.items():
            atual = atuais.get(codpro)
            if atual is None:
                novos.append(ProdutoClasse(codpro=codpro, **dados))
            elif any(getattr(atual, k) != v for k, v in dados.items()):
                for k, v in dados.items():
                    setattr(atual, k, v)
                atual.atualizado_em = agora  # o bulk_update não aciona o auto_now
                mudados.append(atual)
        if novos:
            ProdutoClasse.objects.bulk_create(novos, batch_size=1000)
        if mudados:
            ProdutoClasse.objects.bulk_update(mudados, CAMPOS + ('atualizado_em',), batch_size=1000)
        sairam = [c for c in atuais if c not in lidos]
        if sairam:
            ProdutoClasse.objects.filter(codpro__in=sairam).delete()

    resultado = {'produtos': len(lidos), 'novos': len(novos), 'atualizados': len(mudados), 'apagados': len(sairam)}
    if novos or mudados or sairam:
        logger.info('sincronizar_classes_produto: %s', resultado)
    return resultado


def mapa(codpros) -> dict:
    """`{codpro: (codfam, familia, codmar, marca)}` dos produtos pedidos que têm cópia."""
    codpros = {c for c in codpros if c}
    if not codpros:
        return {}
    return {
        c['codpro']: (c['codfam'], c['familia'], c['codmar'], c['marca'])
        for c in ProdutoClasse.objects.filter(codpro__in=codpros).values('codpro', *CAMPOS)
    }


def _copia_recente() -> bool:
    from apps.core.models import ExecucaoTarefa
    desde = timezone.now() - timedelta(seconds=COPIA_RECENTE_S)
    return ExecucaoTarefa.objects.filter(
        tarefa__endswith=TAREFA, status=ExecucaoTarefa.Status.OK, iniciada_em__gte=desde,
    ).exists()


def pedir_sincronia() -> bool:
    """Agenda a tarefa de cópia (no máximo uma vez a cada 5 min por processo, e só se a cópia
    não foi refeita com sucesso há pouco). Nunca levanta: é chamada de dentro da tela do conferente."""
    try:
        if not cache.add(_CHAVE_PEDIDO, 1, ESPERA_PEDIDO_S):
            return False
        if _copia_recente():
            return False
        from apps.senior.tasks import sincronizar_classes_produto
        sincronizar_classes_produto.delay()
        return True
    except Exception:
        logger.exception('classes_produto: não foi possível agendar a sincronia')
        return False
