"""Desempenho dos conferentes num período (Gestão → Desempenho, 2026-12-03, pedido da chefia).

Tudo sai do `PedidoLog` — vale para qualquer data, inclusive antes desta tela existir (menos as
leituras recusadas pela tela, que só passaram a ser registradas em 2026-12-03: `recusas_desde`).

O que cada número quer dizer (as mesmas frases estão na tela e na ajuda):

  - **leituras certas**: `item_bipado` (bips, e as peças que eles lançaram — o multiplicador e o
    modal de quantidade lançam mais de uma por bip) e `fardo_op_lido` (OPs e as peças delas);
  - **peças**: o LÍQUIDO — o que foi lançado menos o que foi tirado depois (lixeira do volume,
    OP desfeita). Conferido em produção: bipado − removido = `qtd_separada` do documento. Sem
    isso, quem lança errado e refaz apareceria com mais peças;
  - **leituras recusadas**: o que foi lido e NÃO foi lançado — `leitura_recusada` (produto de
    outro documento, item completo, excesso, OP já lida / não encontrada), `bip_codigo_divergente`
    e `fardo_op_divergente`. Produto que não é do documento costuma ser erro de quem SEPAROU,
    pego pelo conferente: a tela não chama isso de erro do conferente;
  - **intervalo**: tempo entre uma ação do conferente e a seguinte, no mesmo dia. No mesmo
    documento, até `PAUSA_S` é trabalho (entra no **tempo de bipagem**) e acima disso é
    **parada**; trocando de documento é o tempo **entre documentos**;
  - **tempo para bipar barra / OP**: o intervalo de trabalho que termina num bip de barra / numa
    leitura de OP — é o ritmo da pessoa, não o tempo de resposta do servidor (esse está em
    Admin → Desempenho);
  - **tempo da conferência**: do primeiro registro (o Iniciar) até o conferente concluir — do
    início ao fim, com tudo no meio — e o tempo de bipagem dentro dela (sem as paradas);
  - **esperas por pendência**: atribuído → iniciou; não conforme → retomada; barra divergente →
    liberação do supervisor; sobra → fechamento pelo Pátio.

Custo: uma leitura do log do período (71 mil linhas e 1,3 s para 31 dias em produção, 12/2026),
calculada em Python — por isso o período tem teto (`PERIODO_MAX_DIAS`).
"""
import datetime as dt
from collections import Counter, defaultdict
from statistics import median

from django.db.models import Count, IntegerField, Sum
from django.db.models.fields.json import KT
from django.db.models.functions import Cast
from django.utils import timezone

from .historico import MOTIVOS_RECUSA
from .models import Pedido, PedidoItem, PedidoLog, Volume

PAUSA_S = 300               # intervalo maior que isto dentro de um documento = parada
PERIODO_MAX_DIAS = 62
LIMITE_CONFERENCIAS = 500   # conferências listadas uma a uma no detalhe de um conferente

BIP, OP = 'item_bipado', 'fardo_op_lido'
REMOVIDO, OP_DESFEITA = 'volume_item_removido', 'fardo_op_desfeito'
# ação → motivo (None = o motivo está no payload)
RECUSAS = {'leitura_recusada': None, 'bip_codigo_divergente': 'codigo_divergente', 'fardo_op_divergente': 'op_divergente'}
# quando o conferente termina a parte dele: Conferido direto, ou sobra à espera do Pátio
FECHOS = ('conferencia_concluida', 'conferencia_aguardando_fechamento')
# o que o conferente faz dentro de um documento (marca o ritmo e as paradas)
ACOES_TRABALHO = (
    'conferencia_iniciada', 'volume_criado', BIP, OP, *RECUSAS,
    REMOVIDO, 'volume_removido', OP_DESFEITA, 'volumes_reorganizados',
    *FECHOS, 'pedido_nao_conforme',
)
# pendência → (ação que abre a espera, ação de quem resolve)
ESPERAS = {
    'nao_conforme': ('pedido_nao_conforme', 'nao_conforme_retomado'),
    'divergencia': ('bip_codigo_divergente', 'divergencia_liberada'),
    'sobra': ('conferencia_aguardando_fechamento', 'sobra_fechada'),
}
_SOMAVEIS = ('bips', 'unidades', 'ops', 'pecas_op', 'recusas', 'iniciadas', 'concluidas', 'com_sobra', 'nao_conformes',
             'volumes_abertos', 'itens_removidos', 'unidades_removidas', 'volumes_removidos', 'ops_desfeitas',
             'pecas_op_desfeitas', 'ativo_s')
_LISTAS = ('gaps_bip', 'gaps_op', 'paradas', 'entre_documentos', 'conferencias')


class PeriodoInvalido(Exception):
    pass


def _resumo(valores: list) -> dict:
    """{n, media_s, mediana_s, max_s, total_s} de uma lista de segundos."""
    if not valores:
        return {'n': 0, 'media_s': None, 'mediana_s': None, 'max_s': None, 'total_s': 0}
    return {'n': len(valores), 'media_s': round(sum(valores) / len(valores), 1),
            'mediana_s': round(median(valores), 1), 'max_s': round(max(valores)), 'total_s': round(sum(valores))}


def _novo() -> dict:
    return {
        **{k: 0 for k in _SOMAVEIS}, **{k: [] for k in _LISTAS},
        'recusas_por_motivo': defaultdict(int),
        'documentos': set(), 'dias': set(), 'primeiro': None, 'ultimo': None,
        'por_dia': defaultdict(lambda: {'bips': 0, 'unidades': 0, 'ops': 0, 'pecas_op': 0, 'desfeitas': 0, 'recusas': 0,
                                        'finalizadas': 0, 'ativo_s': 0.0}),
        'esperas': {'inicio': [], **{k: [] for k in ESPERAS}},
    }


def _contar(d: dict, dia: dt.date, acao: str, qtd: int, motivo, pecas_op: int) -> None:
    hoje = d['por_dia'][dia]
    if acao == BIP:
        d['bips'] += 1
        d['unidades'] += qtd
        hoje['bips'] += 1
        hoje['unidades'] += qtd
    elif acao == OP:
        d['ops'] += 1
        d['pecas_op'] += pecas_op
        hoje['ops'] += 1
        hoje['pecas_op'] += pecas_op
    elif acao in RECUSAS:
        d['recusas'] += 1
        d['recusas_por_motivo'][RECUSAS[acao] or motivo or 'outro'] += 1
        hoje['recusas'] += 1
    elif acao == 'conferencia_iniciada':
        d['iniciadas'] += 1
    elif acao == 'conferencia_concluida':
        d['concluidas'] += 1
        hoje['finalizadas'] += 1
    elif acao == 'conferencia_aguardando_fechamento':
        d['com_sobra'] += 1
        hoje['finalizadas'] += 1
    elif acao == 'pedido_nao_conforme':
        d['nao_conformes'] += 1
    elif acao == 'volume_criado':
        d['volumes_abertos'] += 1
    elif acao == REMOVIDO:
        d['itens_removidos'] += 1
        d['unidades_removidas'] += qtd
        hoje['desfeitas'] += qtd
    elif acao == 'volume_removido':
        d['volumes_removidos'] += 1
    elif acao == OP_DESFEITA:
        d['ops_desfeitas'] += 1
        d['pecas_op_desfeitas'] += pecas_op
        hoje['desfeitas'] += pecas_op


def _liquido(lancadas: int, desfeitas: int) -> int:
    """Peças que ficaram: o lançado menos o desfeito (nunca negativo — o que foi tirado num dia
    pode ter sido lançado no dia anterior, fora do período)."""
    return max(lancadas - desfeitas, 0)


def _pecas_das_ops(filtro: dict) -> dict:
    """{id do log: peças} das OPs lidas e desfeitas — a quantidade está na lista de itens do payload."""
    return {i: sum(int(x.get('qtd') or 0) for x in (p or {}).get('itens') or [])
            for i, p in PedidoLog.objects.filter(acao__in=(OP, OP_DESFEITA), **filtro).values_list('id', 'payload')}


def _linhas(filtro: dict, *ordem):
    """(id, usuario_id, pedido_id, acao, criado_em, qtd, qtd_removida, motivo) — sem carregar o
    payload inteiro (o do bip é pequeno, mas são dezenas de milhares)."""
    return (PedidoLog.objects.filter(acao__in=ACOES_TRABALHO, usuario__isnull=False, **filtro)
            .annotate(qtd=Cast(KT('payload__qtd'), IntegerField()),
                      qtd_removida=Cast(KT('payload__qtd_removida'), IntegerField()),
                      motivo=KT('payload__motivo'))
            .order_by(*ordem, 'criado_em', 'id')
            .values_list('id', 'usuario_id', 'pedido_id', 'acao', 'criado_em', 'qtd', 'qtd_removida', 'motivo'))


def _conferencias(inicio, fim, tz, por_usuario: dict, escopo: dict | None = None) -> None:
    """Uma linha por conferência FINALIZADA no período: do início ao fim e o tempo de bipagem
    dentro dela. Lê o log inteiro desses documentos (o início pode ser de antes do período).
    Vai para a conta de quem mais bipou nela. Documento conferido duas vezes (devolvido para
    Vendas) vira duas conferências; o Concluir do Pátio depois de fechar a sobra não é outra."""
    ids = set(PedidoLog.objects.filter(acao__in=FECHOS, criado_em__gte=inicio, criado_em__lt=fim, **(escopo or {}))
              .values_list('pedido_id', flat=True))
    if not ids:
        return
    filtro = {'pedido_id__in': ids}
    pecas_op = _pecas_das_ops(filtro)
    eventos = defaultdict(list)
    for i, u, p, acao, quando, qtd, removida, _motivo in _linhas(filtro, 'pedido_id'):
        eventos[p].append((quando, u, acao, (removida if acao == REMOVIDO else qtd) or 0, pecas_op.get(i, 0)))
    docs = {p['id']: p for p in Pedido.objects.filter(id__in=ids).values('id', 'tipo', 'numero_externo', 'cliente')}
    itens = {p: (n, q or 0) for p, n, q in PedidoItem.objects.filter(pedido_id__in=ids).values_list('pedido_id')
             .annotate(n=Count('id'), q=Sum('qtd_pedida')).values_list('pedido_id', 'n', 'q')}
    volumes = dict(Volume.objects.filter(pedido_id__in=ids).values_list('pedido_id').annotate(n=Count('id')))

    for pedido_id, lista in eventos.items():
        ciclo = []                      # o que aconteceu desde o fecho anterior do mesmo documento
        for ev in lista:
            ciclo.append(ev)
            quando, _u, acao = ev[0], ev[1], ev[2]
            if acao not in FECHOS:
                continue
            este, ciclo = ciclo, []
            quem = Counter(e[1] for e in este if e[2] in (BIP, OP))
            if not quem or not (inicio <= quando < fim):
                continue
            ativo, paradas = 0.0, []
            for a, b in zip(este, este[1:]):
                gap = (b[0] - a[0]).total_seconds()
                if gap <= PAUSA_S:
                    ativo += gap
                else:
                    paradas.append(gap)
            comeco = este[0][0]
            doc = docs.get(pedido_id, {})
            n_itens, pedidas = itens.get(pedido_id, (0, 0))
            por_usuario[quem.most_common(1)[0][0]]['conferencias'].append({
                'pedido_id': pedido_id, 'tipo': doc.get('tipo'), 'numero_externo': doc.get('numero_externo'),
                'cliente': doc.get('cliente'), 'inicio': comeco, 'fim': quando,
                'com_sobra': acao == 'conferencia_aguardando_fechamento',
                'virou_dia': timezone.localtime(comeco, tz).date() != timezone.localtime(quando, tz).date(),
                'total_s': round((quando - comeco).total_seconds()), 'ativo_s': round(ativo),
                'paradas': len(paradas), 'parado_s': round(sum(paradas)),
                'itens': n_itens, 'pecas_pedidas': pedidas, 'volumes': volumes.get(pedido_id, 0),
                'bips': sum(1 for e in este if e[2] == BIP), 'ops': sum(1 for e in este if e[2] == OP),
                'pecas': _liquido(sum(e[3] if e[2] == BIP else e[4] if e[2] == OP else 0 for e in este),
                                  sum(e[3] if e[2] == REMOVIDO else e[4] if e[2] == OP_DESFEITA else 0 for e in este)),
                'recusas': sum(1 for e in este if e[2] in RECUSAS),
                'conferentes': len(quem),
            })


def _esperas(inicio, fim, por_usuario: dict, escopo: dict | None = None) -> None:
    """Pendências resolvidas no período: quanto tempo o documento esperou, na conta de quem abriu
    a pendência (o conferente que ficou esperando)."""
    for chave, (abre, fecha) in ESPERAS.items():
        resolvidas = list(PedidoLog.objects.filter(acao=fecha, criado_em__gte=inicio, criado_em__lt=fim, **(escopo or {}))
                          .values_list('pedido_id', 'criado_em'))
        if not resolvidas:
            continue
        abertas = defaultdict(list)
        for p, u, quando in (PedidoLog.objects.filter(acao=abre, pedido_id__in={p for p, _ in resolvidas})
                             .order_by('criado_em').values_list('pedido_id', 'usuario_id', 'criado_em')):
            abertas[p].append((quando, u))
        for p, quando in resolvidas:
            antes = [(q, u) for q, u in abertas.get(p, []) if q <= quando]
            if antes and antes[-1][1] is not None:
                por_usuario[antes[-1][1]]['esperas'][chave].append((quando - antes[-1][0]).total_seconds())


def _linha_publica(d: dict) -> dict:
    """Os contadores de um conferente (ou do total) no formato da resposta."""
    pecas = _liquido(d['unidades'] + d['pecas_op'], d['unidades_removidas'] + d['pecas_op_desfeitas'])
    leituras = d['bips'] + d['ops']
    horas = d['ativo_s'] / 3600
    return {
        'bips': d['bips'], 'unidades': d['unidades'], 'ops': d['ops'], 'pecas_op': d['pecas_op'], 'pecas': pecas,
        'leituras': leituras, 'recusas': d['recusas'],
        'recusas_por_motivo': [{'motivo': m, 'rotulo': MOTIVOS_RECUSA.get(m, m), 'n': n}
                               for m, n in sorted(d['recusas_por_motivo'].items(), key=lambda x: -x[1])],
        'recusa_pct': round(100 * d['recusas'] / (leituras + d['recusas']), 1) if leituras + d['recusas'] else None,
        'iniciadas': d['iniciadas'], 'finalizadas': d['concluidas'] + d['com_sobra'], 'com_sobra': d['com_sobra'],
        'nao_conformes': d['nao_conformes'],
        'documentos': len(d['documentos']), 'dias': len(d['dias']),
        'primeiro': d['primeiro'], 'ultimo': d['ultimo'],
        'tempo_bipagem_s': round(d['ativo_s']),
        'pecas_por_hora': round(pecas / horas) if horas >= 0.05 else None,
        'leituras_por_hora': round(leituras / horas) if horas >= 0.05 else None,
        'bip': _resumo(d['gaps_bip']), 'op': _resumo(d['gaps_op']),
        'paradas': _resumo(d['paradas']), 'entre_documentos': _resumo(d['entre_documentos']),
        # `total` = do início ao fim só das que terminaram no mesmo dia em que começaram: uma noite
        # no meio (começou às 19h, acabou às 9h) estragaria a média
        'conferencia': {'n': len(d['conferencias']),
                        'viraram_o_dia': sum(1 for c in d['conferencias'] if c['virou_dia']),
                        'bipagem': _resumo([c['ativo_s'] for c in d['conferencias']]),
                        'total': _resumo([c['total_s'] for c in d['conferencias'] if not c['virou_dia']])},
        'esperas': {k: _resumo(v) for k, v in d['esperas'].items()},
        'retrabalho': {'itens_removidos': d['itens_removidos'], 'unidades_removidas': d['unidades_removidas'],
                       'volumes_removidos': d['volumes_removidos'], 'ops_desfeitas': d['ops_desfeitas'],
                       'pecas_op_desfeitas': d['pecas_op_desfeitas'],
                       'volumes_abertos': d['volumes_abertos']},
    }


def _somar(total: dict, d: dict) -> None:
    for k in _SOMAVEIS:
        total[k] += d[k]
    for k in _LISTAS:
        total[k] += d[k]
    for m, n in d['recusas_por_motivo'].items():
        total['recusas_por_motivo'][m] += n
    total['documentos'] |= d['documentos']
    total['dias'] |= d['dias']
    for k, v in d['esperas'].items():
        total['esperas'][k] += v
    for dia, valores in d['por_dia'].items():
        for k, v in valores.items():
            total['por_dia'][dia][k] += v
    if d['primeiro'] and (total['primeiro'] is None or d['primeiro'] < total['primeiro']):
        total['primeiro'] = d['primeiro']
    if d['ultimo'] and (total['ultimo'] is None or d['ultimo'] > total['ultimo']):
        total['ultimo'] = d['ultimo']


def _por_dia(d: dict) -> list:
    saida = []
    for dia in sorted(d['por_dia']):
        v = d['por_dia'][dia]
        pecas = _liquido(v['unidades'] + v['pecas_op'], v['desfeitas'])
        horas = v['ativo_s'] / 3600
        saida.append({'dia': dia.isoformat(), 'bips': v['bips'], 'ops': v['ops'], 'pecas': pecas, 'recusas': v['recusas'],
                      'finalizadas': v['finalizadas'], 'tempo_bipagem_s': round(v['ativo_s']),
                      'pecas_por_hora': round(pecas / horas) if horas >= 0.05 else None})
    return saida


def relatorio(de: dt.date, ate: dt.date, usuario_id: int | None = None, empresas=None) -> dict:
    """Painel do período `de`..`ate` (dias locais, os dois inclusive). Com `usuario_id`, a resposta
    leva também as conferências finalizadas daquele conferente, uma a uma."""
    from apps.core.models import User

    if ate < de:
        raise PeriodoInvalido('A data final é anterior à inicial.')
    if (ate - de).days + 1 > PERIODO_MAX_DIAS:
        raise PeriodoInvalido(f'Escolha um período de no máximo {PERIODO_MAX_DIAS} dias.')
    tz = timezone.get_current_timezone()
    inicio = timezone.make_aware(dt.datetime.combine(de, dt.time.min), tz)
    fim = timezone.make_aware(dt.datetime.combine(ate + dt.timedelta(days=1), dt.time.min), tz)
    # `empresas` = empresas de quem pede (apps.core.empresas.empresas_de; None = sem filtro):
    # só entra o trabalho feito em documento delas
    escopo = {} if empresas is None else {'pedido__empresa_id__in': list(empresas)}
    periodo = {'criado_em__gte': inicio, 'criado_em__lt': fim, **escopo}

    por_usuario: dict[int, dict] = defaultdict(_novo)
    pecas_op = _pecas_das_ops(periodo)
    anterior = None                                    # (usuario, documento, quando, dia)
    for i, u, p, acao, quando, qtd, qtd_removida, motivo in _linhas(periodo, 'usuario_id'):
        d = por_usuario[u]
        dia = timezone.localtime(quando, tz).date()
        _contar(d, dia, acao, (qtd_removida if acao == REMOVIDO else qtd) or 0, motivo,
                pecas_op.get(i, 0))
        d['documentos'].add(p)
        d['dias'].add(dia)
        d['primeiro'] = d['primeiro'] or quando
        d['ultimo'] = quando
        # intervalos só dentro do mesmo dia: a noite entre dois dias não é parada
        if anterior and anterior[0] == u and anterior[3] == dia:
            gap = (quando - anterior[2]).total_seconds()
            if anterior[1] != p:
                d['entre_documentos'].append(gap)
            elif gap > PAUSA_S:
                d['paradas'].append(gap)
            else:
                d['ativo_s'] += gap
                d['por_dia'][dia]['ativo_s'] += gap
                if acao == BIP:
                    d['gaps_bip'].append(gap)
                elif acao == OP:
                    d['gaps_op'].append(gap)
        anterior = (u, p, quando, dia)

    # espera para começar: do documento atribuído (ou pego bipando) até o Iniciar
    iniciadas = list(PedidoLog.objects.filter(acao='conferencia_iniciada', usuario__isnull=False, **periodo)
                     .values_list('pedido_id', 'usuario_id', 'criado_em'))
    atribuido = dict(Pedido.objects.filter(id__in={p for p, _, _ in iniciadas}).values_list('id', 'atribuido_em'))
    for p, u, quando in iniciadas:
        a = atribuido.get(p)
        if a and a <= quando:
            por_usuario[u]['esperas']['inicio'].append((quando - a).total_seconds())

    _conferencias(inicio, fim, tz, por_usuario, escopo)
    _esperas(inicio, fim, por_usuario, escopo)

    usuarios = {u.id: u for u in User.objects.filter(id__in=list(por_usuario))}
    total = _novo()
    conferentes = []
    for uid, d in por_usuario.items():
        # só quem conferiu de fato; o supervisor que só fechou uma sobra ou mexeu em volumes não
        # é linha do painel
        if not (d['bips'] or d['ops'] or d['iniciadas'] or d['recusas']):
            continue
        _somar(total, d)
        usr = usuarios.get(uid)
        conferentes.append({
            'id': uid, 'username': usr.username if usr else f'#{uid}',
            'nome': (f'{usr.first_name} {usr.last_name}'.strip() if usr else ''),
            'perfil': usr.perfil if usr else '', 'ativo': bool(usr and usr.is_active),
            **_linha_publica(d), 'por_dia': _por_dia(d),
        })
    conferentes.sort(key=lambda c: (-c['pecas'], c['username']))

    resposta = {
        'de': de.isoformat(), 'ate': ate.isoformat(), 'gerado_em': timezone.now(),
        'pausa_s': PAUSA_S, 'periodo_max_dias': PERIODO_MAX_DIAS,
        # as leituras que a TELA recusa só existem a partir do primeiro registro
        'recusas_desde': PedidoLog.objects.filter(acao='leitura_recusada').order_by('criado_em')
                                  .values_list('criado_em', flat=True).first(),
        'total': {**_linha_publica(total), 'conferentes': len(conferentes), 'por_dia': _por_dia(total)},
        'conferentes': conferentes,
    }
    if usuario_id is not None:
        d = por_usuario.get(usuario_id)
        lista = sorted(d['conferencias'], key=lambda c: c['fim'], reverse=True) if d else []
        resposta['conferencias'] = lista[:LIMITE_CONFERENCIAS]
        resposta['conferencias_total'] = len(lista)
    return resposta
