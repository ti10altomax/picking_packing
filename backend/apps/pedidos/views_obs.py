"""Views de observabilidade dos pedidos (2026-10-08): histórico e painel "agora".

Ficam fora do PedidoViewSet para não misturar com as ações de fluxo; as rotas
entram em pedidos/urls.py antes do router (não colidem com `pedidos/<pk>/`).
"""
import datetime as dt

from django.utils import timezone
from rest_framework import status as http_status
from rest_framework.decorators import api_view
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from . import agora as painel_agora
from . import desempenho_conferentes
from .historico import linha_do_tempo
from .models import Pedido
from apps.core.empresas import empresas_de, pedidos_de

PERFIS_GESTAO = ('supervisor_patio', 'supervisor_vendas', 'admin')
# Desempenho dos conferentes (2026-12-03): números de pessoas — só quem cuida da equipe do pátio
PERFIS_DESEMPENHO = ('supervisor_patio', 'admin')


@api_view(['GET'])
def historico_pedido(request, pk):
    """Linha do tempo do documento (PedidoLog com rótulos). Supervisores, admin
    e o próprio conferente do pedido."""
    pedido = get_object_or_404(pedidos_de(request.user).select_related('conferente', 'sequencia'), pk=pk)
    if request.user.perfil not in PERFIS_GESTAO and pedido.conferente_id != request.user.id:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    return Response({
        'pedido': {
            'id': pedido.id, 'tipo': pedido.tipo, 'numero_externo': pedido.numero_externo,
            'cliente': pedido.cliente, 'status': pedido.status, 'status_label': pedido.get_status_display(),
            'conferente': pedido.conferente.username if pedido.conferente else None,
            'sequencia': pedido.sequencia.numero if pedido.sequencia else None,
            'transportadora': pedido.transportadora,
        },
        'eventos': linha_do_tempo(pedido),
    })


@api_view(['GET'])
def agora(request):
    """Painel "agora no galpão" (supervisores e admin)."""
    if request.user.perfil not in PERFIS_GESTAO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    return Response(painel_agora.painel(empresas_de(request.user)))


def _dia(valor, padrao):
    try:
        return dt.datetime.strptime((valor or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        return padrao


@api_view(['GET'])
def previsao_conferencia(request):
    """Gestão → Previsão (2026-12-04): leituras previstas de cada documento nas sequências do Pátio
    + calibração pelo histórico (apps/pedidos/previsao.py). A simulação do tempo é feita na tela.
    `?recalibrar=1` refaz a calibração (guardada 1 h). Sup. Pátio e admin."""
    if request.user.perfil not in PERFIS_DESEMPENHO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    from . import previsao
    if previsao.espelho_vazio():
        previsao.sincronizar()      # logo depois do deploy, antes do primeiro beat
    return Response(previsao.painel(recalibrar=request.query_params.get('recalibrar') == '1',
                                    empresas=empresas_de(request.user)))


@api_view(['GET'])
def previsao_diferencas(request):
    """Gestão → Previsão → Notas com diferença (2026-12-15): previsto × realizado em leituras, nota
    por nota, nas conferências concluídas nos últimos `?dias=` (30; até 62). `?sentido=diferenca|
    previsto|real|todas`, `?ordem=diferenca|pct|recentes`, `?busca=`, `?sem_mult=1`, `?pagina=`
    (100 por página), `?atualizar=1` refaz a lista guardada (10 min). Sup. Pátio e admin.
    Regra em apps/pedidos/previsao_diferencas.py."""
    if request.user.perfil not in PERFIS_DESEMPENHO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    from . import previsao_diferencas as dif
    q = request.query_params
    try:
        pagina = int(q.get('pagina') or 1)
    except ValueError:
        pagina = 1
    return Response(dif.relatorio(
        dias=dif.dias_validos(q.get('dias')), sentido=(q.get('sentido') or '').strip(),
        ordem=(q.get('ordem') or '').strip(), busca=q.get('busca') or '',
        sem_mult=q.get('sem_mult') == '1', pagina=pagina, atualizar=q.get('atualizar') == '1',
        empresas=empresas_de(request.user)))


@api_view(['GET'])
def previsao_diferencas_nota(request, pk):
    """Uma nota do relatório aberta produto por produto: cadastro, previsto, como foi lançado."""
    if request.user.perfil not in PERFIS_DESEMPENHO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    from . import previsao_diferencas as dif
    pedido = get_object_or_404(pedidos_de(request.user).only('id'), pk=pk)
    return Response({'id': pedido.id, 'produtos': dif.produtos_da_nota(pedido.id)})


@api_view(['GET'])
def previsao_diferencas_exportar(request):
    """O relatório em Excel: todas as notas do período + os produtos com diferença de cada uma."""
    if request.user.perfil not in PERFIS_DESEMPENHO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    from django.http import HttpResponse
    from . import previsao_diferencas as dif
    conteudo, nome = dif.excel(dif.dias_validos(request.query_params.get('dias')), empresas_de(request.user))
    resposta = HttpResponse(conteudo, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resposta['Content-Disposition'] = f'attachment; filename="{nome}"'
    resposta['Access-Control-Expose-Headers'] = 'Content-Disposition'
    return resposta


@api_view(['GET'])
def desempenho_dos_conferentes(request):
    """Gestão → Desempenho: leituras, conferências e tempos de cada conferente num período.
    `?de=AAAA-MM-DD&ate=AAAA-MM-DD` (os dois inclusive; sem eles, hoje) e `conferente=<id>`
    para levar também as conferências dele uma a uma. Sup. Pátio e admin."""
    if request.user.perfil not in PERFIS_DESEMPENHO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    hoje = timezone.localdate()
    de = _dia(request.query_params.get('de'), hoje)
    ate = _dia(request.query_params.get('ate'), de if request.query_params.get('de') else hoje)
    conferente = request.query_params.get('conferente') or ''
    try:
        return Response(desempenho_conferentes.relatorio(de, ate, int(conferente) if conferente.isdigit() else None,
                                                         empresas=empresas_de(request.user)))
    except desempenho_conferentes.PeriodoInvalido as e:
        return Response({'erro': str(e)}, status=http_status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
def relatorio_geral(request):
    """Gestão → Relatório geral (2026-12-11): todos os documentos com a situação de cada um,
    `?situacao=<status>` (vazio = todas do fluxo atual), `?de=&ate=` (AAAA-MM-DD, emissão no Senior,
    os dois inclusive) e `?pagina=N` (100 por página).
    Supervisores e admin. Regra em apps/pedidos/relatorio_geral.py."""
    if request.user.perfil not in PERFIS_GESTAO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    from . import relatorio_geral as rel
    try:
        pagina = int(request.query_params.get('pagina') or 1)
    except ValueError:
        pagina = 1
    q = request.query_params
    return Response(rel.relatorio((q.get('situacao') or '').strip(), pagina, rel.dia(q.get('de')), rel.dia(q.get('ate')),
                                  empresas=empresas_de(request.user)))


@api_view(['GET'])
def relatorio_geral_exportar(request):
    """Relatório geral em arquivo (2026-12-11): `?formato=xlsx|pdf&situacao=<status>` — a situação
    inteira, não só a página da tela. Supervisores e admin."""
    if request.user.perfil not in PERFIS_GESTAO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    from django.http import HttpResponse
    from . import relatorio_geral, relatorio_geral_exportar as exp
    formato = (request.query_params.get('formato') or '').strip().lower()
    situacao = (request.query_params.get('situacao') or '').strip()
    de, ate = relatorio_geral.dia(request.query_params.get('de')), relatorio_geral.dia(request.query_params.get('ate'))
    if formato == 'xlsx':
        conteudo, tipo = exp.excel(situacao, de, ate, empresas_de(request.user)), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif formato == 'pdf':
        conteudo, tipo = exp.pdf(situacao, de, ate, empresas_de(request.user)), 'application/pdf'
    else:
        return Response({'erro': 'formato deve ser xlsx ou pdf'}, status=http_status.HTTP_400_BAD_REQUEST)
    resposta = HttpResponse(conteudo, content_type=tipo)
    resposta['Content-Disposition'] = f'attachment; filename="{exp.nome_arquivo(situacao, formato)}"'
    resposta['Access-Control-Expose-Headers'] = 'Content-Disposition'
    return resposta
