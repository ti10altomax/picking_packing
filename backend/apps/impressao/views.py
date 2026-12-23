from django.http import HttpResponse
from rest_framework import status as http_status
from rest_framework.decorators import api_view
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.models import Configuracao
from apps.pedidos.models import Impressora, Pedido

from . import services
from .etiqueta import MODELOS, dados_etiquetas, filtrar_volumes, formatar_volumes, ler_volumes, normalizar_modelo
from .models import ImpressaoEtiqueta
from .zpl import gerar_zpl
from apps.core.empresas import empresas_de, pedidos_de, usuarios_de

PERFIS_GESTAO = ('supervisor_patio', 'supervisor_vendas', 'admin')


def _exige(request, perfis):
    if request.user.perfil not in perfis:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    return None


def _modelo(request) -> str:
    """Modelo da etiqueta: `?modelo=` (prévia/comparação) ou o configurado."""
    pedido = request.query_params.get('modelo')
    if pedido and pedido in MODELOS:
        return pedido
    return services.modelo_etiqueta()


def _serializar_impressao(i: ImpressaoEtiqueta) -> dict:
    return {
        'id': i.id,
        'criado_em': i.criado_em,
        'canal': i.canal,
        'canal_label': i.get_canal_display(),
        'status': i.status,
        'impressora': i.impressora.nome if i.impressora else None,
        'impressora_id': i.impressora_id,
        'qtd_etiquetas': i.qtd_etiquetas,
        'automatica': i.automatica,
        'usuario': i.usuario.username if i.usuario else None,
        'erro': i.erro,
        'volumes': i.volumes or None,
        'volumes_texto': formatar_volumes(i.volumes),
    }


def _volumes(valor):
    """`volumes` do corpo ou da query (lista ou "12-30, 35") → (lista|None, resposta de erro|None)."""
    try:
        return ler_volumes(valor), None
    except ValueError as e:
        return None, Response({'resultado': 'volumes_invalidos', 'erro': str(e)},
                              status=http_status.HTTP_400_BAD_REQUEST)


def _serializar_impressora(imp: Impressora, padrao_id: int | None) -> dict:
    return {
        'id': imp.id,
        'nome': imp.nome,
        'modelo': imp.modelo,
        'tipo_conexao': imp.tipo_conexao,
        'mesa': imp.mesa,
        'ip': imp.ip,
        'porta': imp.porta,
        'ultimo_heartbeat': imp.ultimo_heartbeat,
        'padrao': imp.id == padrao_id,
    }


# ---------------------------------------------------------------------------
# Etiquetas de um pedido
# ---------------------------------------------------------------------------

MENSAGEM_SO_IMPRESSORA = ('este documento usa a etiqueta do marketplace — imprima pelo botão Etiqueta, '
                          'escolhendo uma impressora')


@api_view(['GET'])
def etiquetas(request, pk):
    """Conteúdo das etiquetas (para a página HTML) + histórico + bloqueio, se houver."""
    pedido = get_object_or_404(pedidos_de(request.user).select_related('conferente', 'sequencia'), pk=pk)
    services.completar_dados_nf(pedido)   # chave do DANFE / volumes que ainda faltem
    dados = dados_etiquetas(pedido, _modelo(request))
    volumes, err = _volumes(request.query_params.get('volumes'))
    if err:
        return err
    try:
        filtrar_volumes(dados, volumes)   # ?volumes=12-30: só esses (reimpressão pelo navegador)
    except ValueError as e:
        return Response({'resultado': 'volumes_invalidos', 'erro': str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
    dados['bloqueio'] = services.motivo_bloqueio(pedido)
    if services.etiqueta_marketplace(pedido) is not None:
        # a etiqueta deste documento é a do marketplace: esta página (a de volume) não vale para ele
        dados['etiquetas'] = []
        dados['bloqueio'] = {'codigo': 'etiqueta_marketplace', 'mensagem': MENSAGEM_SO_IMPRESSORA}
    dados['impressoes'] = [
        _serializar_impressao(i)
        for i in pedido.impressoes_etiqueta.select_related('impressora', 'usuario')[:20]
    ]
    return Response(dados)


@api_view(['GET'])
def etiquetas_zpl(request, pk):
    """ZPL cru — para testar numa Zebra à mão ou no labelary.com."""
    pedido = get_object_or_404(pedidos_de(request.user).select_related('conferente', 'sequencia'), pk=pk)
    if services.etiqueta_marketplace(pedido) is not None:
        # o ZPL deste documento é o do marketplace (dados do comprador): não é servido aqui
        return Response({'resultado': 'etiqueta_marketplace', 'erro': MENSAGEM_SO_IMPRESSORA},
                        status=http_status.HTTP_409_CONFLICT)
    services.completar_dados_nf(pedido)   # chave do DANFE / volumes que ainda faltem
    dados = dados_etiquetas(pedido, _modelo(request))
    volumes, err = _volumes(request.query_params.get('volumes'))
    if err:
        return err
    try:
        filtrar_volumes(dados, volumes)
    except ValueError as e:
        return Response({'resultado': 'volumes_invalidos', 'erro': str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
    imp = None
    if request.query_params.get('impressora'):
        imp = Impressora.objects.filter(pk=request.query_params['impressora']).first()
    zpl = gerar_zpl(
        dados,
        dpi=(imp.dpi if imp else 203),
        largura_mm=(imp.largura_mm if imp else 100),
        altura_mm=(imp.altura_mm if imp else 150),
    )
    return HttpResponse(zpl, content_type='text/plain; charset=utf-8')


@api_view(['POST'])
def imprimir(request, pk):
    """Dispara a impressão: `{impressora_id}` (rede ou USB) ou `{canal: 'navegador'}`
    (o usuário imprimiu a página HTML e estamos só registrando). Sem nenhum dos
    dois, usa a impressora padrão."""
    pedido = get_object_or_404(pedidos_de(request.user).select_related('conferente', 'sequencia'), pk=pk)
    # `volumes` (2026-11-19): só esses volumes — [12, 13] ou "12-30, 35"; sem ele, todos
    volumes, err = _volumes(request.data.get('volumes'))
    if err:
        return err
    # Etiqueta do marketplace (2026-12-23): uma por pedido — "só alguns volumes" não vale
    marketplace = services.etiqueta_marketplace(pedido) is not None
    if marketplace:
        volumes = None
    canal = (request.data.get('canal') or '').strip()
    impressora = None
    if canal != ImpressaoEtiqueta.Canal.NAVEGADOR:
        imp_id = request.data.get('impressora_id')
        if imp_id:
            impressora = Impressora.objects.filter(pk=imp_id).first()
            if impressora is None:
                return Response({'erro': 'impressora não encontrada'}, status=http_status.HTTP_404_NOT_FOUND)
        else:
            impressora = services.impressora_padrao()
            if impressora is None:
                return Response(
                    {'resultado': 'sem_impressora', 'erro': 'informe impressora_id ou canal=navegador'},
                    status=http_status.HTTP_400_BAD_REQUEST,
                )

    try:
        reg = services.imprimir(pedido, impressora=impressora, canal=canal or None, usuario=request.user,
                                volumes=volumes)
    except services.ErroImpressao as e:
        return Response({'resultado': e.codigo, 'erro': e.mensagem}, status=http_status.HTTP_409_CONFLICT)

    # `na_fila` (agente USB) é sucesso do ponto de vista de quem clicou: o job está na fila
    # e o agente confirma depois (o toast já diz "na fila do agente").
    ok = reg.status in (ImpressaoEtiqueta.Status.OK, ImpressaoEtiqueta.Status.NA_FILA)
    corpo = {'resultado': reg.status if ok else 'erro', 'erro': reg.erro or None, 'impressao': _serializar_impressao(reg)}
    # Impressora do conferente (2026-11-26): a primeira que ele escolhe fica sendo a dele —
    # as próximas etiquetas saem nela sozinhas. Ele troca quando quiser na tela dele.
    # (não para a etiqueta do marketplace: enquanto o e-commerce não tem impressora própria, a
    # decisão é o conferente ser perguntado toda vez — gravar a primeira acabaria com a pergunta)
    if (ok and impressora is not None and request.user.perfil == 'conferente' and not marketplace
            and services.impressora_do_usuario(request.user) is None):
        services.definir_impressora_usuario(request.user, impressora, por=request.user)
        corpo['minha_impressora'] = {'id': impressora.id, 'nome': impressora.nome}
    return Response(corpo, status=http_status.HTTP_200_OK if ok else http_status.HTTP_502_BAD_GATEWAY)


# ---------------------------------------------------------------------------
# Pendentes (gestão)
# ---------------------------------------------------------------------------

@api_view(['GET'])
def pendentes(request):
    err = _exige(request, PERFIS_GESTAO)
    if err:
        return err
    lista = []
    exige_nf = services.etiqueta_exige_nf()
    exige_volumes = services.etiqueta_exige_volumes()
    for p in services.pendentes_qs(empresas_de(request.user)):
        ultimo_erro = p.impressoes_etiqueta.filter(status=ImpressaoEtiqueta.Status.ERRO).first()
        na_fila = services.na_fila_do_agente(p)
        bloqueio = services.motivo_bloqueio(p, exige_nf=exige_nf, exige_volumes=exige_volumes, qtd_volumes=p.n_volumes)
        lista.append({
            'id': p.id,
            'tipo': p.tipo,
            'numero_externo': p.numero_externo,
            'frete': p.frete,
            'cliente': p.cliente,
            'transportadora': p.transportadora,
            'nf_numero': p.nf_numero if p.tipo == Pedido.Tipo.PEDIDO else p.numero_externo,
            'conferido_em': p.conferido_em,
            'conferente': p.conferente.username if p.conferente else None,
            'sequencia_numero': p.sequencia.numero if p.sequencia else None,
            'qtd_volumes': p.n_volumes,
            'nf_volumes': p.nf_volumes,   # volumes da NF no Senior (qtdemb); None = ainda não lido
            'pronta': bloqueio is None,
            'bloqueio': bloqueio,  # {codigo, mensagem} — sem_transportadora | sem_nf | volumes_divergentes
            'ultimo_erro': ultimo_erro.erro if ultimo_erro else None,
            # job esperando o agente USB imprimir (2026-11-11): {impressora, desde}; null = nenhum
            'na_fila': {
                'impressora': na_fila.impressora.nome if na_fila.impressora else None,
                'desde': na_fila.criado_em,
            } if na_fila else None,
        })
    # A chave `aguardando_transportadora` ficou com esse nome por compatibilidade com o
    # APK já instalado; desde 2026-10-27 ela reúne o que aguarda o Senior (transportadora ou NF).
    return Response({
        'prontas': [x for x in lista if x['pronta']],
        'aguardando_transportadora': [x for x in lista if not x['pronta']],
        'exige_nf': exige_nf,
        'exige_volumes': exige_volumes,
    })


# ---------------------------------------------------------------------------
# Impressoras + configuração
# ---------------------------------------------------------------------------

@api_view(['GET'])
def impressoras(request):
    """Impressoras ativas para o seletor (todos os perfis) + padrão + automática."""
    padrao = services.impressora_padrao()
    padrao_id = padrao.id if padrao else None
    minha = services.impressora_do_usuario(request.user)
    return Response({
        'minha': minha.id if minha else None,   # impressora do próprio usuário (2026-11-26)
        'impressoras': [
            _serializar_impressora(i, padrao_id)
            for i in Impressora.objects.filter(ativa=True).order_by('mesa', 'nome')
        ],
        'impressora_padrao': padrao_id,
        'automatica': services.impressao_automatica_ligada(),
        'exige_nf': services.etiqueta_exige_nf(),
    })


# ---------------------------------------------------------------------------
# Impressora de cada conferente (2026-11-26)
# ---------------------------------------------------------------------------

def _impressora_pedida(request):
    """`impressora_id` do corpo → (Impressora|None, resposta de erro|None). Vazio/None = nenhuma."""
    valor = request.data.get('impressora_id')
    if valor in (None, '', 0, '0'):
        return None, None
    imp = Impressora.objects.filter(pk=valor, ativa=True).first() if str(valor).isdigit() else None
    if imp is None:
        return None, Response({'erro': 'impressora não encontrada ou inativa'}, status=http_status.HTTP_404_NOT_FOUND)
    return imp, None


@api_view(['GET', 'PUT'])
def minha_impressora(request):
    """A impressora em que as etiquetas do usuário saem sozinhas. PUT `{impressora_id}` troca;
    `null` volta a perguntar a cada conferência."""
    if request.method == 'PUT':
        imp, err = _impressora_pedida(request)
        if err:
            return err
        services.definir_impressora_usuario(request.user, imp, por=request.user)
    minha = services.impressora_do_usuario(request.user)
    return Response({'impressora': {'id': minha.id, 'nome': minha.nome} if minha else None})


def _linha_conferente(u, prefs: dict) -> dict:
    imp = prefs.get(u.id)
    return {
        'id': u.id, 'username': u.username,
        'nome': (u.get_full_name() or '').strip(),
        'impressora_id': imp.id if imp else None,
        'impressora': imp.nome if imp else None,
        'impressora_ativa': imp.ativa if imp else None,
    }


@api_view(['GET'])
def conferentes_impressoras(request):
    """Conferentes ativos e a impressora de cada um (Admin → Impressoras)."""
    err = _exige(request, ('admin', 'supervisor_patio'))
    if err:
        return err
    from apps.core.models import User
    from .models import ImpressoraUsuario
    usuarios = list(usuarios_de(User.objects.filter(perfil='conferente', is_active=True), request.user).order_by('username'))
    prefs = {p.usuario_id: p.impressora
             for p in ImpressoraUsuario.objects.filter(usuario__in=usuarios).select_related('impressora')}
    return Response({'conferentes': [_linha_conferente(u, prefs) for u in usuarios]})


@api_view(['PUT'])
def impressora_do_conferente(request, user_id):
    err = _exige(request, ('admin', 'supervisor_patio'))
    if err:
        return err
    from apps.core.models import User
    usuario = get_object_or_404(usuarios_de(User.objects.filter(perfil='conferente'), request.user), pk=user_id)
    imp, err = _impressora_pedida(request)
    if err:
        return err
    services.definir_impressora_usuario(usuario, imp, por=request.user)
    return Response(_linha_conferente(usuario, {usuario.id: imp} if imp else {}))


@api_view(['POST'])
def trocar_impressora_conferentes(request):
    """Impressora parada: `{de, para}` passa todos os conferentes de uma para a outra."""
    err = _exige(request, ('admin', 'supervisor_patio'))
    if err:
        return err
    de = Impressora.objects.filter(pk=request.data.get('de')).first()
    para = Impressora.objects.filter(pk=request.data.get('para'), ativa=True).first()
    if de is None or para is None or de.id == para.id:
        return Response({'erro': 'informe duas impressoras diferentes (a de destino ativa)'},
                        status=http_status.HTTP_400_BAD_REQUEST)
    return Response({'trocados': services.trocar_impressora_usuarios(de, para, por=request.user)})


@api_view(['GET', 'PUT'])
def config(request):
    err = _exige(request, ('admin',))
    if err:
        return err
    if request.method == 'PUT':
        if 'impressora_padrao' in request.data:
            valor = request.data.get('impressora_padrao')
            if valor in (None, '', 0, '0'):
                valor = ''
            else:
                if not Impressora.objects.filter(pk=valor, ativa=True).exists():
                    return Response({'erro': 'impressora inválida ou inativa'}, status=http_status.HTTP_400_BAD_REQUEST)
                valor = str(valor)
            Configuracao.objects.update_or_create(
                chave=Configuracao.Chave.IMPRESSORA_PADRAO, defaults={'valor': valor},
            )
        if 'automatica' in request.data:
            Configuracao.objects.update_or_create(
                chave=Configuracao.Chave.ETIQUETA_AUTOMATICA,
                defaults={'valor': 'sim' if request.data.get('automatica') else 'nao'},
            )
        if 'exige_nf' in request.data:
            Configuracao.objects.update_or_create(
                chave=Configuracao.Chave.ETIQUETA_EXIGE_NF,
                defaults={'valor': 'sim' if request.data.get('exige_nf') else 'nao'},
            )
        if 'exige_volumes' in request.data:
            Configuracao.objects.update_or_create(
                chave=Configuracao.Chave.ETIQUETA_EXIGE_VOLUMES,
                defaults={'valor': 'sim' if request.data.get('exige_volumes') else 'nao'},
            )
        if 'modelo' in request.data:
            modelo = request.data.get('modelo')
            if modelo not in MODELOS:
                return Response({'erro': 'modelo de etiqueta inválido'}, status=http_status.HTTP_400_BAD_REQUEST)
            Configuracao.objects.update_or_create(
                chave=Configuracao.Chave.ETIQUETA_MODELO, defaults={'valor': modelo},
            )
    padrao = services.impressora_padrao()
    return Response({
        'impressora_padrao': padrao.id if padrao else None,
        'impressora_padrao_nome': padrao.nome if padrao else None,
        'automatica': services.impressao_automatica_ligada(),
        'exige_nf': services.etiqueta_exige_nf(),
        'exige_volumes': services.etiqueta_exige_volumes(),
        'modelo': services.modelo_etiqueta(),
        'modelos': [{'valor': k, 'label': v['label']} for k, v in MODELOS.items()],
    })
