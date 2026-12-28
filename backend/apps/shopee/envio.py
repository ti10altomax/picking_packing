"""A Shopee para a máquina de passos do marketplace (apps/marketplace/fluxo.py) — 2026-12-23.

Contratos lidos na documentação oficial da Open Platform em 23/12/2026 (referência da API
v2 e guias 229, 292, 382 e 383). Em 28/12/2026 rodaram de verdade, em produção, a consulta,
o rastreio e a etiqueta (12 notas). `upload_invoice_doc` e `ship_order` NUNCA rodaram contra
a Shopee de verdade: a primeira vez de cada uma é numa nota só, pelo comando
`manage.py marketplace_passo`.

O que cada função faz lá:
  consultar        GET  /api/v2/order/get_order_detail              (leitura; até 50 pedidos)
  informar_nota    POST /api/v2/order/upload_invoice_doc            (envia o arquivo XML da NF-e)
  organizar_envio  GET  /api/v2/logistics/get_shipping_parameter    (leitura)
                   POST /api/v2/logistics/ship_order                (coleta ou postagem — NÃO TEM VOLTA)
  previa_envio     GET  /api/v2/logistics/get_shipping_parameter    (leitura; o que seria enviado)

Coleta × postagem (2026-12-28): quem diz é o `info_needed` do get_shipping_parameter. A loja
da Ameizin posta pela Shopee Express (`info_needed: {'dropoff': []}`) — o ship_order leva
`dropoff: {}`. O corpo da postagem saiu da memória da documentação (o campo vai mesmo vazio),
não de uma leitura feita nesse dia: a primeira chamada de verdade é o teste. Nenhuma resposta
de verdade ofereceu coleta até hoje.
  rastreio         GET  /api/v2/logistics/get_tracking_number       (leitura)
  etiqueta         POST /api/v2/logistics/get_shipping_document_parameter   (tipos de etiqueta)
                   POST /api/v2/logistics/create_shipping_document_job      (pede a geração)
                   POST /api/v2/logistics/get_shipping_document_job_status
                   POST /api/v2/logistics/download_shipping_document_job_filelink  (+ download)

A etiqueta usa o caminho novo (por "job"), que a Shopee pede para todos até o 2º trimestre
de 2027; o antigo (create/get_result/download_shipping_document) continua no ar por enquanto.

Regras que saem da documentação e moram aqui:
  - `order_status` sozinho não diz a fase: `READY_TO_SHIP` aparece antes e depois da nota e
    até depois de o envio ser organizado. A fase sai de `order_status` + `invoice_data.status`
    (`valid` / `pending`) + `package_list[0].logistics_status`.
  - Pedido dividido em mais de um pacote, atendido pelo Full ou em situação que o Separa não
    conhece: só espera, com o motivo — nunca um palpite.
  - Resposta "já foi feito / está em processamento" numa chamada de escrita não é recusa:
    vira "olhar de novo" (duas pessoas ainda fazem os mesmos pedidos à mão).

Nada daqui loga nem devolve token, assinatura, link de download, XML ou etiqueta.
"""
import re
from datetime import datetime, timezone as dt_timezone

from apps.marketplace import fluxo
from apps.marketplace.erros import CanalForaDoAr, CanalNaoConfigurado, CanalRecusou

from . import cliente

LOTE = 50
CAMPOS_DO_PEDIDO = 'pay_time,invoice_data,package_list,split_up,fulfillment_flag'
TIPO_ARQUIVO_XML = '4'          # upload_invoice_doc: 1 pdf · 2 jpeg · 3 png · 4 xml
XML_MAX_BYTES = 1024 * 1024     # a Shopee aceita arquivo de até 1 MB

# logistics_status do pacote
LOGISTICA_PRONTA = 'LOGISTICS_READY'                    # falta organizar o envio (coleta ou postagem)
LOGISTICA_PEDIDA = 'LOGISTICS_REQUEST_CREATED'          # envio já organizado

ENVIADOS = ('SHIPPED', 'TO_CONFIRM_RECEIVE', 'COMPLETED', 'TO_RETURN')
TIPOS_ETIQUETA = ('THERMAL_AIR_WAYBILL', 'NORMAL_AIR_WAYBILL')   # preferência: térmica (10x15)

# Códigos que são "tente depois", não recusa (limite de chamadas, servidor, trava, token).
CODIGOS_PASSAGEIROS = (
    'error_server', 'error_rate_limit', 'error_limit', 'error_auth', 'error_database', 'error_sign',
    'logistics.error_timeout', 'logistics.error_too_many_invoke_function', 'logistics.error_network',
    'error_modification_in_progress', 'logistics.download_later', 'logistics.unknown_error',
    'order.upload_invoice_error',
)
# Trechos de mensagem que significam "já foi feito" ou "ainda processando": olhar de novo.
MENSAGENS_PASSAGEIRAS = (
    'being allocated', 'try again later', 'please download later', 'failed to get lock',
    'access key duplicated', 'has been shipped', 'already shipped', 'not ready to ship',
    # resposta do get_shipping_parameter para pedido cujo envio JÁ foi organizado — vista em
    # 28/12/2026 nessa leitura (pedidos organizados por fora na mesma hora); nunca vista no ship_order
    'not eligible for rescheduling',
)
CODIGOS_JA_FEITO = ('logistics.package_already_shipped', 'logistics.ship_order_not_ready_to_ship')


def _chamar(metodo, caminho, **kw):
    """`cliente.chamar_loja` com os erros traduzidos para os da máquina de passos."""
    try:
        return cliente.chamar_loja(metodo, caminho, **kw)
    except cliente.ShopeeNaoConfigurada:
        raise CanalNaoConfigurado() from None
    except cliente.ShopeeForaDoAr as e:
        raise CanalForaDoAr(str(e)) from None
    except cliente.ErroShopee as e:
        codigo, mensagem = str(e.codigo), str(e.mensagem)
        if (codigo in CODIGOS_PASSAGEIROS or codigo in CODIGOS_JA_FEITO
                or any(t in mensagem.lower() for t in MENSAGENS_PASSAGEIRAS)):
            raise CanalForaDoAr(f'{codigo}: {mensagem[:120]}') from None
        raise CanalRecusou(codigo, mensagem) from None


def _digitos(texto) -> str:
    return re.sub(r'\D', '', str(texto or ''))


def _quando(ts):
    try:
        return datetime.fromtimestamp(int(ts), dt_timezone.utc) if ts else None
    except (TypeError, ValueError, OSError):
        return None


def situacao(pedido: dict) -> dict:
    """Traduz um pedido do `get_order_detail` para a fase que a máquina de passos entende."""
    status = str(pedido.get('order_status') or '')
    nota = pedido.get('invoice_data') or {}
    chave = _digitos(nota.get('access_key'))
    estado_nota = str(nota.get('status') or '').lower()        # valid | pending | '' (resposta antiga)
    nota_aceita = estado_nota == 'valid' or (not estado_nota and len(chave) == 44)
    pacotes = pedido.get('package_list') or []
    logistica = str(pacotes[0].get('logistics_status') or '') if len(pacotes) == 1 else ''
    sit = {
        'situacao': status,
        'pago_em': _quando(pedido.get('pay_time')),
        'nota_informada': len(chave) == 44,
        'nota_chave': chave,
        'nota_aceita': nota_aceita,
        'pacote': str(pacotes[0].get('package_number') or '') if len(pacotes) == 1 else '',
        'logistica': logistica,
        'detalhe': '',
    }

    def outra(detalhe):
        sit.update(fase=fluxo.OUTRA, detalhe=detalhe)
        return sit

    if status == 'UNPAID':
        sit['fase'] = fluxo.NAO_PAGO
    elif status == 'CANCELLED':
        sit['fase'] = fluxo.CANCELADO
    elif status in ENVIADOS:
        sit['fase'] = fluxo.ENVIADO
    elif status == 'IN_CANCEL':
        return outra('O comprador pediu o cancelamento do pedido; esperando a Shopee decidir')
    elif status == 'RETRY_SHIP':
        return outra('O envio falhou na Shopee e precisa ser organizado de novo pelo painel')
    elif status not in ('READY_TO_SHIP', 'PROCESSED'):
        return outra(f'Situação na Shopee que o Separa não conhece: {status or "vazia"}')
    elif str(pedido.get('fulfillment_flag') or 'fulfilled_by_local_seller') != 'fulfilled_by_local_seller':
        return outra('Pedido atendido pelo Full da Shopee, não pelo galpão')
    elif pedido.get('split_up') or len(pacotes) != 1:
        return outra(f'Pedido com {len(pacotes)} pacotes na Shopee; o Separa só trata pedido de um pacote')
    elif status == 'PROCESSED':
        sit['fase'] = fluxo.ENVIO_ORGANIZADO
    elif logistica == LOGISTICA_PEDIDA:
        # o envio já foi organizado e a Shopee ainda não trocou a situação do pedido: NÃO pedir de novo
        return outra('Envio já organizado; esperando a Shopee confirmar')
    elif not nota_aceita:
        sit['fase'] = fluxo.FALTA_NOTA
        sit['detalhe'] = str(nota.get('pending_reason') or '')[:160]
    elif logistica == LOGISTICA_PRONTA:
        sit['fase'] = fluxo.PRONTO_PARA_ENVIO
    else:
        return outra(f'Pacote ainda não está pronto para o envio na Shopee ({logistica or "sem situação"})')
    return sit


def _nao_achou(exc: CanalRecusou) -> bool:
    return exc.codigo == 'error_not_found' or 'not found' in exc.mensagem.lower() or 'not exist' in exc.mensagem.lower()


def consultar(numeros) -> dict:
    """{número do pedido: situação}. Pedido que a Shopee não conhece fica de fora."""
    numeros = [n for n in dict.fromkeys(numeros) if n]
    if not numeros:
        return {}
    try:
        dados = _chamar('GET', '/api/v2/order/get_order_detail', params={
            'order_sn_list': ','.join(numeros), 'response_optional_fields': CAMPOS_DO_PEDIDO})
    except CanalRecusou as exc:
        if not _nao_achou(exc):
            raise
        if len(numeros) == 1:
            return {}
        # um número que não existe não pode derrubar a consulta dos outros: um por um
        achados = {}
        for numero in numeros:
            achados.update(consultar([numero]))
        return achados
    lista = (dados.get('response') or {}).get('order_list') or []
    return {str(p.get('order_sn')): situacao(p) for p in lista if p.get('order_sn')}


def informar_nota(numero, nota, sit):
    """Envia o arquivo XML da NF-e para o pedido."""
    xml = nota.get('xml') or b''
    if isinstance(xml, str):
        xml = xml.encode('utf-8')
    if not xml or len(xml) > XML_MAX_BYTES:
        raise CanalRecusou('xml_invalido', 'o XML da nota está vazio ou passa de 1 MB')
    if str(nota.get('modelo') or '55') != '55':
        raise CanalRecusou('modelo_invalido', 'a Shopee só aceita NF-e modelo 55')
    _chamar('POST', '/api/v2/order/upload_invoice_doc',
            formulario={'order_sn': numero, 'file_type': TIPO_ARQUIVO_XML},
            arquivos={'file': (f'{nota.get("chave") or "nfe"}.xml', xml, 'text/xml')})


def _coleta(parametros: dict) -> dict:
    """Monta o `pickup` do ship_order com o endereço de coleta da loja e um horário."""
    precisa = parametros.get('info_needed') or {}
    if 'pickup' not in precisa:
        raise CanalRecusou('sem_coleta', 'a Shopee não ofereceu coleta para este pedido; organize pelo painel da Shopee')
    campos = precisa.get('pickup') or []
    if 'tracking_number' in campos or 'tracking_no' in campos:
        raise CanalRecusou('coleta_com_rastreio', 'a transportadora pede um código de rastreio próprio; organize pelo painel')
    enderecos = (parametros.get('pickup') or {}).get('address_list') or []
    de_coleta = [e for e in enderecos if 'pickup_address' in (e.get('address_flag') or [])]
    coleta = {}
    if de_coleta:
        endereco = de_coleta[0]
        coleta['address_id'] = endereco.get('address_id')
        horarios = endereco.get('time_slot_list') or []
        if horarios:
            recomendados = [h for h in horarios if 'recommended' in (h.get('flags') or [])]
            coleta['pickup_time_id'] = str((recomendados or horarios)[0].get('pickup_time_id'))
        elif 'pickup_time_id' in campos:
            raise CanalForaDoAr('a Shopee não ofereceu horário de coleta agora')
    elif 'address_id' in campos or enderecos:
        raise CanalRecusou('sem_endereco_de_coleta', 'a loja não tem endereço marcado como de coleta na Shopee')
    return coleta


def _forma_de_envio(parametros: dict) -> dict:
    """O pedaço do ship_order que diz COMO o pedido sai, pelo que a Shopee pede em `info_needed`:
    {'pickup': {...}} = coleta (a transportadora busca no galpão) ou {'dropoff': {}} = postagem
    (a loja leva ao ponto). Nunca um palpite: o que o Separa não sabe escolher vira recusa com o
    motivo, sem chamada nenhuma.

    A loja da Ameizin posta pela Shopee Express: em 28/12/2026 a Shopee respondeu
    `info_needed: {'dropoff': []}` (nenhum dado pedido), sem endereço de coleta e sem agências.
    """
    precisa = parametros.get('info_needed') or {}
    coleta, postagem = 'pickup' in precisa, 'dropoff' in precisa
    if coleta and postagem:
        raise CanalRecusou('coleta_ou_postagem',
                           'a Shopee oferece coleta e postagem para este pedido; escolha pelo painel da Shopee')
    if postagem:
        campos = [str(c) for c in (precisa.get('dropoff') or [])]
        if campos:
            # agência, nome do remetente, rastreio próprio…: é escolha de uma pessoa
            raise CanalRecusou('postagem_com_dados',
                               f'a postagem deste pedido pede dados que o Separa não sabe escolher ({", ".join(campos)[:120]}); '
                               'organize pelo painel da Shopee')
        return {'dropoff': {}}       # o campo vai mesmo vazio: é ele que diz "postagem"
    if coleta:
        return {'pickup': _coleta(parametros)}
    oferecido = ', '.join(sorted(str(k) for k in precisa)) or 'nada'
    raise CanalRecusou('sem_forma_de_envio',
                       f'a Shopee não ofereceu coleta nem postagem para este pedido ({oferecido[:80]}); organize pelo painel')


def organizar_envio(numero, sit):
    """Organiza o envio do pedido (ship_order): coleta ou postagem, o que a Shopee pedir.
    Não tem volta: o prazo de envio começa a correr."""
    resposta = _chamar('GET', '/api/v2/logistics/get_shipping_parameter', params={'order_sn': numero})
    forma = _forma_de_envio(resposta.get('response') or {})
    _chamar('POST', '/api/v2/logistics/ship_order', corpo={'order_sn': numero, **forma})


def previa_envio(numero) -> str:
    """SÓ LEITURA: o que a Shopee pede para organizar o envio deste pedido e o que o Separa
    mandaria. Só nomes de campos — nunca endereço. Para o `manage.py marketplace_passo`."""
    resposta = _chamar('GET', '/api/v2/logistics/get_shipping_parameter', params={'order_sn': numero})
    parametros = resposta.get('response') or {}
    precisa = parametros.get('info_needed') or {}
    pede = '; '.join(f'{k}: {", ".join(str(c) for c in (v or [])) or "sem dados"}' for k, v in precisa.items()) or 'nada'
    try:
        forma = _forma_de_envio(parametros)
    except CanalRecusou as exc:
        return f'a Shopee pede [{pede[:200]}] → o Separa NÃO organizaria: {exc.mensagem}'
    modo = 'postagem' if 'dropoff' in forma else 'coleta'
    campos = ', '.join(sorted(next(iter(forma.values())))) or 'nenhum'
    return f'a Shopee pede [{pede[:200]}] → o Separa organizaria por {modo} (dados enviados: {campos})'


def rastreio(numero, sit) -> str:
    resposta = _chamar('GET', '/api/v2/logistics/get_tracking_number', params={'order_sn': numero})
    return str((resposta.get('response') or {}).get('tracking_number') or '')


def _tipo_de_etiqueta(numero) -> str:
    resposta = _chamar('POST', '/api/v2/logistics/get_shipping_document_parameter',
                       corpo={'order_list': [{'order_sn': numero}]})
    linhas = (resposta.get('response') or {}).get('result_list') or []
    linha = linhas[0] if linhas else {}
    if linha.get('fail_error'):
        raise CanalRecusou(linha.get('fail_error'), linha.get('fail_message'))
    possiveis = linha.get('selectable_shipping_document_type') or []
    for tipo in TIPOS_ETIQUETA:
        if tipo in possiveis:
            return tipo
    tipo = linha.get('suggest_shipping_document_type') or (possiveis[0] if possiveis else '')
    if not tipo:
        raise CanalRecusou('sem_tipo_de_etiqueta', 'a Shopee não ofereceu nenhum tipo de etiqueta para o pedido')
    return str(tipo)


def formato_do_arquivo(conteudo: bytes) -> str:
    inicio = bytes(conteudo[:1024]).lstrip()
    if inicio.startswith(b'PK'):
        return 'zip'            # no Brasil a térmica vem em zip: a etiqueta em ZPL (.txt) + PDF
    if inicio.startswith(b'%PDF'):
        return 'pdf'
    if b'^XA' in inicio:
        return 'zpl'
    if inicio[:1] == b'<':
        return 'html'
    return 'outro'


def etiqueta(numero, sit, rastreio_, tarefa='') -> dict:
    """Pede a geração da etiqueta e, quando fica pronta, baixa o arquivo.
    {'tarefa': id} = ainda gerando ('' = recomeçar) · {'arquivo': bytes, 'formato': str} = pronta."""
    pacote = str(sit.get('pacote') or '')
    if not pacote:
        raise CanalRecusou('sem_pacote', 'a Shopee não informou o número do pacote do pedido')
    if not tarefa:
        resposta = _chamar('POST', '/api/v2/logistics/create_shipping_document_job',
                           corpo={'shipping_document_type': _tipo_de_etiqueta(numero), 'package_list': [pacote]})
        dados = resposta.get('response') or {}
        falhas = dados.get('fail_list') or []
        if falhas:
            raise CanalRecusou(falhas[0].get('fail_error'), falhas[0].get('fail_message'))
        if not dados.get('job_id'):
            raise CanalForaDoAr('a Shopee não devolveu o número do pedido de etiqueta')
        return {'tarefa': str(dados['job_id'])}
    resposta = _chamar('POST', '/api/v2/logistics/get_shipping_document_job_status', corpo={'job_id': tarefa})
    estado = str((resposta.get('response') or {}).get('job_status') or '').upper()
    if estado in ('FAILED', 'EXPIRED'):
        return {'tarefa': ''}
    if estado != 'READY':
        return {'tarefa': tarefa}
    resposta = _chamar('POST', '/api/v2/logistics/download_shipping_document_job_filelink', corpo={'job_id': tarefa})
    link = resposta.get('file_link') or (resposta.get('response') or {}).get('file_link')
    if not link:
        raise CanalForaDoAr('a Shopee não devolveu o link da etiqueta')
    try:
        arquivo = cliente.baixar_arquivo(link)
    except cliente.ShopeeForaDoAr as e:
        raise CanalForaDoAr(str(e)) from None
    return {'arquivo': arquivo, 'formato': formato_do_arquivo(arquivo)}
