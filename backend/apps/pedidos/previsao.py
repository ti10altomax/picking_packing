"""Previsão de conferência — quanto tempo leva conferir o que está nas sequências do Pátio
(Gestão → Previsão, 2026-12-04, pedido do usuário a partir de uma consulta SQL da chefia).

**Leituras de um documento** (`leituras`), item por item sobre o que falta conferir:

1. **Fardo com tamanhos misturados** (`FardoComposicao`, cadastro no Django Admin): quantos fardos
   inteiros cabem = o MENOR de `falta da derivação ÷ peças dela no fardo` entre as derivações do
   fardo — um fardo de G1+GG1+M1+P1 não serve para uma nota só de G1. Cada fardo = 1 leitura
   (a OP). (A consulta original somava os tamanhos e contava fardo onde ele não existe.)
   **Sobra abaixo de um fardo inteiro** (2026-12-16, aceito pela chefia): quando o que sobra nos
   tamanhos do fardo está na proporção dele (10·30·40·40 para o fardo 50·150·200·200), conta
   **uma leitura por tamanho** — o conferente digita a quantidade de cada tamanho no Qtd. Entra
   em `mult` / `pecas_mult` (leitura de várias peças) e a linha leva `fracao`. Medido em
   produção (30 dias): 943 sobras, todas na proporção do fardo, 762 lançadas com uma leitura só
   e 8 notas bipadas peça a peça — a regra antiga previa 26,2 mil leituras, foram feitas 2,3 mil.
   Fora da proporção vale a regra 3. Dois ramos sem nenhum caso no período (escolha, não
   medição): fora da proporção, e um tamanho só na nota (conta uma leitura).
2. **Caixa fechada da fábrica**: `quant_py` (USU_VAZURE_CADPRO) — ou o `qtdemb` nos produtos
   `007AL…`, onde ele é o tamanho do fardo. `falta ÷ caixa` inteiro = leituras de OP.
3. **O que sobra**: com multiplicador (`qtdemb`), `sobra ÷ mult` leituras ×mult + o resto uma a
   uma. O multiplicador é o próprio `qtdemb` quando ele está no botão Qtd (×2 ×3 ×4 ×6 ×12);
   senão, o maior desses que divide o `qtdemb` (400 → ×4); nenhum → uma a uma. Bip inteiro,
   nunca fração (61 peças ×4 = 15 + 1 = 16 leituras).

Conferido contra as 1.345 conferências de 30 dias em produção (04/12): erro mediano de 1% por
documento e 14% de leituras a mais no total (o conferente às vezes lança a caixa inteira pelo
Qtd em vez de ler a OP) — esse `fator_leituras` (real ÷ previsto) vem da `calibracao()` e a tela
aplica por padrão.

**Tempo** (na tela, `frontend/lib/previsao.ts`): por documento, `OPs × s/OP + leituras × fator ×
s/leitura + s fixos por documento`, dividido pelo **aproveitamento**. Os quatro números vêm do
histórico (`calibracao()`, mesmo cálculo do Gestão → Desempenho):

  - s/leitura e s/OP = intervalo médio de trabalho que termina num bip / numa OP;
  - s fixos por documento = tempo de bipagem que não é bip nem OP (abrir volume, escolher
    embalagem, concluir…) ÷ conferências;
  - aproveitamento = tempo de bipagem ÷ tempo presente, onde presente = soma dos intervalos entre
    ações do mesmo conferente no dia de até `PRESENCA_INTERVALO_MAX_S` (30 min). Intervalo maior
    (almoço, saída) não conta — o intervalo do turno na tela não é descontado duas vezes.
    Troca de documento, paradas curtas e conversa entram aqui (é o único lugar delas).

Desde 2026-12-07 a tela simula **operador por operador** (`_operadores`): de cada conferente
que trabalhou em dia de semana nos últimos `OPERADORES_DIAS` dias fechados vão as horas presentes
por dia (nos dias em que veio) e em quantos dias veio; a simulação pesa pelos dois, então a
equipe inteira marcada reproduz o que foi entregue no período. O aproveitamento continua um
número só (todos os conferentes, mesmo período). Sem trabalho no período valem os números de
todos em 30 dias (`geral`) e a tela volta a "N conferentes iguais". Segundos por leitura / OP /
documento, turno típico e correção das leituras continuam de todos, 30 dias.

Tudo editável na tela. A simulação (conferentes trabalhando em paralelo, documento inteiro com
uma pessoa, na ordem das sequências, só no horário de trabalho) é feita no navegador para os
controles responderem na hora; o servidor manda só números por documento, nunca itens.
"""
import datetime as dt
import logging
from collections import defaultdict
from statistics import median

from django.db import transaction
from django.utils import timezone

from .models import (
    CalibracaoPrevisao, DerivacaoQuantidade, FardoComposicao, Pedido, PedidoItem, PedidoLog,
)

logger = logging.getLogger(__name__)

MULTIPLICADORES = (2, 3, 4, 6, 12)          # os do botão Qtd (web e coletor)
PREFIXOS_FARDO_QTDEMB = ('007AL',)          # qtdemb é o tamanho do fardo nesses produtos
# Versão da regra das leituras: a calibração guardada com outra versão (ou sem) é refeita na hora,
# porque o `fator` do backtest (real ÷ previsto) só vale para a regra que o calculou.
# 2 = sobra de fardo misturado como uma leitura por tamanho (2026-12-16).
REGRA_LEITURAS = 2
CALIBRACAO_DIAS = 30
CALIBRACAO_VALIDADE_H = 6          # mais velha que isso (beat parado) → recalcula na hora
CALIBRACAO_GUARDADAS = 48
PRESENCA_INTERVALO_MAX_S = 1800
DIA_MINIMO_S = 3600                         # primeira → última ação do conferente no dia
# Por operador (2026-12-07, sugestão que o usuário trouxe): as horas por dia, o aproveitamento e
# quem confere saem dos últimos `OPERADORES_DIAS` dias FECHADOS (hoje fica fora: o dia pela metade
# puxaria a média para baixo), pessoa por pessoa, só dias de semana — a média de 30 dias de todos
# misturava quem confere de vez em quando com quem fica o dia todo, e o começo do uso do Separa.
OPERADORES_DIAS = 7
STATUS_NA_FILA = (Pedido.Status.CONFERINDO, Pedido.Status.ATRIBUIDO, Pedido.Status.SELECIONADO)
LIMITE_PONTOS_BACKTEST = 2000


# ---------------------------------------------------------------------------
# Espelho do Senior
# ---------------------------------------------------------------------------

def _inteiro(v) -> int:
    try:
        return max(int(v or 0), 0)
    except (TypeError, ValueError):
        return 0


def sincronizar() -> dict:
    """Beat `sincronizar_quantidades_derivacao`: refaz `DerivacaoQuantidade` (E075DER.QTDEMB +
    USU_VAZURE_CADPRO.QUANT_PY). Leitura vazia = falha (não apaga o espelho)."""
    from apps.senior.oracle import CODEMP_CADASTRO, QUERY_DERIVACAO_CAIXA, QUERY_DERIVACAO_QTDEMB, sql
    from apps.senior.tasks import _oracle_fetch_safe

    # a cópia não tem empresa na chave: lê o cadastro de referência (2026-12-18)
    qtdemb = _oracle_fetch_safe(sql(QUERY_DERIVACAO_QTDEMB, CODEMP_CADASTRO))
    caixa = _oracle_fetch_safe(sql(QUERY_DERIVACAO_CAIXA, CODEMP_CADASTRO))
    if not qtdemb or not caixa:
        logger.warning('sincronizar_quantidades_derivacao: leitura vazia ou Oracle fora — nada alterado')
        return {'falha_oracle': True}

    dados: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for r in qtdemb:
        chave = (str(r.get('codpro') or '').strip(), str(r.get('codder') or '').strip())
        if chave[0]:
            dados[chave][0] = max(dados[chave][0], _inteiro(r.get('qtdemb')))
    for r in caixa:
        chave = (str(r.get('codpro') or '').strip(), str(r.get('codder') or '').strip())
        if chave[0]:
            dados[chave][1] = max(dados[chave][1], _inteiro(r.get('quant_py')))

    with transaction.atomic():
        DerivacaoQuantidade.objects.all().delete()
        DerivacaoQuantidade.objects.bulk_create(
            DerivacaoQuantidade(codpro=p[:20], codder=d[:20], qtdemb=q, quant_py=c)
            for (p, d), (q, c) in dados.items() if q or c
        )
    return {'derivacoes': len(dados)}


# ---------------------------------------------------------------------------
# Leituras de um documento
# ---------------------------------------------------------------------------

def espelho_vazio() -> bool:
    return not DerivacaoQuantidade.objects.exists()


def multiplicador(qtdemb: int) -> int:
    if qtdemb in MULTIPLICADORES:
        return qtdemb
    if qtdemb > 1:
        for m in sorted(MULTIPLICADORES, reverse=True):
            if qtdemb % m == 0:
                return m
    return 1


class Contexto:
    """Cadastros que a regra usa, carregados uma vez para um lote de produtos."""

    def __init__(self, codpros):
        codpros = set(codpros)
        self.quantidades = {
            (p, d): (q, c) for p, d, q, c in
            DerivacaoQuantidade.objects.filter(codpro__in=codpros)
            .values_list('codpro', 'codder', 'qtdemb', 'quant_py')
        }
        self.fardos: dict[str, list[dict[str, int]]] = defaultdict(list)
        for comp in (FardoComposicao.objects.filter(ativo=True, codpro__in=codpros)
                     .prefetch_related('itens').order_by('codpro', 'grupo')):
            itens = {i.codder: i.quantidade for i in comp.itens.all() if i.quantidade > 0}
            if itens:
                self.fardos[comp.codpro].append(itens)
        self.em_fardo = {(p, d) for p, lista in self.fardos.items() for f in lista for d in f}

    def qtdemb(self, codpro, codder) -> int:
        return self.quantidades.get((codpro, codder), (0, 0))[0]

    def caixa(self, codpro, codder) -> int:
        q, c = self.quantidades.get((codpro, codder), (0, 0))
        if codpro.startswith(PREFIXOS_FARDO_QTDEMB) and q > 0:
            return q
        return c


_CHAVES_LEITURA = ('ops', 'mult', 'unit', 'pecas_op', 'pecas_mult', 'pecas_unit')


def _na_proporcao(sobra: dict[str, int], fardo: dict[str, int]) -> bool:
    """As quantidades que sobraram guardam a proporção do fardo entre os tamanhos presentes
    (10·30·40·40 no fardo 50·150·200·200; um tamanho pode faltar na nota)."""
    (d0, q0), *resto = sobra.items()
    return all(q * fardo[d0] == q0 * fardo[d] for d, q in resto)


def leituras_detalhe(faltas: dict[tuple[str, str], int], ctx: Contexto) -> dict[tuple[str, str], dict]:
    """A regra das leituras, derivação por derivação: {(codpro, codder): {ops, mult, unit, pecas_op,
    pecas_mult, pecas_unit, fardos, fracao}}. A leitura de um fardo com tamanhos misturados vale
    para o fardo inteiro: entra em `ops` da primeira derivação dele, e todas as derivações do
    fardo levam `fardos` (quantos fardos inteiros) e as suas peças em `pecas_op`. A sobra abaixo
    de um fardo inteiro, na proporção dele, é uma leitura por tamanho (`fracao` = 1, contada em
    `mult` com as peças em `pecas_mult`). É a única implementação da regra — `leituras` soma
    estas linhas."""
    falta = {k: v for k, v in faltas.items() if v > 0}
    det = {k: {'ops': 0, 'mult': 0, 'unit': 0, 'pecas_op': 0, 'pecas_mult': 0, 'pecas_unit': 0,
               'fardos': 0, 'fracao': 0}
           for k in falta}

    for codpro in {p for p, _ in falta}:
        for fardo in ctx.fardos.get(codpro, ()):
            n = min(falta.get((codpro, d), 0) // q for d, q in fardo.items())
            if n:
                primeira = True
                for d, q in fardo.items():
                    falta[(codpro, d)] -= n * q
                    linha = det[(codpro, d)]
                    linha['pecas_op'] += n * q
                    linha['fardos'] += n
                    if primeira:
                        linha['ops'] += n
                        primeira = False
            # o que sobra abaixo de um fardo inteiro: o conferente digita a quantidade de cada tamanho
            sobra = {d: falta[(codpro, d)] for d in fardo if falta.get((codpro, d), 0) > 0}
            if len(fardo) > 1 and sobra and _na_proporcao(sobra, fardo):
                for d, q in sobra.items():
                    linha = det[(codpro, d)]
                    linha['mult'] += 1
                    linha['pecas_mult'] += q
                    linha['fracao'] += 1
                    falta[(codpro, d)] = 0

    for (codpro, codder), qtd in falta.items():
        if qtd <= 0:
            continue
        linha = det[(codpro, codder)]
        if (codpro, codder) not in ctx.em_fardo:
            cx = ctx.caixa(codpro, codder)
            if cx > 0 and qtd >= cx:
                n = qtd // cx
                linha['ops'] += n
                linha['pecas_op'] += n * cx
                qtd -= n * cx
        m = multiplicador(ctx.qtdemb(codpro, codder))
        if m > 1:
            linha['mult'] += qtd // m
            linha['pecas_mult'] += (qtd // m) * m
            qtd %= m
        linha['unit'] += qtd
        linha['pecas_unit'] += qtd
    return det


def leituras(faltas: dict[tuple[str, str], int], ctx: Contexto) -> dict:
    """`faltas` = {(codpro, codder): peças que faltam conferir}. Devolve as leituras previstas:
    `ops` (fardo/caixa fechada), `mult` (×N) e `unit` (uma a uma) e as peças de cada jeito."""
    r = dict.fromkeys(_CHAVES_LEITURA, 0)
    for linha in leituras_detalhe(faltas, ctx).values():
        for k in _CHAVES_LEITURA:
            r[k] += linha[k]
    return r


def _faltas_por_documento(pedido_ids, campo='restante') -> dict[int, dict]:
    """{pedido_id: {(codpro, codder): qtd}}. `restante` = pedida − separada (o que falta);
    `separada` = o que foi conferido (backtest)."""
    por = defaultdict(lambda: defaultdict(int))
    for pid, codpro, codder, pedida, separada in (
            PedidoItem.objects.filter(pedido_id__in=pedido_ids)
            .values_list('pedido_id', 'codpro', 'codder', 'qtd_pedida', 'qtd_separada').iterator()):
        qtd = (pedida - separada) if campo == 'restante' else separada
        if qtd > 0:
            por[pid][((codpro or '').strip(), (codder or '').strip())] += qtd
    return por


# ---------------------------------------------------------------------------
# Calibração pelo histórico
# ---------------------------------------------------------------------------

def _dias_presentes(inicio, fim, tz) -> dict:
    """(usuario, dia local) → (segundos presentes, primeira ação, última ação). Presente = soma
    dos intervalos de até 30 min entre ações do mesmo dia. Só perfil conferente (supervisor que
    move itens ou fecha sobra não é equipe de conferência) e só dias de verdade — primeira à
    última ação com pelo menos `DIA_MINIMO_S` (um toque solto derrubaria a média de horas)."""
    from .desempenho_conferentes import ACOES_TRABALHO

    presenca = defaultdict(float)
    ultimo = {}
    primeiro = {}
    for uid, quando in (PedidoLog.objects
                        .filter(acao__in=ACOES_TRABALHO, criado_em__gte=inicio, criado_em__lt=fim,
                                usuario__perfil='conferente')
                        .order_by('usuario_id', 'criado_em')
                        .values_list('usuario_id', 'criado_em').iterator()):
        local = quando.astimezone(tz)
        chave = (uid, local.date())
        if chave in ultimo:
            gap = (quando - ultimo[chave]).total_seconds()
            if gap <= PRESENCA_INTERVALO_MAX_S:
                presenca[chave] += gap
        else:
            primeiro[chave] = local
        ultimo[chave] = quando
    dias = {}
    for chave, local in primeiro.items():
        fim_local = ultimo[chave].astimezone(tz)
        if (fim_local - local).total_seconds() < DIA_MINIMO_S:   # um toque solto, não um dia
            continue
        dias[chave] = (presenca[chave], local, fim_local)
    return dias


def _presenca(inicio, fim, tz) -> dict:
    """Resumo dos dias presentes: tempo total, conferentes por dia útil, horas por pessoa por dia
    e horário típico de começo e fim."""
    dias = _dias_presentes(inicio, fim, tz)
    total = sum(v[0] for v in dias.values())
    por_dia_usuarios = defaultdict(set)
    for (uid, dia) in dias:
        por_dia_usuarios[dia].add(uid)
    inicios = [v[1].hour * 60 + v[1].minute for v in dias.values()]
    fins = [v[2].hour * 60 + v[2].minute for v in dias.values()]

    def _hhmm(minutos):
        if not minutos:
            return None
        m = int(round(median(minutos) / 15.0) * 15)          # arredonda em 15 min
        return f'{m // 60:02d}:{m % 60:02d}'

    dias_uteis = [len(u) for d, u in por_dia_usuarios.items() if d.weekday() < 5]
    return {
        'presente_s': total,
        'conferentes_por_dia': round(sum(dias_uteis) / len(dias_uteis), 1) if dias_uteis else None,
        # quanto cada conferente ficou conferindo no Separa num dia (média dos dias com atividade)
        'horas_presentes_por_dia': round(total / 3600 / len(dias), 1) if dias else None,
        'inicio_tipico': _hhmm(inicios),
        'fim_tipico': _hhmm(fins),
    }


def _operadores(hoje, tz) -> dict:
    """Cada conferente nos últimos `OPERADORES_DIAS` dias fechados, só dias de semana: `horas` =
    horas presentes por dia nos dias em que veio; `dias` = em quantos dias veio. `dias_uteis` =
    dias de semana do período em que alguém conferiu (feriado não dilui ninguém). A tela pesa
    cada pessoa por horas × dias ÷ dias_uteis — a soma de todos é o que a equipe entregou por dia.
    `usada` False (ninguém conferiu em dia de semana no período) → valem os números de todos em
    30 dias e a tela simula conferentes iguais."""
    from django.contrib.auth import get_user_model

    from .desempenho_conferentes import relatorio

    de, ate = hoje - dt.timedelta(days=OPERADORES_DIAS), hoje - dt.timedelta(days=1)
    info = {'dias': OPERADORES_DIAS, 'de': de.isoformat(), 'ate': ate.isoformat(),
            'dias_uteis': 0, 'usada': False, 'pessoas': []}
    inicio = timezone.make_aware(dt.datetime.combine(de, dt.time.min), tz)
    fim = timezone.make_aware(dt.datetime.combine(hoje, dt.time.min), tz)
    dias = _dias_presentes(inicio, fim, tz)
    uteis = {dia for (_, dia) in dias if dia.weekday() < 5}
    if not uteis:
        return info
    por = defaultdict(lambda: [0, 0.0])            # usuario → [dias de semana, segundos]
    for (uid, dia), (seg, _, _) in dias.items():
        if dia.weekday() < 5:
            por[uid][0] += 1
            por[uid][1] += seg
    presente_uteis = sum(v[1] for v in por.values())
    presente_total = sum(v[0] for v in dias.values())
    # aproveitamento: mesmo grupo (perfil conferente) e mesmo período dos dois lados
    bipagem = sum(c.get('tempo_bipagem_s') or 0
                  for c in relatorio(de, ate)['conferentes'] if c.get('perfil') == 'conferente')
    if not presente_uteis or not presente_total or not bipagem:
        return info
    usuarios = {u.id: u for u in get_user_model().objects.filter(id__in=list(por))}
    pessoas = []
    for uid, (n, seg) in por.items():
        u = usuarios.get(uid)
        nome = (f'{u.first_name} {u.last_name}'.strip() or u.username) if u else f'#{uid}'
        pessoas.append({'id': uid, 'nome': nome, 'dias': n, 'horas': round(seg / 3600 / n, 2)})
    pessoas.sort(key=lambda x: (-x['horas'] * x['dias'], x['nome']))
    dias_pessoa = sum(v[0] for v in por.values())
    info.update({
        'usada': True,
        'dias_uteis': len(uteis),
        'pessoas': pessoas,
        'aproveitamento': round(min(max(bipagem / presente_total, 0.2), 1.0), 3),
        'horas_presentes_por_dia': round(presente_uteis / 3600 / dias_pessoa, 1),
        'conferentes_por_dia': round(dias_pessoa / len(uteis), 1),
        'horas_equipe_por_dia': round(presente_uteis / 3600 / len(uteis), 1),
    })
    return info


def _backtest(inicio, fim) -> dict:
    """Leituras previstas × reais nas conferências concluídas no período."""
    ids = set(PedidoLog.objects.filter(acao='conferencia_concluida', criado_em__gte=inicio, criado_em__lt=fim)
              .values_list('pedido_id', flat=True))
    if not ids:
        return {'documentos': 0, 'previsto': 0, 'real': 0, 'fator': None, 'erro_mediano_pct': None, 'pontos': []}
    reais = defaultdict(int)
    from django.db.models import Count
    for pid, n in (PedidoLog.objects.filter(pedido_id__in=ids, acao__in=('item_bipado', 'fardo_op_lido'))
                   .values_list('pedido_id').annotate(n=Count('id'))):
        reais[pid] = n
    conferidas = _faltas_por_documento(ids, campo='separada')
    ctx = Contexto({p for f in conferidas.values() for p, _ in f})
    prev_total = real_total = 0
    erros, pontos = [], []
    for pid, faltas in conferidas.items():
        lt = leituras(faltas, ctx)
        prev = lt['ops'] + lt['mult'] + lt['unit']
        real = reais.get(pid, 0)
        if not real or not prev:
            continue
        prev_total += prev
        real_total += real
        erros.append(abs(prev - real) / real)
        pontos.append([prev, real])
    pontos.sort()
    if len(pontos) > LIMITE_PONTOS_BACKTEST:
        passo = len(pontos) / LIMITE_PONTOS_BACKTEST
        pontos = [pontos[int(i * passo)] for i in range(LIMITE_PONTOS_BACKTEST)]
    return {
        'documentos': len(erros),
        'previsto': prev_total,
        'real': real_total,
        'fator': round(real_total / prev_total, 3) if prev_total else None,
        'erro_mediano_pct': round(median(erros) * 100, 1) if erros else None,
        'pontos': pontos,
    }


def calibracao(forcar: bool = False) -> dict:
    """A calibração guardada mais recente (beat de 1 h); sem nenhuma, velha demais ou `forcar`
    → calcula agora (~10 s em produção) e guarda."""
    if not forcar:
        guardada = CalibracaoPrevisao.objects.first()
        # guardada por outra versão da regra das leituras (ou de antes de `operadores`): refaz
        if (guardada and 'operadores' in guardada.dados and guardada.dados.get('regra') == REGRA_LEITURAS
                and guardada.calculado_em >= timezone.now() - dt.timedelta(hours=CALIBRACAO_VALIDADE_H)):
            return guardada.dados
    dados = calcular_calibracao()
    CalibracaoPrevisao.objects.create(dados=dados)
    velhas = CalibracaoPrevisao.objects.values_list('id', flat=True)[CALIBRACAO_GUARDADAS:]
    CalibracaoPrevisao.objects.filter(id__in=list(velhas)).delete()
    return dados


SEQUENCIAS_DIAS = 7       # média recente: o jeito de trabalhar do Pátio muda (de 1–3 para ~10 em 30/11)


def _sequencias_por_dia(hoje, tz) -> float | None:
    """Quantas sequências tiveram leitura por dia, em média, nos últimos `SEQUENCIAS_DIAS` dias com
    trabalho — o Pátio confere várias sequências ao mesmo tempo, cada uma com um grupo."""
    de = hoje - dt.timedelta(days=SEQUENCIAS_DIAS)
    inicio = timezone.make_aware(dt.datetime.combine(de, dt.time.min), tz)
    por_dia = defaultdict(set)
    for quando, seq in (PedidoLog.objects
                        .filter(acao__in=('item_bipado', 'fardo_op_lido'), criado_em__gte=inicio,
                                pedido__sequencia__isnull=False)
                        .values_list('criado_em', 'pedido__sequencia_id').iterator()):
        por_dia[quando.astimezone(tz).date()].add(seq)
    if not por_dia:
        return None
    return round(sum(len(v) for v in por_dia.values()) / len(por_dia), 1)


def calcular_calibracao() -> dict:
    from .desempenho_conferentes import relatorio

    tz = timezone.get_current_timezone()
    hoje = timezone.localdate()
    de = hoje - dt.timedelta(days=CALIBRACAO_DIAS)
    inicio = timezone.make_aware(dt.datetime.combine(de, dt.time.min), tz)
    fim = timezone.make_aware(dt.datetime.combine(hoje + dt.timedelta(days=1), dt.time.min), tz)

    t = relatorio(de, hoje)['total']
    n_conf = (t.get('conferencia') or {}).get('bipagem', {}).get('n') or 0
    bip, op = t.get('bip') or {}, t.get('op') or {}
    bipagem = t.get('tempo_bipagem_s') or 0
    fixo = (bipagem - (bip.get('total_s') or 0) - (op.get('total_s') or 0)) / n_conf if n_conf else None
    pres = _presenca(inicio, fim, tz)
    aproveitamento = (bipagem / pres['presente_s']) if pres['presente_s'] else None
    aproveitamento = round(min(max(aproveitamento, 0.2), 1.0), 3) if aproveitamento else None
    # o que todos fizeram em 30 dias: fica para comparar na tela e vale quando não há equipe
    geral = {'aproveitamento': aproveitamento, 'conferentes_por_dia': pres['conferentes_por_dia'],
             'horas_presentes_por_dia': pres['horas_presentes_por_dia']}
    operadores = _operadores(hoje, tz)
    base = operadores if operadores['usada'] else geral
    bt = _backtest(inicio, fim)

    dados = {
        'de': de.isoformat(), 'ate': hoje.isoformat(), 'dias': CALIBRACAO_DIAS,
        'calculado_em': timezone.now().isoformat(),
        'regra': REGRA_LEITURAS,
        'conferencias': n_conf,
        's_leitura': bip.get('media_s'),
        's_op': op.get('media_s'),
        's_documento': round(max(fixo, 0)) if fixo is not None else None,
        # os três vêm dos últimos 7 dias fechados (dias de semana) quando houve trabalho; senão, de
        # todos em 30 dias
        'aproveitamento': base['aproveitamento'],
        'conferentes_por_dia': base['conferentes_por_dia'],
        'horas_presentes_por_dia': base['horas_presentes_por_dia'],
        'operadores': operadores,
        'geral': geral,
        'tempo_bipagem_s': bipagem,
        'presente_s': round(pres['presente_s']),
        'inicio_tipico': pres['inicio_tipico'],
        'fim_tipico': pres['fim_tipico'],
        'sequencias_por_dia': _sequencias_por_dia(hoje, tz),
        'backtest': bt,
    }
    return dados


# ---------------------------------------------------------------------------
# O que está no Pátio
# ---------------------------------------------------------------------------

_ORDEM_STATUS = {Pedido.Status.CONFERINDO: 0, Pedido.Status.ATRIBUIDO: 1, Pedido.Status.SELECIONADO: 2}


def _calibracao_para(empresas, forcar: bool) -> dict:
    """A calibração é uma só para todas as empresas (por enquanto); para quem não enxerga todas,
    a lista de operadores só leva os conferentes das empresas dele (2026-12-17)."""
    dados = calibracao(forcar=forcar)
    if empresas is None:
        return dados
    from django.contrib.auth import get_user_model
    operadores = dados.get('operadores')
    if not operadores or not operadores.get('pessoas'):
        return dados
    visiveis = set(get_user_model().objects.filter(empresas__in=empresas).values_list('id', flat=True))
    return {**dados, 'operadores': {**operadores,
                                    'pessoas': [x for x in operadores['pessoas'] if x.get('id') in visiveis]}}


def painel(recalibrar: bool = False, empresas=None) -> dict:
    """`empresas` = empresas de quem pede (apps.core.empresas.empresas_de; None = sem filtro)."""
    from apps.core.empresas import restringir_ids
    Ped = restringir_ids(Pedido.objects.all(), empresas)
    docs = list(
        Ped.filter(sequencia__isnull=False, status__in=STATUS_NA_FILA)
        .select_related('sequencia', 'conferente')
        .only('id', 'tipo', 'numero_externo', 'cliente', 'status', 'atribuido_em', 'criado_em',
              'sequencia__id', 'sequencia__numero', 'sequencia__descricao', 'sequencia__status',
              'conferente__username')
    )
    faltas = _faltas_por_documento([d.id for d in docs])
    ctx = Contexto({p for f in faltas.values() for p, _ in f})

    docs.sort(key=lambda d: (d.sequencia.numero, _ORDEM_STATUS.get(d.status, 9),
                             d.atribuido_em or d.criado_em, d.id))
    sequencias: dict[int, dict] = {}
    documentos = []
    for d in docs:
        lt = leituras(faltas.get(d.id, {}), ctx)
        pecas = lt['pecas_op'] + lt['pecas_mult'] + lt['pecas_unit']
        s = sequencias.setdefault(d.sequencia_id, {
            'id': d.sequencia_id, 'numero': d.sequencia.numero, 'descricao': d.sequencia.descricao,
            'documentos': 0, 'em_conferencia': 0, 'pecas': 0,
            'ops': 0, 'mult': 0, 'unit': 0, 'pecas_op': 0, 'pecas_mult': 0, 'pecas_unit': 0,
            'conferentes': set(),
        })
        s['documentos'] += 1
        s['em_conferencia'] += d.status == Pedido.Status.CONFERINDO
        s['pecas'] += pecas
        for k in ('ops', 'mult', 'unit', 'pecas_op', 'pecas_mult', 'pecas_unit'):
            s[k] += lt[k]
        if d.conferente_id:
            s['conferentes'].add(d.conferente.username)
        documentos.append({
            'id': d.id, 's': d.sequencia_id,
            'n': d.numero_externo, 'nf': d.tipo == Pedido.Tipo.NOTA_FISCAL,
            'c': (d.cliente or '')[:40], 'st': d.status,
            'cf': d.conferente.username if d.conferente_id else None,
            'p': pecas, 'o': lt['ops'], 'm': lt['mult'], 'u': lt['unit'],
        })
    for s in sequencias.values():
        s['conferentes'] = sorted(s['conferentes'])

    sem_seq = Ped.filter(sequencia__isnull=True, status=Pedido.Status.SELECIONADO)
    sem_seq_ids = list(sem_seq.values_list('id', flat=True))
    pecas_sem_seq = sum(sum(f.values()) for f in _faltas_por_documento(sem_seq_ids).values())
    sem_cadastro = sum(
        1 for f in faltas.values() for (p, d) in f
        if (p, d) not in ctx.quantidades and (p, d) not in ctx.em_fardo
    )

    return {
        'gerado_em': timezone.now().isoformat(),
        'calibracao': _calibracao_para(empresas, recalibrar),
        'sequencias': sorted(sequencias.values(), key=lambda s: s['numero']),
        'documentos': documentos,
        'a_sequenciar': {'documentos': len(sem_seq_ids), 'pecas': pecas_sem_seq},
        'nao_conformes_em_sequencia': Ped.filter(
            sequencia__isnull=False, status=Pedido.Status.NAO_CONFORME).count(),
        'itens_sem_cadastro': sem_cadastro,
        'espelho_vazio': espelho_vazio(),
        'fardos_cadastrados': FardoComposicao.objects.filter(ativo=True).count(),
        'multiplicadores': list(MULTIPLICADORES),
    }
