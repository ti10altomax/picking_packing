from django.db.models import Q
from rest_framework import status as http_status
from rest_framework.decorators import api_view
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.core.models import Configuracao
from apps.pedidos.models import Impressora, Pedido
from apps.impressao.services import aguarda_primeira_etiqueta, motivo_bloqueio
from apps.pedidos.nf_vinculo import aplicar_vinculo, descobrir_nf, pedidos_da_nf

from . import senior, services
from .models import CartaCorrecao
from .services import ErroCarta
from apps.core.empresas import empresas_lidas_de, pedidos_de, restringir


def _exige(request, perfis=None):
    """Default = `Configuracao.cce_perfis` + admin (services.perfis_cce), lido a cada chamada
    para a troca no Django Admin valer na hora."""
    if request.user.perfil not in (perfis or services.perfis_cce()):
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    return None


@api_view(['GET'])
def permissao(request):
    """O web esconde o menu Gestão → Cartas de correção e o botão Corrigir NF com isto.
    Qualquer usuário logado pode perguntar; a regra de verdade é o `_exige` de cada endpoint."""
    return Response({'pode': services.pode_ver_cartas(request.user), 'perfis': list(services.perfis_cce())})


def _erro(e: ErroCarta):
    return Response({'erro': e.mensagem, 'codigo': e.codigo}, status=e.http)


def _corpo(request) -> tuple[str, str, str, str]:
    d = request.data
    return (
        str(d.get('codtra') or ''),
        str(d.get('frete') or '').upper(),
        '' if d.get('volumes') is None else str(d.get('volumes')),
        str(d.get('complemento') or ''),
    )


@api_view(['GET'])
def preparar(request, pk):
    """Tudo que a tela precisa antes de confirmar: elegibilidade, NF alvo (própria ou vinculada
    ao pedido), situação no Senior, cartas anteriores, transportadora/frete/volumes atuais,
    cartas já feitas pelo Separa, modo."""
    err = _exige(request)
    if err:
        return err
    pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
    dados = services.preparar(pedido)
    # O vínculo sob demanda pode ter acabado de gravar a NF no pedido: a lista de Conferidos
    # usa isto para liberar o botão Etiqueta na hora, sem recarregar.
    dados['etiqueta_bloqueio'] = motivo_bloqueio(pedido)
    # A carta pode soltar a 1ª etiqueta deste documento → o modal pergunta onde imprimir (2026-12-02)
    dados['etiqueta_aguardando'] = aguarda_primeira_etiqueta(pedido)
    return Response(dados)


@api_view(['POST'])
def previa(request, pk):
    """Texto da carta como vai ser enviado (sem chamar o WS). Body: {codtra?, frete?, volumes?, complemento?}."""
    err = _exige(request)
    if err:
        return err
    pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
    try:
        return Response(services.previa(pedido, *_corpo(request)))
    except ErroCarta as e:
        return _erro(e)


@api_view(['POST'])
def executar(request, pk):
    """Faz a carta conforme o modo (só gravar | transmitir e, autorizada, gravar). Body: {codtra?, frete?, volumes?, complemento?}."""
    err = _exige(request)
    if err:
        return err
    pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
    # Onde a etiqueta que a carta liberar vai sair (2026-12-02): `etiqueta_impressora_id` = id de
    # uma impressora ativa | 'nao_imprimir'. Ausente (a tela não perguntou) = a etiqueta não sai
    # sozinha: desde 2026-12-07 carta feita à mão nunca imprime na impressora do conferente
    # (`impressao.services.escolha_de_quem_corrigiu`); fica para o botão Etiqueta.
    destino = request.data.get('etiqueta_impressora_id')
    impressora, nao_imprimir = None, False
    if destino == 'nao_imprimir':
        nao_imprimir = True
    elif destino not in (None, ''):
        impressora = Impressora.objects.filter(pk=destino, ativa=True).first() if str(destino).isdigit() else None
        if impressora is None:
            return Response({'erro': 'impressora da etiqueta não encontrada ou inativa', 'codigo': 'impressora_invalida'},
                            status=http_status.HTTP_400_BAD_REQUEST)
    try:
        carta = services.executar(pedido, request.user, *_corpo(request),
                                  etiqueta_impressora=impressora, etiqueta_nao_imprimir=nao_imprimir)
    except ErroCarta as e:
        return _erro(e)
    pedido.refresh_from_db()
    return Response({
        'carta': services.serializar(carta),
        'pedido': {'id': pedido.id, 'codtra': pedido.codtra, 'transportadora': pedido.transportadora, 'frete': pedido.frete,
                   'nf_numero': pedido.nf_numero, 'etiqueta_bloqueio': motivo_bloqueio(pedido)},
        # veredito da etiqueta disparada pela carta: {resultado, impressora, …} | null (nada disparado)
        'etiqueta': getattr(carta, '_etiqueta', None),
    }, status=http_status.HTTP_201_CREATED)


@api_view(['POST'])
def reenviar(request, pk):
    """Carta completa repetindo o que a nota tem hoje (2026-11-19). Body: {complemento?}."""
    err = _exige(request)
    if err:
        return err
    pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
    try:
        carta = services.reenviar(pedido, request.user, str(request.data.get('complemento') or ''))
    except ErroCarta as e:
        return _erro(e)
    pedido.refresh_from_db()
    return Response({
        'carta': services.serializar(carta),
        'pedido': {'id': pedido.id, 'codtra': pedido.codtra, 'transportadora': pedido.transportadora, 'frete': pedido.frete,
                   'nf_numero': pedido.nf_numero, 'etiqueta_bloqueio': motivo_bloqueio(pedido)},
    }, status=http_status.HTTP_201_CREATED)


@api_view(['POST'])
def reimportar(request, carta_id):
    """Carta do Separa autorizada na SEFAZ que sumiu da E140CCE → grava de volta no Senior como autorizada."""
    err = _exige(request)
    if err:
        return err
    carta = get_object_or_404(restringir(CartaCorrecao.objects.all(), request.user, 'pedido__empresa_id')
                              .select_related('pedido'), pk=carta_id)
    try:
        return Response(services.reimportar(carta, request.user))
    except ErroCarta as e:
        return _erro(e)


@api_view(['POST'])
def verificar(request, pk):
    """Relê a E140CCE agora e atualiza as cartas do Separa desta nota (o beat faz o mesmo a cada 10 min)."""
    err = _exige(request)
    if err:
        return err
    pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
    ident = pedido.identificacao_nf
    if not ident:
        return Response({'erro': 'documento sem NF'}, status=http_status.HTTP_400_BAD_REQUEST)
    mudadas = services.reconciliar_nf(pedido, ident)
    # carta autorizada cuja nota ainda não foi atualizada no Senior: tenta o Gravar agora (2026-11-24)
    for c in pedido.cartas_correcao.all():
        if services.gravacao_pendente(c):
            services.completar_gravacao(c.id, request.user)
    return Response({'atualizadas': [services.serializar(c) for c in mudadas],
                     'cartas': [services.serializar(c) for c in pedido.cartas_correcao.select_related('usuario')[:10]]})


@api_view(['GET'])
def transportadoras(request):
    err = _exige(request)
    if err:
        return err
    try:
        lista = senior.transportadoras(request.query_params.get('q', ''))
    except Exception as e:
        return Response({'erro': f'Senior (Oracle) indisponível: {e}'}, status=http_status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response({'transportadoras': lista})


def _doc(p: Pedido) -> dict:
    return {
        'id': p.id, 'numero_externo': p.numero_externo, 'tipo': p.tipo, 'status': p.status,
        'frete': p.frete, 'cliente': p.cliente, 'codtra': p.codtra, 'transportadora': p.transportadora,
        'codfil': p.codfil, 'codsnf': p.codsnf, 'nf_codsnf': p.nf_codsnf, 'nf_numero': p.nf_numero,
    }


@api_view(['GET'])
def documentos(request):
    """Busca do documento para a carta (Gestão → Cartas de correção): número do pedido, número da
    NF (própria ou já vinculada) ou cliente. Número que não bate com nada local → pergunta ao Senior
    de qual pedido a NF saiu (E140IPV), vincula e devolve esse pedido."""
    err = _exige(request)
    if err:
        return err
    q = request.query_params.get('q', '').strip()
    if not q:
        return Response({'documentos': [], 'origem_senior': False, 'aviso': ''})
    qs = (pedidos_de(request.user).filter(Q(numero_externo__icontains=q) | Q(nf_numero__icontains=q) | Q(cliente__icontains=q))
          .order_by('-criado_em'))
    docs = list(qs[:15])
    origem_senior = False
    aviso = ''
    # Só nas empresas lidas do Senior que o usuário enxerga, e cada linha só casa com pedido
    # da empresa de onde veio (2026-12-18).
    lidas = empresas_lidas_de(request.user)
    if q.isdigit() and not any(d.numero_externo == q or d.nf_numero == q for d in docs) and lidas:
        rows = []
        try:
            for empresa in lidas:
                rows += [(empresa, r) for r in pedidos_da_nf(q, empresa.codigo)]
        except Exception as e:
            rows = []
            aviso = f'Não consegui consultar a NF {q} no Senior: {e}'
        fora = []
        for empresa, r in rows:
            numped = str(int(r['numped']))
            filped = str(int(r['filped'])) if r.get('filped') is not None else ''
            achados = list(pedidos_de(request.user).filter(empresa=empresa, tipo=Pedido.Tipo.PEDIDO, numero_externo=numped)
                           .filter(Q(codfil=filped) | Q(codfil='')))
            if not achados:
                fora.append(numped)
                continue
            for p in achados:
                # linha completa (codtra/ciffob/qtdemb) quando der; a linha da busca inversa é magra
                if not descobrir_nf(p):
                    aplicar_vinculo(p, r)
                origem_senior = True
                if all(d.id != p.id for d in docs):
                    docs.insert(0, p)
        if fora:
            aviso = f"A NF {q} saiu do pedido {', '.join(fora)}, que não está no Separa."
        elif not rows and not aviso:
            aviso = f'NF {q} não encontrada no Senior como nota de pedido.'
    return Response({'documentos': [_doc(p) for p in docs], 'origem_senior': origem_senior, 'aviso': aviso})


@api_view(['GET'])
def listar(request):
    """Cartas feitas pelo Separa (Gestão → Cartas de correção). ?status= ?search= ?pedido="""
    err = _exige(request)
    if err:
        return err
    qs = restringir(CartaCorrecao.objects.all(), request.user, 'pedido__empresa_id').select_related('pedido', 'usuario')
    st = request.query_params.get('status', '').strip()
    if st:
        qs = qs.filter(status=st)
    pedido_id = request.query_params.get('pedido', '').strip()
    if pedido_id.isdigit():
        qs = qs.filter(pedido_id=int(pedido_id))
    search = request.query_params.get('search', '').strip()
    if search:
        qs = qs.filter(Q(pedido__numero_externo__icontains=search) | Q(nf_numero__icontains=search)
                       | Q(pedido__cliente__icontains=search)
                       | Q(transportadora_nova__icontains=search) | Q(transportadora_anterior__icontains=search))
    return Response({'cartas': [services.serializar(c) for c in qs[:200]], 'config': services.configuracao()})


@api_view(['GET', 'PUT'])
def config(request):
    """Modo (desligado | gravar | gravar_e_transmitir), tipGer e texto (montado | livre).
    Leitura: gestão; escrita: admin. As mesmas chaves existem no Django Admin → Configurações.
    `cce_perfis` (quem pode corrigir) NÃO entra aqui de propósito: só no Django Admin, para
    um supervisor não conseguir se liberar sozinho (2026-10-28)."""
    err = _exige(request)
    if err:
        return err
    if request.method == 'PUT':
        err = _exige(request, ('admin',))
        if err:
            return err
        if 'modo' in request.data:
            modo = str(request.data.get('modo') or '')
            if modo not in services.MODOS:
                return Response({'erro': f'modo inválido; use {", ".join(services.MODOS)}'}, status=http_status.HTTP_400_BAD_REQUEST)
            Configuracao.objects.update_or_create(chave=Configuracao.Chave.CCE_MODO, defaults={'valor': modo})
        if 'tipger' in request.data:
            tipger = str(request.data.get('tipger') or '')
            if tipger not in ('1', '2'):
                return Response({'erro': 'tipger deve ser 1 (gerar XML) ou 2 (eDocs)'}, status=http_status.HTTP_400_BAD_REQUEST)
            Configuracao.objects.update_or_create(chave=Configuracao.Chave.CCE_TIPGER, defaults={'valor': tipger})
        if 'texto' in request.data:
            texto = str(request.data.get('texto') or '')
            if texto not in services.TEXTOS:
                return Response({'erro': f'texto inválido; use {", ".join(services.TEXTOS)}'}, status=http_status.HTTP_400_BAD_REQUEST)
            Configuracao.objects.update_or_create(chave=Configuracao.Chave.CCE_TEXTO, defaults={'valor': texto})
        # Carta dos volumes gerada sozinha (2026-11-26): ao ligar, vale só para o que for
        # concluído dali em diante (automatica.configurar grava o instante).
        if 'volumes_automatica' in request.data:
            valor = request.data.get('volumes_automatica')
            if not isinstance(valor, bool):
                return Response({'erro': 'volumes_automatica deve ser true ou false'}, status=http_status.HTTP_400_BAD_REQUEST)
            from . import automatica
            automatica.configurar(valor)
    return Response(services.configuracao())
