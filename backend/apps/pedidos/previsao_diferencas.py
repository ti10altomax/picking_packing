"""Previsto × realizado, nota por nota (Gestão → Previsão → "Notas com diferença", 2026-12-15,
pedido da chefia: "um relatório das notas com diferença entre o previsto e o realizado, para
verificar se é cadastro e melhorar a previsão").

É a lista por trás do gráfico "Previsto × real" do card "De onde vêm os números" — mesmas notas
e mesma conta do `previsao._backtest`:

  - entram as conferências com `conferencia_concluida` no período (a que fechou com sobra e
    espera o Pátio só entra quando o Pátio conclui);
  - **previsto** = a regra das leituras (`previsao.leituras_detalhe`) aplicada às quantidades
    conferidas, com o **cadastro de hoje** — cadastro corrigido no Senior muda o previsto das
    notas antigas na passada seguinte do espelho (30 min);
  - **real** = leituras que o conferente fez (`item_bipado` + `fardo_op_lido`), contando as que
    depois foram apagadas e refeitas. O retrabalho (`volume_item_removido`, `fardo_op_desfeito`)
    vai em coluna própria para não parecer erro de cadastro.

Por produto (`produtos`) a comparação diz onde está a diferença: o que o cadastro tem (caixa,
QTDEMB, multiplicador, fardo misturado), o que a regra previu e como o conferente lançou de fato
(quantas leituras de quantas peças). A leitura de uma OP com vários itens conta no primeiro item
dela, dos dois lados. A sobra de fardo misturado prevista como uma leitura por tamanho
(`prev.fracao`, 2026-12-16) aparece em "leituras de várias peças".

A lista por nota fica guardada `CACHE_S` no processo (o cálculo lê todas as leituras do período).
"""
import datetime as dt
from collections import Counter, defaultdict

from django.core.cache import cache
from django.db.models.fields.json import KT
from django.utils import timezone

from . import previsao
from .models import Pedido, PedidoItem, PedidoLog

DIAS_PADRAO = previsao.CALIBRACAO_DIAS
DIAS_MAX = 62
POR_PAGINA = 100
CACHE_S = 600
ACOES_RARAS = ('fardo_op_lido', 'volume_item_removido', 'fardo_op_desfeito')
ORDENS = ('diferenca', 'pct', 'recentes')
SENTIDOS = ('diferenca', 'previsto', 'real', 'todas')


def dias_validos(valor) -> int:
    try:
        return min(max(int(valor), 1), DIAS_MAX)
    except (TypeError, ValueError):
        return DIAS_PADRAO


def _periodo(dias: int):
    tz = timezone.get_current_timezone()
    hoje = timezone.localdate()
    de = hoje - dt.timedelta(days=dias)
    inicio = timezone.make_aware(dt.datetime.combine(de, dt.time.min), tz)
    fim = timezone.make_aware(dt.datetime.combine(hoje + dt.timedelta(days=1), dt.time.min), tz)
    return de, hoje, inicio, fim


def _inteiro(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Leituras reais
# ---------------------------------------------------------------------------

def _linha_real() -> dict:
    return {'ops': 0, 'pecas_op': 0, 'bips': Counter(), 'removidos': 0, 'pecas_removidas': 0}


def _reais(pedido_ids, chave_do_item: dict, chave_do_sku: dict) -> tuple[dict, dict]:
    """Lê o log das leituras: ({pedido: {(codpro, codder): linha}}, {pedido: OPs desfeitas})."""
    por = defaultdict(lambda: defaultdict(_linha_real))
    ops_desfeitas = Counter()

    def chave(pid, item_id, sku):
        k = chave_do_item.get(item_id)
        if k and k[0] == pid:
            return k[1]
        # lançamento de um item que não é mais deste documento (transferência de cancelado)
        return chave_do_sku.get((pid, sku)) or ('', sku or '?')

    # os bips são quase todas as linhas: vêm só os três campos do payload (texto), sem montar o JSON
    for pid, item_id, sku, qtd in (PedidoLog.objects.filter(pedido_id__in=pedido_ids, acao='item_bipado')
                                   .values_list('pedido_id', KT('payload__item_id'), KT('payload__sku'), KT('payload__qtd'))
                                   .iterator(chunk_size=5000)):
        por[pid][chave(pid, _inteiro(item_id) or None, sku)]['bips'][_inteiro(qtd) or 1] += 1

    for pid, acao, payload in (PedidoLog.objects.filter(pedido_id__in=pedido_ids, acao__in=ACOES_RARAS)
                               .values_list('pedido_id', 'acao', 'payload').iterator(chunk_size=2000)):
        payload = payload or {}
        if acao == 'fardo_op_lido':
            for i, item in enumerate(payload.get('itens') or []):
                linha = por[pid][chave(pid, item.get('item_id'), item.get('sku'))]
                linha['pecas_op'] += _inteiro(item.get('qtd'))
                if i == 0:
                    linha['ops'] += 1
            if not payload.get('itens'):
                por[pid][('', 'OP')]['ops'] += 1
        elif acao == 'volume_item_removido':
            linha = por[pid][chave(pid, payload.get('item_id'), payload.get('sku'))]
            linha['removidos'] += 1
            linha['pecas_removidas'] += _inteiro(payload.get('qtd_removida'))
        else:
            ops_desfeitas[pid] += 1
    return por, ops_desfeitas


# ---------------------------------------------------------------------------
# Uma nota, produto por produto
# ---------------------------------------------------------------------------

def _mais_usado(bips: Counter):
    """(peças por leitura, parte das peças) do jeito de lançar mais usado — None sem bips."""
    total = sum(q * n for q, n in bips.items())
    if not total:
        return None
    qtd, n = max(bips.items(), key=lambda x: (x[0] * x[1], x[0]))
    return qtd, qtd * n / total


def _de_quanto(qtd: int) -> str:
    """Como o conferente lançou: pelos botões ×2…×12 ou digitando a quantidade no Qtd."""
    if qtd <= 1:
        return 'peça a peça'
    if qtd in previsao.MULTIPLICADORES:
        return f'de {qtd} em {qtd}'
    return f'pelo Qtd, {qtd} peças por leitura'


def _observacao(linha: dict) -> str:
    """O que explica a diferença da linha, em uma frase curta (vazio = sem diferença)."""
    if not linha['dif'] and not linha['removidos']:
        return ''
    prev, real, cad = linha['prev'], linha['real'], linha['cadastro']
    partes = []
    if linha['dif']:
        if real['ops'] < prev['ops']:
            origem = 'Fardo cadastrado' if cad['fardo'] else f'Caixa de {cad["caixa"]} no cadastro'
            lidas = 'nenhuma lida' if not real['ops'] else f'{real["ops"]} lida{"s" if real["ops"] > 1 else ""}'
            partes.append(f'{origem}: {prev["ops"]} OP prevista{"s" if prev["ops"] > 1 else ""}, {lidas}.')
        elif real['ops'] > prev['ops']:
            partes.append('OP lida sem caixa nem fardo no cadastro.' if not prev['ops']
                          else f'Mais OPs lidas ({real["ops"]}) que as previstas ({prev["ops"]}).')
        usado = _mais_usado(linha['_bips'])
        if prev.get('fracao'):
            # sobra de fardo misturado: prevista como uma leitura (a quantidade digitada no Qtd)
            if usado and usado[1] >= 0.5 and usado[0] <= 1:
                partes.append('Sobra do fardo misturado prevista como uma leitura com a quantidade; lançado peça a peça.')
            elif real['bips'] > prev['mult']:
                partes.append(f'Sobra do fardo misturado prevista como uma leitura com a quantidade; '
                              f'lançado em {real["bips"]} leituras.')
        elif usado and usado[1] >= 0.5:
            qtd = usado[0]
            if cad['mult'] > 1 and qtd != cad['mult']:
                partes.append(f'Cadastro ×{cad["mult"]}; lançado {_de_quanto(qtd)}.')
            elif cad['mult'] <= 1 and qtd > 1:
                partes.append(f'Sem multiplicador no cadastro (QTDEMB {cad["qtdemb"]}); lançado {_de_quanto(qtd)}.')
    if linha['removidos']:
        n = linha['removidos']
        partes.append(f'{n} leitura{"s" if n > 1 else ""} apagada{"s" if n > 1 else ""} e refeita{"s" if n > 1 else ""}.')
    return ' '.join(partes)


def _produtos(conferidas: dict, reais: dict, itens: dict, ctx) -> list[dict]:
    """Linhas de uma nota. `conferidas` = {(codpro, codder): peças}; `reais` = linhas do log;
    `itens` = {(codpro, codder): (sku, descricao)}."""
    det = previsao.leituras_detalhe(conferidas, ctx)
    linhas = []
    for k in sorted(set(det) | set(reais)):
        p = det.get(k) or {'ops': 0, 'mult': 0, 'unit': 0, 'fardos': 0, 'fracao': 0}
        r = reais.get(k) or _linha_real()
        codpro, codder = k
        sku, descricao = itens.get(k) or (codder if not codpro else f'{codpro}-{codder}', '')
        qtdemb = ctx.qtdemb(codpro, codder)
        bips = r['bips']
        n_bips = sum(bips.values())
        linha = {
            'sku': sku, 'descricao': descricao, 'pecas': conferidas.get(k, 0),
            'cadastro': {'caixa': ctx.caixa(codpro, codder) if k not in ctx.em_fardo else 0, 'qtdemb': qtdemb,
                         'mult': previsao.multiplicador(qtdemb), 'fardo': k in ctx.em_fardo},
            # sem multiplicador no cadastro e com peças previstas uma a uma: é onde o cadastro pesa
            'sem_mult': previsao.multiplicador(qtdemb) <= 1 and p['unit'] > 0,
            'prev': {'ops': p['ops'], 'mult': p['mult'], 'unit': p['unit'], 'fardos': p['fardos'],
                     'fracao': p['fracao'], 'total': p['ops'] + p['mult'] + p['unit']},
            'real': {'ops': r['ops'], 'bips': n_bips, 'total': r['ops'] + n_bips, 'pecas_op': r['pecas_op'],
                     'de_uma': sum(n for q, n in bips.items() if q <= 1),
                     # como lançou: [peças por leitura, quantas leituras], o que levou mais peças primeiro
                     'lancou': [[q, n] for q, n in sorted(bips.items(), key=lambda x: (-x[0] * x[1], -x[0]))[:6]]},
            'removidos': r['removidos'],
            '_bips': bips,
        }
        linha['dif'] = linha['real']['total'] - linha['prev']['total']
        linha['obs'] = _observacao(linha)
        linhas.append(linha)
    linhas.sort(key=lambda x: (-abs(x['dif']), x['sku']))
    for linha in linhas:
        del linha['_bips']
    return linhas


def _nota(d: dict, produtos: list[dict], ops_desfeitas: int) -> dict | None:
    prev = {k: sum(p['prev'][k] for p in produtos) for k in ('ops', 'mult', 'unit', 'total')}
    real_ops = sum(p['real']['ops'] for p in produtos)
    de_uma = sum(p['real']['de_uma'] for p in produtos)
    bips = sum(p['real']['bips'] for p in produtos)
    real = {'ops': real_ops, 'mult': bips - de_uma, 'unit': de_uma, 'total': real_ops + bips}
    if not prev['total'] or not real['total']:
        return None            # igual ao gráfico: nota sem leitura dos dois lados não entra
    dif = real['total'] - prev['total']
    maior = next((p for p in produtos if p['dif']), None)
    return {
        **d,
        'pecas': sum(p['pecas'] for p in produtos),
        'prev': prev, 'real': real, 'dif': dif,
        'pct': round(dif / prev['total'] * 100, 1),
        'desfeitas': sum(p['removidos'] for p in produtos) + ops_desfeitas,
        'sem_mult': sum(1 for p in produtos if p['sem_mult']),
        'produtos_com_diferenca': sum(1 for p in produtos if p['dif']),
        'causa': f'{maior["sku"]}: {maior["obs"]}' if maior and maior['obs'] else (maior['sku'] if maior else ''),
    }


# ---------------------------------------------------------------------------
# Todas as notas do período
# ---------------------------------------------------------------------------

def _carregar(dias: int, com_produtos: bool = False, empresas=None) -> dict:
    """`empresas` = empresas de quem pede (apps.core.empresas.empresas_de; None = sem filtro)."""
    de, ate, inicio, fim = _periodo(dias)
    concluida = {}
    escopo = {} if empresas is None else {'pedido__empresa_id__in': list(empresas)}
    for pid, quando in (PedidoLog.objects.filter(acao='conferencia_concluida', criado_em__gte=inicio, criado_em__lt=fim, **escopo)
                        .values_list('pedido_id', 'criado_em').order_by('criado_em')):
        concluida[pid] = quando
    ids = list(concluida)
    chave_do_item, chave_do_sku = {}, {}
    conferidas = defaultdict(lambda: defaultdict(int))
    itens = defaultdict(dict)
    for iid, pid, sku, descricao, codpro, codder, separada in (
            PedidoItem.objects.filter(pedido_id__in=ids)
            .values_list('id', 'pedido_id', 'sku', 'descricao', 'codpro', 'codder', 'qtd_separada').iterator()):
        k = ((codpro or '').strip(), (codder or '').strip())
        chave_do_item[iid] = (pid, k)
        chave_do_sku[(pid, sku)] = k
        itens[pid].setdefault(k, (sku, descricao or ''))
        if separada > 0:
            conferidas[pid][k] += separada
    reais, ops_desfeitas = _reais(ids, chave_do_item, chave_do_sku)
    ctx = previsao.Contexto({p for f in conferidas.values() for p, _ in f})

    notas, produtos_por_nota = [], {}
    for p in (Pedido.objects.filter(id__in=ids).select_related('conferente', 'sequencia')
              .only('id', 'tipo', 'numero_externo', 'nf_numero', 'cliente', 'conferente__username',
                    'conferente__first_name', 'conferente__last_name', 'sequencia__numero')):
        produtos = _produtos(conferidas.get(p.id, {}), reais.get(p.id, {}), itens.get(p.id, {}), ctx)
        u = p.conferente
        nota = _nota({
            'id': p.id, 'tipo': p.tipo, 'numero': p.numero_externo, 'nf_numero': p.nf_numero or '',
            'cliente': p.cliente or '',
            'conferente': ((f'{u.first_name} {u.last_name}'.strip() or u.username) if u else ''),
            'sequencia': p.sequencia.numero if p.sequencia_id else None,
            'concluida_em': concluida[p.id].isoformat(),
        }, produtos, ops_desfeitas.get(p.id, 0))
        if nota:
            notas.append(nota)
            if com_produtos:
                produtos_por_nota[p.id] = produtos
    return {'de': de.isoformat(), 'ate': ate.isoformat(), 'dias': dias,
            'calculado_em': timezone.now().isoformat(), 'notas': notas, 'produtos': produtos_por_nota}


def _notas(dias: int, atualizar: bool = False, empresas=None) -> dict:
    from apps.core.empresas import chave_cache
    # a lista guardada é de um conjunto de empresas: a chave leva o conjunto (2026-12-17)
    chave = f'previsao_diferencas:{dias}:{chave_cache(empresas)}'
    dados = None if atualizar else cache.get(chave)
    if dados is None:
        dados = _carregar(dias, empresas=empresas)
        cache.set(chave, dados, CACHE_S)
    return dados


def _resumo(notas: list[dict]) -> dict:
    previsto = sum(n['prev']['total'] for n in notas)
    real = sum(n['real']['total'] for n in notas)
    a_mais = [n for n in notas if n['pct'] < -10]      # a regra previu leituras a mais
    a_menos = [n for n in notas if n['pct'] > 10]      # o conferente fez leituras a mais
    erro = sum(abs(n['dif']) for n in notas)
    maiores = sorted((abs(n['dif']) for n in notas), reverse=True)[:20]
    return {
        'documentos': len(notas), 'previsto': previsto, 'real': real,
        'fator': round(real / previsto, 3) if previsto else None,
        'exatas': sum(1 for n in notas if not n['dif']),
        'ate_10': sum(1 for n in notas if n['dif'] and abs(n['pct']) <= 10),
        'previsto_a_mais': {'documentos': len(a_mais), 'leituras': sum(-n['dif'] for n in a_mais)},
        'real_a_mais': {'documentos': len(a_menos), 'leituras': sum(n['dif'] for n in a_menos)},
        'erro_total': erro,
        'parte_das_20_maiores': round(sum(maiores) / erro * 100) if erro else 0,
    }


def _filtrar(notas, sentido, ordem, busca, sem_mult) -> list[dict]:
    if sentido == 'previsto':
        notas = [n for n in notas if n['dif'] < 0]
    elif sentido == 'real':
        notas = [n for n in notas if n['dif'] > 0]
    elif sentido != 'todas':
        notas = [n for n in notas if n['dif']]
    if sem_mult:
        notas = [n for n in notas if n['sem_mult']]
    busca = (busca or '').strip().lower()
    if busca:
        notas = [n for n in notas if busca in n['numero'].lower() or busca in n['nf_numero'].lower()
                 or busca in n['cliente'].lower() or busca in n['conferente'].lower()]
    if ordem == 'pct':
        return sorted(notas, key=lambda n: (-abs(n['pct']), -abs(n['dif'])))
    if ordem == 'recentes':
        return sorted(notas, key=lambda n: n['concluida_em'], reverse=True)
    return sorted(notas, key=lambda n: (-abs(n['dif']), n['concluida_em']))


def relatorio(dias=DIAS_PADRAO, sentido='diferenca', ordem='diferenca', busca='', sem_mult=False,
              pagina=1, atualizar=False, empresas=None) -> dict:
    dados = _notas(dias, atualizar, empresas)
    sentido = sentido if sentido in SENTIDOS else 'diferenca'
    ordem = ordem if ordem in ORDENS else 'diferenca'
    filtradas = _filtrar(dados['notas'], sentido, ordem, busca, sem_mult)
    paginas = max(1, -(-len(filtradas) // POR_PAGINA))
    pagina = min(max(int(pagina or 1), 1), paginas)
    return {
        'de': dados['de'], 'ate': dados['ate'], 'dias': dados['dias'], 'calculado_em': dados['calculado_em'],
        'resumo': _resumo(dados['notas']),
        'total': len(filtradas), 'pagina': pagina, 'paginas': paginas, 'por_pagina': POR_PAGINA,
        'linhas': filtradas[(pagina - 1) * POR_PAGINA: pagina * POR_PAGINA],
    }


def produtos_da_nota(pedido_id: int) -> list[dict]:
    """A nota aberta produto por produto (calculado na hora, só dela)."""
    conferidas, itens = defaultdict(int), {}
    chave_do_item, chave_do_sku = {}, {}
    for iid, sku, descricao, codpro, codder, separada in (
            PedidoItem.objects.filter(pedido_id=pedido_id)
            .values_list('id', 'sku', 'descricao', 'codpro', 'codder', 'qtd_separada')):
        k = ((codpro or '').strip(), (codder or '').strip())
        chave_do_item[iid] = (pedido_id, k)
        chave_do_sku[(pedido_id, sku)] = k
        itens.setdefault(k, (sku, descricao or ''))
        if separada > 0:
            conferidas[k] += separada
    reais, _ = _reais([pedido_id], chave_do_item, chave_do_sku)
    ctx = previsao.Contexto({p for p, _ in conferidas})
    return _produtos(conferidas, reais.get(pedido_id, {}), itens, ctx)


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

def _lancou_texto(lancou) -> str:
    return ' · '.join(f'{n} × {"1 peça" if q <= 1 else f"{q} peças"}' for q, n in lancou)


def excel(dias=DIAS_PADRAO, empresas=None) -> tuple[bytes, str]:
    """Duas abas: as notas do período (todas) e os produtos com diferença de cada uma."""
    from .planilha import xlsx

    dados = _carregar(dias, com_produtos=True, empresas=empresas)
    notas = sorted(dados['notas'], key=lambda n: (-abs(n['dif']), n['concluida_em']))
    doc = lambda n: f'{"NF" if n["tipo"] == "nota_fiscal" else "Pedido"} {n["numero"]}'   # noqa: E731
    aba_notas = [
        [doc(n), n['nf_numero'] if n['tipo'] != 'nota_fiscal' else '', n['cliente'], n['conferente'], n['sequencia'],
         timezone.localtime(dt.datetime.fromisoformat(n['concluida_em'])), n['pecas'],
         n['prev']['ops'], n['prev']['mult'], n['prev']['unit'], n['prev']['total'],
         n['real']['ops'], n['real']['mult'], n['real']['unit'], n['real']['total'],
         n['dif'], n['pct'], n['desfeitas'], n['sem_mult'], n['causa']]
        for n in notas
    ]
    aba_produtos = []
    for n in notas:
        for p in dados['produtos'].get(n['id'], []):
            if not p['dif'] and not p['removidos']:
                continue
            c = p['cadastro']
            aba_produtos.append([
                doc(n), p['sku'], p['descricao'], p['pecas'],
                c['caixa'] or None, c['qtdemb'] or None, c['mult'] if c['mult'] > 1 else None,
                'sim' if c['fardo'] else '', 'sim' if p['sem_mult'] else '',
                p['prev']['ops'], p['prev']['mult'], p['prev']['unit'], p['prev']['total'],
                p['real']['ops'], p['real']['bips'], p['real']['total'], p['dif'],
                _lancou_texto(p['real']['lancou']), p['removidos'], p['obs'],
            ])
    conteudo = xlsx([
        ('Notas', [
            ('Documento', 16), ('NF do pedido', 12), ('Cliente', 36), ('Conferente', 22), ('Sequência', 10),
            ('Concluída em', 17), ('Peças', 9),
            ('Previsto OP', 11), ('Previsto ×mult.', 13), ('Previsto uma a uma', 16), ('Previsto total', 13),
            ('Real OP', 9), ('Real de várias peças', 17), ('Real uma a uma', 14), ('Real total', 11),
            ('Diferença (real − previsto)', 22), ('Diferença %', 11), ('Leituras desfeitas', 15),
            ('Produtos sem multiplicador', 22), ('Maior diferença', 70),
        ], aba_notas),
        ('Produtos com diferença', [
            ('Documento', 16), ('Produto', 20), ('Descrição', 40), ('Peças conferidas', 14),
            ('Caixa (cadastro)', 14), ('QTDEMB', 9), ('Multiplicador', 12), ('Fardo misturado', 14),
            ('Sem multiplicador', 15),
            ('Previsto OP', 11), ('Previsto ×mult.', 13), ('Previsto uma a uma', 16), ('Previsto total', 13),
            ('Real OP', 9), ('Real bips', 10), ('Real total', 11), ('Diferença', 10),
            ('Como lançou', 34), ('Leituras desfeitas', 15), ('Observação', 70),
        ], aba_produtos),
    ])
    nome = f'previsao-diferencas-{dados["dias"]}-dias-{timezone.localtime():%Y-%m-%d-%H%M}.xlsx'
    return conteudo, nome
