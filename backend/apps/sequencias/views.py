"""Sequências de separação — fluxo do Sup. Pátio (DESIGN.md §3).

O pátio agrupa pedidos SELECIONADOS em sequências e atribui pedido a pedido a
conferentes dentro delas (push — a supervisora decide quem pega o quê). Tudo
passa por sequência; a antiga atribuição direta foi desativada.
"""
from django.db import transaction
from django.db.models import Count, Max, Min, Q, Sum
from django.utils import timezone
from rest_framework import status as http_status
from rest_framework.decorators import api_view
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.models import User
from apps.pedidos.models import Pedido, PedidoLog, Sequencia, Volume, VolumeItem
from apps.core.empresas import empresa_unica, pedidos_de, sequencias_de, usuario_tem_empresa
from apps.marketplace.servicos import resumo as resumo_marketplace

STATUS_FINAIS = (
    Pedido.Status.CONFERIDO, Pedido.Status.NAO_CONFORME,
    Pedido.Status.CANCELADO, Pedido.Status.AGUARDANDO_FECHAMENTO,
    Pedido.Status.EMBARCADO, Pedido.Status.DEVOLUCAO, Pedido.Status.CONFERIDO_FORA,
)


def _exige_patio(request):
    if request.user.perfil not in ('supervisor_patio', 'admin'):
        return Response(
            {'erro': 'restrito ao Supervisor de Pátio'},
            status=http_status.HTTP_403_FORBIDDEN,
        )
    return None


def _com_contagens(qs):
    return qs.annotate(
        qtd_pedidos=Count('pedidos'),
        qtd_sem_conferente=Count('pedidos', filter=Q(pedidos__status=Pedido.Status.SELECIONADO)),
        qtd_aguardando_etiqueta=Count('pedidos', filter=Q(
            pedidos__status=Pedido.Status.SELECIONADO, pedidos__aguardando_etiqueta=True)),
        qtd_pendentes=Count('pedidos', filter=Q(
            pedidos__status__in=[Pedido.Status.ATRIBUIDO, Pedido.Status.CONFERINDO]
        )),
        qtd_finalizados=Count('pedidos', filter=Q(pedidos__status__in=STATUS_FINAIS)),
        # Não conforme parado (2026-12-17): conta como final, então a sequência conclui com ele
        # e saía da lista do Pátio; a lista mostra a concluída com pendência e há quanto tempo.
        qtd_nao_conforme=Count('pedidos', filter=Q(pedidos__status=Pedido.Status.NAO_CONFORME)),
        nao_conforme_desde=Min(
            'pedidos__nao_conforme_em', filter=Q(pedidos__status=Pedido.Status.NAO_CONFORME),
        ),
    )


def _descricao_limpa(valor) -> str:
    return ' '.join(str(valor or '').split())[:120]


def _serializar_sequencia(seq) -> dict:
    return {
        'id': seq.id,
        'numero': seq.numero,
        'descricao': seq.descricao,
        'status': seq.status,
        'criado_em': seq.criado_em,
        'concluida_em': seq.concluida_em,
        'qtd_pedidos': getattr(seq, 'qtd_pedidos', None),
        'qtd_sem_conferente': getattr(seq, 'qtd_sem_conferente', None),
        'qtd_aguardando_etiqueta': getattr(seq, 'qtd_aguardando_etiqueta', None),
        'automatica': seq.entrada_automatica is not None,
        'qtd_pendentes': getattr(seq, 'qtd_pendentes', None),
        'qtd_finalizados': getattr(seq, 'qtd_finalizados', None),
        'qtd_nao_conforme': getattr(seq, 'qtd_nao_conforme', None),
        'nao_conforme_desde': getattr(seq, 'nao_conforme_desde', None),
    }


def _adicionar_pedidos(seq: Sequencia, ids: list, user) -> tuple[list, list]:
    """Coloca pedidos SELECIONADOS e sem sequência dentro da sequência.

    Só documentos que o usuário enxerga e da empresa da sequência (2026-12-17): sequência
    não mistura empresas — o que é de outra fica em `ignorados`."""
    qs = pedidos_de(user).filter(
        pk__in=ids, status=Pedido.Status.SELECIONADO, sequencia__isnull=True, empresa_id=seq.empresa_id,
    )
    adicionados = list(qs.values_list('id', flat=True))
    qs.update(sequencia=seq)
    for pid in adicionados:
        PedidoLog.objects.create(
            pedido_id=pid, usuario=user,
            acao='pedido_sequenciado',
            payload={'sequencia_id': seq.id, 'numero': seq.numero},
        )
    ignorados = [i for i in ids if i not in adicionados]
    return adicionados, ignorados


# ---------------------------------------------------------------------------
# Listar / criar
# ---------------------------------------------------------------------------

@api_view(['GET', 'POST'])
def listar_ou_criar(request):
    err = _exige_patio(request)
    if err:
        return err

    if request.method == 'POST':
        ids = request.data.get('pedido_ids') or []
        if not isinstance(ids, list):
            return Response({'erro': 'pedido_ids deve ser uma lista'}, status=http_status.HTTP_400_BAD_REQUEST)

        descricao = _descricao_limpa(request.data.get('descricao'))
        # A empresa da sequência vem dos documentos (2026-12-17); sem documento, de quem cria.
        empresas_docs = set(pedidos_de(request.user).filter(
            pk__in=ids, status=Pedido.Status.SELECIONADO, sequencia__isnull=True,
        ).values_list('empresa_id', flat=True))
        if len(empresas_docs) > 1:
            return Response({'erro': 'Os documentos são de empresas diferentes. Monte uma sequência para cada empresa.'},
                            status=http_status.HTTP_400_BAD_REQUEST)
        empresa_id = next(iter(empresas_docs)) if empresas_docs else empresa_unica(request.user)
        if empresa_id is None:
            return Response({'erro': 'Escolha ao menos um documento: a sequência fica na empresa dele.'},
                            status=http_status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            # o número é único entre todas as empresas
            numero = (Sequencia.objects.aggregate(m=Max('numero'))['m'] or 0) + 1
            seq = Sequencia.objects.create(numero=numero, descricao=descricao, criado_por=request.user,
                                           empresa_id=empresa_id)
            adicionados, ignorados = _adicionar_pedidos(seq, ids, request.user)

        seq = _com_contagens(sequencias_de(request.user).filter(pk=seq.pk)).first()
        dados = _serializar_sequencia(seq)
        dados.update({'adicionados': adicionados, 'ignorados': ignorados})
        return Response(dados, status=http_status.HTTP_201_CREATED)

    # GET — por padrão só abertas/em andamento; ?status=concluida traz as concluídas;
    # ?com_pendencia=1 (lista do Pátio no web, 2026-12-17) junta as concluídas que ainda têm
    # documento em Não conforme. Sem o parâmetro (coletor, seletores) nada muda.
    status_filtro = (request.query_params.get('status') or '').strip()
    com_pendencia = request.query_params.get('com_pendencia') == '1'
    qs = _com_contagens(sequencias_de(request.user).all()).order_by('-criado_em')
    if status_filtro:
        qs = qs.filter(status=status_filtro)
    elif com_pendencia:
        qs = qs.filter(~Q(status=Sequencia.Status.CONCLUIDA) | Q(qtd_nao_conforme__gt=0))
    else:
        qs = qs.exclude(status=Sequencia.Status.CONCLUIDA)
    return Response([_serializar_sequencia(s) for s in qs[:100]])


# ---------------------------------------------------------------------------
# Detalhe / excluir
# ---------------------------------------------------------------------------

@api_view(['GET', 'PATCH', 'DELETE'])
def detalhe_ou_excluir(request, pk):
    err = _exige_patio(request)
    if err:
        return err

    seq = get_object_or_404(_com_contagens(sequencias_de(request.user).all()), pk=pk)

    if request.method == 'PATCH':
        # Só a descrição é editável (2026-11-17) — número e status são do sistema
        if 'descricao' not in request.data:
            return Response({'erro': 'informe descricao'}, status=http_status.HTTP_400_BAD_REQUEST)
        seq.descricao = _descricao_limpa(request.data.get('descricao'))
        seq.save(update_fields=['descricao'])
        return Response(_serializar_sequencia(seq))

    if request.method == 'DELETE':
        if seq.status != Sequencia.Status.ABERTA or seq.pedidos.exists():
            return Response(
                {'erro': 'só é possível excluir sequência aberta e vazia'},
                status=http_status.HTTP_400_BAD_REQUEST,
            )
        seq.delete()
        return Response({'ok': True})

    pedidos = (
        seq.pedidos
        .select_related('conferente', 'envio_marketplace')
        .defer('envio_marketplace__etiqueta')      # o arquivo da etiqueta não vem junto na lista
        .annotate(qtd_itens=Count('itens'))
        .order_by('atribuido_em', 'criado_em')
    )
    dados = _serializar_sequencia(seq)
    dados['pedidos'] = [
        {
            'id': p.id,
            'tipo': p.tipo,
            'numero_externo': p.numero_externo,
            'pedidos_origem': p.pedidos_origem,
            'frete': p.frete,
            'transportadora': p.transportadora,
            'cliente': p.cliente,
            'status': p.status,
            'conferente': p.conferente_id,
            'conferente_username': p.conferente.username if p.conferente else None,
            'atribuido_em': p.atribuido_em,
            'qtd_itens': p.qtd_itens,
            # nota já num embarque do Senior (2026-11-24): aviso na linha
            'embarque_numero': p.embarque_numero,
            'em_cotacao': p.em_cotacao,   # cotação de frete (2026-11-26)
            # e-commerce (2026-12-23): segura até a etiqueta do marketplace ser baixada
            'aguardando_etiqueta': p.aguardando_etiqueta,
            'marketplace': resumo_marketplace(p),
        }
        for p in pedidos
    ]
    return Response(dados)


# ---------------------------------------------------------------------------
# Adicionar / remover pedidos (permitido em sequência não concluída, com log)
# ---------------------------------------------------------------------------

@api_view(['POST'])
def adicionar(request, pk):
    err = _exige_patio(request)
    if err:
        return err

    seq = get_object_or_404(sequencias_de(request.user), pk=pk)
    if seq.status == Sequencia.Status.CONCLUIDA:
        return Response({'erro': 'sequência já concluída'}, status=http_status.HTTP_400_BAD_REQUEST)

    ids = request.data.get('pedido_ids') or []
    if not isinstance(ids, list) or not ids:
        return Response({'erro': 'pedido_ids obrigatório'}, status=http_status.HTTP_400_BAD_REQUEST)

    adicionados, ignorados = _adicionar_pedidos(seq, ids, request.user)
    return Response({'adicionados': adicionados, 'ignorados': ignorados})


@api_view(['POST'])
def remover(request, pk):
    err = _exige_patio(request)
    if err:
        return err

    seq = get_object_or_404(sequencias_de(request.user), pk=pk)
    ids = request.data.get('pedido_ids') or []
    if not isinstance(ids, list) or not ids:
        return Response({'erro': 'pedido_ids obrigatório'}, status=http_status.HTTP_400_BAD_REQUEST)

    removidos = []
    with transaction.atomic():
        # Só sai da sequência quem ainda não entrou em conferência.
        for pedido in seq.pedidos.filter(
            pk__in=ids, status__in=[Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO],
        ):
            campos = ['sequencia']
            if pedido.status == Pedido.Status.ATRIBUIDO:
                # Desatribui: fora da sequência não existe atribuição (tudo via sequência)
                pedido.status = Pedido.Status.SELECIONADO
                pedido.conferente = None
                pedido.atribuido_em = None
                pedido.atribuido_por = None
                campos += ['status', 'conferente', 'atribuido_em', 'atribuido_por']
            pedido.sequencia = None
            pedido.save(update_fields=campos)
            PedidoLog.objects.create(
                pedido=pedido, usuario=request.user,
                acao='pedido_removido_sequencia',
                payload={'sequencia_id': seq.id, 'numero': seq.numero},
            )
            removidos.append(pedido.id)

    seq.recalcular_status()
    ignorados = [i for i in ids if i not in removidos]
    return Response({'removidos': removidos, 'ignorados': ignorados})


# ---------------------------------------------------------------------------
# Relatório agrupado por sequência (DESIGN.md §4.3) — produto × tipo de volume
# ---------------------------------------------------------------------------

@api_view(['GET'])
def relatorio(request, pk):
    """Total de cada produto por tipo de volume na sequência. Consumidor: diretor."""
    if request.user.perfil not in ('supervisor_patio', 'supervisor_vendas', 'admin'):
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)

    seq = get_object_or_404(sequencias_de(request.user), pk=pk)

    agregados = (
        VolumeItem.objects
        .filter(volume__pedido__sequencia=seq)
        .values('pedido_item__sku', 'pedido_item__descricao', 'volume__tipo')
        .annotate(total=Sum('qtd'))
    )

    por_produto: dict = {}
    for linha in agregados:
        sku = linha['pedido_item__sku']
        row = por_produto.setdefault(sku, {
            'sku': sku,
            'descricao': linha['pedido_item__descricao'],
            'caixa': 0, 'fardo': 0, 'outro': 0, 'total': 0,
        })
        row[linha['volume__tipo']] += linha['total']
        row['total'] += linha['total']

    linhas = sorted(por_produto.values(), key=lambda r: (r['descricao'] or '', r['sku']))
    totais = {
        'caixa': sum(r['caixa'] for r in linhas),
        'fardo': sum(r['fardo'] for r in linhas),
        'outro': sum(r['outro'] for r in linhas),
        'total': sum(r['total'] for r in linhas),
    }
    volumes = {
        v['tipo']: v['n']
        for v in Volume.objects.filter(pedido__sequencia=seq).values('tipo').annotate(n=Count('id'))
    }

    # Lista de documentos da sequência (ponto 2 da diretoria, 2026-10-01): cabeçalho
    # do relatório — qual NF/pedido compõe a onda, com quem está, quantos volumes saíram.
    # Volumes por tipo e unidades por documento vêm de duas agregações, sem N+1.
    vol_por_doc: dict = {}
    for v in Volume.objects.filter(pedido__sequencia=seq).values('pedido_id', 'tipo').annotate(n=Count('id')):
        vol_por_doc.setdefault(v['pedido_id'], {'caixa': 0, 'fardo': 0, 'outro': 0})[v['tipo']] = v['n']
    unid_por_doc: dict = {}
    for r in (
        seq.pedidos
        .annotate(
            unid_pedidas=Sum('itens__qtd_pedida', filter=Q(itens__status='ok')),
            unid_conferidas=Sum('itens__qtd_separada', filter=Q(itens__status='ok')),
        )
        .values('id', 'unid_pedidas', 'unid_conferidas')
    ):
        unid_por_doc[r['id']] = r

    status_label = dict(Pedido.Status.choices)
    documentos = []
    for p in (
        seq.pedidos
        .select_related('conferente', 'separado_por', 'transferido_para')
        .order_by('atribuido_em', 'criado_em')
    ):
        vols = vol_por_doc.get(p.id, {'caixa': 0, 'fardo': 0, 'outro': 0})
        unid = unid_por_doc.get(p.id, {})
        documentos.append({
            'id': p.id,
            'tipo': p.tipo,
            'numero_externo': p.numero_externo,
            'frete': p.frete,
            'frete_label': p.frete_label,
            'transportadora': p.transportadora,
            'cliente': p.cliente,
            'status': p.status,
            'status_label': status_label.get(p.status, p.status),
            'conferente': p.conferente.username if p.conferente else None,
            'separado_por': str(p.separado_por) if p.separado_por else None,
            'separador_nao_identificado': p.separador_nao_identificado,
            'volumes': {**vols, 'total': sum(vols.values())},
            'unid_pedidas': unid.get('unid_pedidas') or 0,
            'unid_conferidas': unid.get('unid_conferidas') or 0,
            'conferido_em': p.conferido_em,
            'transferido_para': p.transferido_para.numero_externo if p.transferido_para else None,
        })

    return Response({
        'sequencia': {
            'id': seq.id, 'numero': seq.numero, 'status': seq.status,
            'criado_em': seq.criado_em, 'concluida_em': seq.concluida_em,
        },
        'documentos': documentos,
        'linhas': linhas,
        'totais': totais,
        'volumes': volumes,
    })


# ---------------------------------------------------------------------------
# Atribuir pedidos da sequência a um conferente (Selecionado → Atribuído)
# ---------------------------------------------------------------------------

@api_view(['POST'])
def atribuir(request, pk):
    err = _exige_patio(request)
    if err:
        return err

    seq = get_object_or_404(sequencias_de(request.user), pk=pk)
    if seq.status == Sequencia.Status.CONCLUIDA:
        return Response({'erro': 'sequência já concluída'}, status=http_status.HTTP_400_BAD_REQUEST)

    ids = request.data.get('pedido_ids') or []
    conferente_id = request.data.get('conferente_id')
    if not isinstance(ids, list) or not ids:
        return Response({'erro': 'pedido_ids obrigatório'}, status=http_status.HTTP_400_BAD_REQUEST)
    if not conferente_id:
        return Response({'erro': 'conferente_id obrigatório'}, status=http_status.HTTP_400_BAD_REQUEST)

    conferente = User.objects.filter(
        pk=conferente_id, perfil=User.Perfil.CONFERENTE, is_active=True,
    ).first()
    if not conferente or not usuario_tem_empresa(conferente, seq.empresa_id):
        # conferente de outra empresa = como se não existisse
        return Response({'erro': 'conferente inválido ou inativo'}, status=http_status.HTTP_400_BAD_REQUEST)

    agora = timezone.now()
    atribuidos = []
    with transaction.atomic():
        # Aceita Selecionado (1ª atribuição) e Atribuído (reatribuição antes de iniciar).
        # Nota do e-commerce esperando a etiqueta do marketplace não é atribuída (2026-12-23):
        # fica em `ignorados` e em `aguardando_etiqueta`.
        for pedido in seq.pedidos.filter(
            pk__in=ids, status__in=[Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO],
            aguardando_etiqueta=False,
        ):
            reatribuicao = pedido.conferente_id is not None
            pedido.status = Pedido.Status.ATRIBUIDO
            pedido.conferente = conferente
            pedido.atribuido_em = agora
            pedido.atribuido_por = request.user
            pedido.save(update_fields=['status', 'conferente', 'atribuido_em', 'atribuido_por'])
            PedidoLog.objects.create(
                pedido=pedido, usuario=request.user,
                acao='pedido_atribuido',
                payload={
                    'conferente_id': conferente.id, 'conferente': conferente.username,
                    'sequencia_id': seq.id, 'numero': seq.numero,
                    'reatribuicao': reatribuicao,
                },
            )
            atribuidos.append(pedido.id)

    ignorados = [i for i in ids if i not in atribuidos]
    return Response({
        'atribuidos': atribuidos,
        'ignorados': ignorados,
        'aguardando_etiqueta': list(
            seq.pedidos.filter(pk__in=ignorados, aguardando_etiqueta=True).values_list('id', flat=True)
        ) if ignorados else [],
        'conferente': conferente.username,
    })
