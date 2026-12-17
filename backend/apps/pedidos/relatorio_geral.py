"""Gestão → Relatório geral (2026-12-11, pedido do usuário).

A lista de todos os documentos (pedidos e notas) com a situação de cada um, filtrável pela
situação. Colunas pedidas: sequência, documento, pedido, cliente, conferido em, conferente,
separador, volumes, tipos e quantidades de volumes, embarcado em, situação e tempo de conferência.

- **Documento** = a nota (NF documento: o próprio número; pedido faturado: `nf_numero`).
  **Pedido** = o pedido (tipo pedido: o próprio número; NF: os `pedidos_origem`).
- **Volumes** = só os volumes com itens (os mesmos que a etiqueta conta).
- **Tipos** = embalagem do Senior quando o volume tem uma ("CX3"); senão caixa / fardo / outro.
- **Tempo de conferência** = do início (`conferencia_iniciada_em`) até `conferido_em`, relógio
  corrido (inclui pausas e almoço; o tempo só bipando está em Gestão → Desempenho).

Paginado: são dezenas de milhares de documentos (nenhuma lista manda tudo de uma vez).
"""
import datetime as dt
from collections import Counter, defaultdict

from django.db.models import Count
from django.utils import timezone

from .models import Pedido, Volume

POR_PAGINA = 100

# Só as situações do fluxo atual — as do escopo congelado (faturado, aguardando_etiquetar,
# concluido) ficam fora, inclusive do "Todas".
SITUACOES = [
    Pedido.Status.PENDENTE, Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO,
    Pedido.Status.CONFERINDO, Pedido.Status.AGUARDANDO_FECHAMENTO, Pedido.Status.CONFERIDO,
    Pedido.Status.NAO_CONFORME, Pedido.Status.CONFERIDO_FORA, Pedido.Status.EMBARCADO,
    Pedido.Status.DEVOLUCAO, Pedido.Status.CANCELADO,
]


def _nome_separador(p):
    if p.separado_por:
        return str(p.separado_por)
    if p.separador_nao_identificado:
        return 'Não identificado'
    return None


def _volumes_por_documento(ids):
    """{pedido_id: [rótulo do tipo de cada volume com itens]}."""
    rotulos_tipo = dict(Volume.Tipo.choices)
    saida = defaultdict(list)
    vols = (Volume.objects.filter(pedido_id__in=ids, itens__isnull=False).distinct()
            .values('id', 'pedido_id', 'tipo', 'embalagem__descricao').order_by('criado_em', 'id'))
    for v in vols:
        saida[v['pedido_id']].append((v['embalagem__descricao'] or '').strip() or rotulos_tipo.get(v['tipo'], v['tipo']))
    return saida


def _tipos(rotulos):
    """['CX3', 'CX3', 'Fardo'] → [{'tipo': 'CX3', 'qtd': 2}, {'tipo': 'Fardo', 'qtd': 1}] (ordem de aparição)."""
    contagem = Counter(rotulos)
    vistos = []
    for r in rotulos:
        if r not in vistos:
            vistos.append(r)
    return [{'tipo': r, 'qtd': contagem[r]} for r in vistos]


def _linhas(docs):
    """Documentos (com sequencia/conferente/separado_por já carregados) → linhas do relatório."""
    volumes = _volumes_por_documento([p.id for p in docs])
    rotulos_status = dict(Pedido.Status.choices)
    linhas = []
    for p in docs:
        nota = p.tipo == Pedido.Tipo.NOTA_FISCAL
        vols = volumes.get(p.id, [])
        tempo = None
        if p.conferencia_iniciada_em and p.conferido_em and p.conferido_em >= p.conferencia_iniciada_em:
            tempo = int((p.conferido_em - p.conferencia_iniciada_em).total_seconds())
        linhas.append({
            'id': p.id,
            'tipo': p.tipo,
            'sequencia': ({'id': p.sequencia.id, 'numero': p.sequencia.numero, 'descricao': p.sequencia.descricao}
                          if p.sequencia else None),
            'documento': p.numero_externo if nota else (p.nf_numero or None),
            'pedidos': [str(x) for x in (p.pedidos_origem or [])] if nota else [p.numero_externo],
            'cliente': p.cliente,
            'conferido_em': p.conferido_em,
            'conferente': p.conferente.username if p.conferente else None,
            'separador': _nome_separador(p),
            'volumes': len(vols),
            'tipos_volumes': _tipos(vols),
            'embarcado_em': p.embarcado_em,
            'status': p.status,
            'status_label': rotulos_status.get(p.status, p.status),
            'tempo_conferencia_s': tempo,
        })
    return linhas


def dia(valor):
    """'AAAA-MM-DD' → date, ou None (vazio/inválido = sem limite)."""
    try:
        return dt.datetime.strptime((valor or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        return None


def _base(de=None, ate=None, empresas=None):
    """Documentos do fluxo atual, emitidos entre `de` e `ate` (dias locais, os dois inclusive).
    A data é a de emissão no Senior (`criado_em` = DATEMI do pedido/nota, só o dia).
    `empresas` = empresas de quem pede (`apps.core.empresas.empresas_de`; None = sem filtro)."""
    from apps.core.empresas import restringir_ids
    base = restringir_ids(Pedido.objects.all(), empresas).filter(status__in=SITUACOES)
    if de:
        base = base.filter(criado_em__gte=timezone.make_aware(dt.datetime.combine(de, dt.time.min)))
    if ate:
        base = base.filter(criado_em__lt=timezone.make_aware(dt.datetime.combine(ate + dt.timedelta(days=1), dt.time.min)))
    return base


def _consulta(situacao, de=None, ate=None, empresas=None):
    base = _base(de, ate, empresas)
    return base.filter(status=situacao) if situacao else base


def todas_as_linhas(situacao='', de=None, ate=None, empresas=None):
    """Exportação (Excel/PDF): todos os documentos da situação e do período, na ordem da tela, em blocos."""
    situacao = situacao if situacao in SITUACOES else ''
    qs = (_consulta(situacao, de, ate, empresas).select_related('sequencia', 'conferente', 'separado_por')
          .order_by('-criado_em', '-id'))
    ids = list(qs.values_list('id', flat=True))
    for i in range(0, len(ids), 2000):
        bloco = ids[i:i + 2000]
        por_id = {p.id: p for p in qs.filter(id__in=bloco)}
        yield from _linhas([por_id[x] for x in bloco if x in por_id])


def rotulo_situacao(situacao):
    return dict(Pedido.Status.choices).get(situacao, 'Todas') if situacao in SITUACOES else 'Todas'


def relatorio(situacao='', pagina=1, de=None, ate=None, empresas=None):
    situacao = situacao if situacao in SITUACOES else ''
    base = _base(de, ate, empresas)
    contagem = dict(base.values_list('status').annotate(n=Count('id')).values_list('status', 'n'))
    qs = base.filter(status=situacao) if situacao else base
    total = sum(contagem.values()) if not situacao else contagem.get(situacao, 0)

    paginas = max(1, -(-total // POR_PAGINA))
    pagina = min(max(1, pagina), paginas)
    inicio = (pagina - 1) * POR_PAGINA
    docs = list(
        qs.select_related('sequencia', 'conferente', 'separado_por')
        .order_by('-criado_em', '-id')[inicio:inicio + POR_PAGINA]
    )
    linhas = _linhas(docs)

    return {
        'situacao': situacao,
        'de': de.isoformat() if de else None,
        'ate': ate.isoformat() if ate else None,
        'situacoes': [{'valor': s.value, 'rotulo': s.label, 'qtd': contagem.get(s.value, 0)} for s in SITUACOES],
        'total': total,
        'pagina': pagina,
        'paginas': paginas,
        'por_pagina': POR_PAGINA,
        'documentos': linhas,
    }
