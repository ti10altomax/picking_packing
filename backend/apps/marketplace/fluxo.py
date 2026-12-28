"""A máquina de passos do envio pelo marketplace (2026-12-23).

Cada nota do e-commerce que espera a etiqueta tem uma linha em `EnvioMarketplace`. A tarefa
`avancar_envios` chama `avancar_todos` de tempos em tempos; para cada nota ela:

  1. OLHA o pedido no marketplace (uma consulta para até `LOTE` pedidos);
  2. decide o próximo passo pelo que o marketplace mostra — nunca pelo que o Separa acha que
     fez. Passo que já aparece feito (por alguém no painel ou pelo próprio Separa) não é
     repetido;
  3. faz NO MÁXIMO UM passo que mexe no pedido por passada e volta a olhar na seguinte.

Os passos, na ordem: informar a nota → organizar o envio (coleta ou postagem) → pegar o código de
rastreio → baixar a etiqueta → liberar a nota para a conferência (`servicos.liberar`).

Travas, de fora para dentro:
  - `settings.MARKETPLACE_ACOES` (ambiente): desligado = nada daqui fala com o marketplace;
  - `Empresa.entrada_marketplace`: sem ela não existe linha para andar;
  - uma chave por passo em Configurações (`marketplace_enviar_nota`, `_organizar_envio`,
    `_baixar_etiqueta`), todas desligadas por padrão. Com o passo desligado o Separa só espera
    alguém fazer no painel — e segue sozinho quando vê que foi feito.

O que é de cada marketplace fica no módulo dele (`servicos.INTEGRACOES`), com este contrato:
  LOTE                                   quantos pedidos cabem numa consulta
  consultar(numeros) -> {numero: sit}    sit = {'fase', 'situacao', 'pago_em', 'nota_informada',
                                                'nota_chave', 'detalhe', ...}; pedido que não
                                         existe fica fora
  informar_nota(numero, nota, sit)       nota = apps.senior.sde.dados_da_nota + 'xml' (bytes)
  organizar_envio(numero, sit)
  rastreio(numero, sit) -> str           '' = ainda não saiu
  etiqueta(numero, sit, rastreio, tarefa) -> {'arquivo': bytes, 'formato': str}   pronta
                                           | {'tarefa': str}   ainda sendo gerada (guardar e
                                             devolver na próxima chamada; '' = começar de novo)
Erros: apps.marketplace.erros (CanalNaoConfigurado, CanalForaDoAr, CanalRecusou).
"""
import logging
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from importlib import import_module
from types import SimpleNamespace

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.core.models import Configuracao
from apps.pedidos.models import Pedido, PedidoLog

from . import servicos
from .erros import CanalForaDoAr, CanalNaoConfigurado, CanalRecusou
from .models import EnvioMarketplace

logger = logging.getLogger(__name__)

E = EnvioMarketplace.Etapa
P = EnvioMarketplace.Parada

# Fases neutras do pedido no marketplace (o módulo de cada um traduz a situação de lá)
NAO_PAGO = 'nao_pago'
FALTA_NOTA = 'falta_nota'                 # pago; o marketplace espera a nota fiscal
PRONTO_PARA_ENVIO = 'pronto_para_envio'   # nota informada; falta organizar o envio
ENVIO_ORGANIZADO = 'envio_organizado'     # coleta pedida ou postagem registrada; etiqueta disponível
ENVIADO = 'enviado'                       # já saiu (coletado, a caminho, entregue, devolvendo)
CANCELADO = 'cancelado'
OUTRA = 'outra'                           # situação que o Separa não conhece: só espera

LIMITE_POR_PASSADA = 150
# A nota só anda enquanto o documento está esperando no Pátio.
STATUS_QUE_ESPERAM = (Pedido.Status.PENDENTE, Pedido.Status.SELECIONADO, Pedido.Status.ATRIBUIDO)
# Paradas que a tarefa volta a olhar sozinha (as outras são finais ou esperam uma pessoa).
PARADAS_QUE_VOLTAM = (P.NENHUMA, P.NAO_ENCONTRADO)

ESPERA_CURTA = timedelta(minutes=2)       # depois de um passo feito: olhar de novo logo
ESPERA_RASTREIO = timedelta(minutes=5)    # a Shopee pede 5 minutos entre as consultas do rastreio
# A Shopee pede para só enviar a nota 5 minutos depois de emitida (a validação da SEFAZ chega lá
# com atraso); vale para qualquer marketplace.
NOTA_IDADE_MINIMA = timedelta(minutes=5)
ESPERA_NORMAL = timedelta(minutes=5)      # esperando alguém / o marketplace
ESPERA_LONGA = timedelta(minutes=30)      # pedido não pago, pedido não encontrado
# Passo feito pelo Separa que o marketplace não mostra como feito depois deste tempo: para e
# chama uma pessoa (não manda de novo sozinho).
CONFIRMAR_EM = timedelta(minutes=30)
TENTATIVAS_MAX = 6                        # falhas seguidas no mesmo passo antes de parar
FAIXA_PADRAO = (time(7, 0), time(15, 0))
# Esperas do passo "organizar o envio" que dependem da CONFIGURAÇÃO (horário e minutos depois do
# pagamento). São as únicas longas (até a segunda-feira seguinte), e por isso as únicas que
# `reagendar_pela_configuracao` revê quando a configuração muda.
DETALHE_PRAZO = 'Esperando o prazo depois do pagamento para organizar o envio'
DETALHE_FORA_DO_HORARIO = 'Fora do horário de organizar envio; fica para a próxima janela'
DETALHE_CONFIGURACAO_MUDOU = 'A configuração de organizar envio mudou; vai ser olhado de novo na próxima passada'


def _sim(chave) -> bool:
    return (Configuracao.obter(chave) or '').strip().lower() == 'sim'


def _faixa(texto):
    try:
        ini, fim = (texto or '').replace(' ', '').split('-')
        ini, fim = time.fromisoformat(ini), time.fromisoformat(fim)
        return (ini, fim) if ini < fim else FAIXA_PADRAO
    except ValueError:
        return FAIXA_PADRAO


def configuracao():
    C = Configuracao.Chave
    try:
        espera = max(int(Configuracao.obter(C.MARKETPLACE_ENVIO_ESPERA_MIN)), 0)
    except (TypeError, ValueError):
        espera = 60
    return SimpleNamespace(
        enviar_nota=_sim(C.MARKETPLACE_ENVIAR_NOTA),
        organizar_envio=_sim(C.MARKETPLACE_ORGANIZAR_ENVIO),
        baixar_etiqueta=_sim(C.MARKETPLACE_BAIXAR_ETIQUETA),
        faixa=_faixa(Configuracao.obter(C.MARKETPLACE_ENVIO_HORAS)),
        espera=timedelta(minutes=espera),
    )


def proxima_janela(agora, faixa):
    """`agora` se está dentro do horário de organizar envio (segunda a sexta, entre as horas da
    faixa, no fuso do Separa); senão o começo da próxima janela. Feriado não entra."""
    local = timezone.localtime(agora)
    ini, fim = faixa
    if local.weekday() < 5 and ini <= local.time() < fim:
        return agora
    dia = local.date()
    if local.weekday() >= 5 or local.time() >= fim:
        dia += timedelta(days=1)
    while dia.weekday() >= 5:
        dia += timedelta(days=1)
    return timezone.make_aware(datetime.combine(dia, ini), timezone.get_current_timezone())


# --- pequenos ajudantes que só mexem no objeto em memória (quem salva é `avancar_um`) ---

def _esperar(envio, etapa, detalhe, quando):
    if envio.etapa != etapa:
        envio.tentativas = 0      # mudou de etapa = andou; esperar na mesma etapa NÃO zera (senão
                                  # uma etiqueta que falha toda vez ficaria presa para sempre, sem parada)
    envio.etapa = etapa
    envio.parada = P.NENHUMA
    envio.detalhe = detalhe[:255]
    envio.proxima_tentativa_em = quando
    return 'esperando'


def _parar(envio, pedido, parada, detalhe='', voltar_em=None):
    mudou = envio.parada != parada
    envio.parada = parada
    envio.detalhe = (detalhe or P(parada).label)[:255]
    envio.proxima_tentativa_em = voltar_em
    if mudou:
        PedidoLog.objects.create(
            pedido=pedido, usuario=None, acao='marketplace_parada',
            payload={'canal': envio.canal, 'pedido_marketplace': envio.numero_pedido,
                     'parada': parada, 'detalhe': envio.detalhe})
    return 'parada'


def _falhou(envio, pedido, agora, o_que, erro, espera=ESPERA_NORMAL):
    """Falha que pode passar sozinha (rede, Senior fora). Depois de TENTATIVAS_MAX seguidas, para."""
    envio.tentativas += 1
    envio.ultimo_erro = f'{o_que}: {erro}'[:500]
    envio.ultimo_erro_em = agora
    if envio.tentativas >= TENTATIVAS_MAX:
        return _parar(envio, pedido, P.RECUSADO, f'{o_que}: {envio.tentativas} tentativas sem conseguir ({erro})')
    envio.parada = P.NENHUMA
    envio.detalhe = f'{o_que}: não deu agora, tento de novo'[:255]
    envio.proxima_tentativa_em = agora + espera
    return 'falha'


def _recusado(envio, pedido, agora, o_que, exc):
    envio.tentativas += 1
    envio.ultimo_erro = f'{o_que}: {exc}'[:500]
    envio.ultimo_erro_em = agora
    return _parar(envio, pedido, P.RECUSADO, f'{o_que}: {exc}')


def _feito(envio, pedido, acao, **payload):
    envio.tentativas = 0
    PedidoLog.objects.create(
        pedido=pedido, usuario=None, acao=acao,
        payload={'canal': envio.canal, 'pedido_marketplace': envio.numero_pedido, **payload})


def _outra_nota_do_mesmo_pedido(envio):
    """Outra nota viva no Separa apontando para o mesmo pedido do marketplace (nota reemitida)."""
    return (EnvioMarketplace.objects
            .filter(canal=envio.canal, numero_pedido=envio.numero_pedido)
            .exclude(pk=envio.pk)
            .exclude(pedido__status__in=(Pedido.Status.CANCELADO, Pedido.Status.DEVOLUCAO))
            .values_list('pedido__numero_externo', flat=True).first())


def _so_digitos(texto) -> str:
    return ''.join(c for c in str(texto or '') if c.isdigit())


# --- os passos ---

def _passo_nota(envio, pedido, sit, modulo, cfg, agora):
    """O marketplace espera a nota fiscal."""
    if envio.nota_informada_em and envio.nota_por == 'separa':
        # o Separa já informou e o marketplace ainda não mostra: espera, não manda de novo
        if agora - envio.nota_informada_em > CONFIRMAR_EM:
            return _parar(envio, pedido, P.RECUSADO,
                          'A nota foi informada pelo Separa, mas o marketplace não mostra a nota no pedido')
        return _esperar(envio, E.NOTA, 'Nota informada; esperando o marketplace confirmar', agora + ESPERA_CURTA)
    if not cfg.enviar_nota:
        return _esperar(envio, E.NOTA, 'Esperando a nota ser informada no marketplace', agora + ESPERA_NORMAL)
    outra = _outra_nota_do_mesmo_pedido(envio)
    if outra:
        return _parar(envio, pedido, P.OUTRA_NOTA, f'Há outra nota no Separa para o mesmo pedido (NF {outra})')
    if len(_so_digitos(pedido.nf_chave)) != 44:
        return _esperar(envio, E.NOTA, 'Esperando a chave da nota chegar do Senior', agora + ESPERA_NORMAL)

    from apps.senior import sde
    try:
        xml = sde.xml_do_documento(pedido)
        dados = sde.dados_da_nota(xml)
    except sde.SdeNaoConfigurado:
        return _parar(envio, pedido, P.SEM_XML, 'O web service do XML da nota não está configurado no Separa')
    except sde.SdeForaDoAr as exc:
        return _falhou(envio, pedido, agora, 'Baixar o XML da nota', f'sem resposta do Senior ({exc})')
    except sde.ErroSde as exc:
        return _falhou(envio, pedido, agora, 'Baixar o XML da nota', f'o Senior respondeu {exc.codigo}', ESPERA_LONGA)
    if (dados['chave'] != _so_digitos(pedido.nf_chave) or not dados['numero'] or dados['valor_total'] is None
            or dados['emissao'] is None or str(int(dados['numero'])) != str(int(pedido.numero_externo))):
        return _parar(envio, pedido, P.SEM_XML, 'O XML baixado não é o desta nota (chave ou número diferentes) ou veio incompleto')
    if agora < dados['emissao'] + NOTA_IDADE_MINIMA:
        return _esperar(envio, E.NOTA, 'Nota recém-emitida; esperando 5 minutos para enviar ao marketplace',
                        dados['emissao'] + NOTA_IDADE_MINIMA)

    try:
        modulo.informar_nota(envio.numero_pedido, {**dados, 'xml': xml}, sit)
    except CanalNaoConfigurado:
        raise
    except CanalForaDoAr as exc:
        return _falhou(envio, pedido, agora, 'Informar a nota', f'sem resposta do marketplace ({exc})')
    except CanalRecusou as exc:
        return _recusado(envio, pedido, agora, 'O marketplace recusou a nota', exc)
    envio.nota_informada_em = agora
    envio.nota_por = 'separa'
    _feito(envio, pedido, 'marketplace_nota_informada', por='separa')
    return _esperar(envio, E.ENVIO, 'Nota informada no marketplace', agora + ESPERA_CURTA) and 'nota_informada'


def _passo_envio(envio, pedido, sit, modulo, cfg, agora):
    """Nota informada; falta organizar o envio (coleta ou postagem, o que o marketplace pedir).
    NÃO TEM VOLTA."""
    if envio.envio_organizado_em and envio.envio_por == 'separa':
        if agora - envio.envio_organizado_em > CONFIRMAR_EM:
            return _parar(envio, pedido, P.RECUSADO,
                          'O envio foi organizado pelo Separa, mas o marketplace não mostra o pedido como organizado')
        return _esperar(envio, E.ENVIO, 'Envio organizado; esperando o marketplace confirmar', agora + ESPERA_CURTA)
    if not cfg.organizar_envio:
        return _esperar(envio, E.ENVIO, 'Esperando o envio ser organizado no marketplace', agora + ESPERA_NORMAL)
    # o comprador ainda pode cancelar logo depois de pagar: espera antes de organizar o envio
    base = envio.pago_em or envio.criado_em or agora
    if agora < base + cfg.espera:
        return _esperar(envio, E.ENVIO, DETALHE_PRAZO, base + cfg.espera)
    janela = proxima_janela(agora, cfg.faixa)
    if janela > agora:
        return _esperar(envio, E.ENVIO, DETALHE_FORA_DO_HORARIO, janela)
    outra = _outra_nota_do_mesmo_pedido(envio)
    if outra:
        return _parar(envio, pedido, P.OUTRA_NOTA, f'Há outra nota no Separa para o mesmo pedido (NF {outra})')
    try:
        modulo.organizar_envio(envio.numero_pedido, sit)
    except CanalNaoConfigurado:
        raise
    except CanalForaDoAr as exc:
        # não se sabe se chegou: olha de novo com calma antes de qualquer outra tentativa
        return _falhou(envio, pedido, agora, 'Organizar o envio', f'sem resposta do marketplace ({exc})', timedelta(minutes=10))
    except CanalRecusou as exc:
        return _recusado(envio, pedido, agora, 'O marketplace recusou organizar o envio', exc)
    envio.envio_organizado_em = agora
    envio.envio_por = 'separa'
    _feito(envio, pedido, 'marketplace_envio_organizado', por='separa')
    return _esperar(envio, E.RASTREIO, 'Envio organizado no marketplace', agora + ESPERA_CURTA) and 'envio_organizado'


def _passo_etiqueta(envio, pedido, sit, modulo, cfg, agora):
    """Envio organizado: pega o rastreio e baixa a etiqueta. Devolve 'liberar' quando guardou."""
    if not envio.rastreio:
        try:
            envio.rastreio = (modulo.rastreio(envio.numero_pedido, sit) or '')[:60]
        except CanalNaoConfigurado:
            raise
        except CanalForaDoAr as exc:
            return _falhou(envio, pedido, agora, 'Pegar o código de rastreio', f'sem resposta do marketplace ({exc})')
        except CanalRecusou as exc:
            return _falhou(envio, pedido, agora, 'Pegar o código de rastreio', exc)
        if not envio.rastreio:
            return _esperar(envio, E.RASTREIO, 'Esperando o marketplace gerar o código de rastreio', agora + ESPERA_RASTREIO)
    if not cfg.baixar_etiqueta:
        return _esperar(envio, E.ETIQUETA, 'Pronto para baixar a etiqueta (o Separa ainda não está ligado para baixar)',
                        agora + ESPERA_NORMAL)
    tinha_tarefa = bool(envio.etiqueta_tarefa)
    try:
        resultado = modulo.etiqueta(envio.numero_pedido, sit, envio.rastreio, envio.etiqueta_tarefa) or {}
    except CanalNaoConfigurado:
        raise
    except CanalForaDoAr as exc:
        return _falhou(envio, pedido, agora, 'Baixar a etiqueta', f'sem resposta do marketplace ({exc})')
    except CanalRecusou as exc:
        envio.etiqueta_tarefa = ''
        return _recusado(envio, pedido, agora, 'O marketplace recusou gerar a etiqueta', exc)
    if 'arquivo' not in resultado:
        envio.etiqueta_tarefa = str(resultado.get('tarefa') or '')[:80]
        if tinha_tarefa and not envio.etiqueta_tarefa:
            # a geração falhou ou venceu lá: conta como falha e começa de novo na próxima
            return _falhou(envio, pedido, agora, 'Baixar a etiqueta', 'a geração da etiqueta falhou no marketplace')
        return _esperar(envio, E.ETIQUETA, 'Etiqueta sendo gerada no marketplace', agora + ESPERA_CURTA)
    conteudo, formato = resultado.get('arquivo'), resultado.get('formato')
    if not conteudo:
        return _falhou(envio, pedido, agora, 'Baixar a etiqueta', 'o marketplace devolveu a etiqueta vazia')
    envio.etiqueta = bytes(conteudo)
    envio.etiqueta_formato = (formato or '')[:10]
    envio.etiqueta_baixada_em = agora
    envio.etapa = E.ETIQUETA
    envio.tentativas = 0
    return 'liberar'


def _decidir(envio, pedido, sit, modulo, cfg, agora):
    envio.consultado_em = agora
    if sit is None:
        envio.situacao_la = ''
        return _parar(envio, pedido, P.NAO_ENCONTRADO, voltar_em=agora + ESPERA_LONGA)
    envio.situacao_la = str(sit.get('situacao') or '')[:40]
    envio.canal_confirmado = True
    if sit.get('pago_em') and not envio.pago_em:
        envio.pago_em = sit['pago_em']
    fase = sit.get('fase') or OUTRA

    if fase == CANCELADO:
        return _parar(envio, pedido, P.CANCELADO)
    if fase == ENVIADO:
        return _parar(envio, pedido, P.ENVIADO_FORA)
    if fase == NAO_PAGO:
        return _esperar(envio, E.IDENTIFICAR, 'Pedido ainda não pago no marketplace', agora + ESPERA_LONGA)
    if fase == OUTRA:
        return _esperar(envio, E.IDENTIFICAR,
                        str(sit.get('detalhe') or f'Situação no marketplace: {envio.situacao_la or "desconhecida"}'),
                        agora + ESPERA_NORMAL)

    # a nota que está no pedido tem que ser ESTA
    chave_la, chave_aqui = _so_digitos(sit.get('nota_chave')), _so_digitos(pedido.nf_chave)
    if sit.get('nota_informada'):
        if len(chave_la) == 44 and len(chave_aqui) == 44 and chave_la != chave_aqui:
            return _parar(envio, pedido, P.OUTRA_NOTA)
        if not envio.nota_informada_em:
            envio.nota_informada_em = agora
            envio.nota_por = 'fora'
            _feito(envio, pedido, 'marketplace_nota_informada', por='fora')
    elif fase == FALTA_NOTA:
        return _passo_nota(envio, pedido, sit, modulo, cfg, agora)
    elif fase == PRONTO_PARA_ENVIO:
        # o marketplace diz que dá para organizar o envio, mas o pedido não mostra a chave da nota
        # (ele dispensou a nota?). Organizar o envio não tem volta: aqui é uma pessoa que decide.
        return _parar(envio, pedido, P.RECUSADO,
                      'O marketplace liberou o envio sem mostrar a nota no pedido — conferir no painel')

    if fase == FALTA_NOTA:
        # a nota já aparece no pedido e o marketplace ainda não a aceitou (validando ou recusada)
        motivo = str(sit.get('detalhe') or '')
        if (envio.nota_por == 'separa' and envio.nota_informada_em
                and agora - envio.nota_informada_em > CONFIRMAR_EM):
            return _parar(envio, pedido, P.RECUSADO,
                          'A nota enviada pelo Separa ainda não foi aceita pelo marketplace' + (f': {motivo}' if motivo else ''))
        return _esperar(envio, E.ENVIO, 'Nota informada; o marketplace ainda está validando' + (f': {motivo}' if motivo else ''),
                        agora + ESPERA_NORMAL)
    if fase == PRONTO_PARA_ENVIO:
        return _passo_envio(envio, pedido, sit, modulo, cfg, agora)
    if fase == ENVIO_ORGANIZADO:
        if not envio.envio_organizado_em:
            envio.envio_organizado_em = agora
            envio.envio_por = 'fora'
            _feito(envio, pedido, 'marketplace_envio_organizado', por='fora')
        return _passo_etiqueta(envio, pedido, sit, modulo, cfg, agora)
    return _esperar(envio, E.IDENTIFICAR, f'Situação no marketplace: {envio.situacao_la}', agora + ESPERA_NORMAL)


CAMPOS = ['canal_confirmado', 'etapa', 'parada', 'detalhe', 'situacao_la', 'consultado_em', 'pago_em',
          'nota_informada_em', 'nota_por', 'envio_organizado_em', 'envio_por', 'rastreio',
          'etiqueta_tarefa', 'etiqueta', 'etiqueta_formato', 'etiqueta_baixada_em',
          'tentativas', 'ultimo_erro', 'ultimo_erro_em', 'proxima_tentativa_em', 'atualizado_em']


def avancar_um(envio_id, sit, modulo, cfg=None, agora=None, mesmo_parada=False) -> str:
    """Anda UMA nota com o que o marketplace acabou de dizer dela (`sit`; None = não existe lá).
    Devolve o que aconteceu: esperando | parada | falha | nota_informada | envio_organizado |
    liberada | pulada. `mesmo_parada`: anda também a nota parada (comando de uma nota só)."""
    cfg = cfg or configuracao()
    agora = agora or timezone.now()
    with transaction.atomic():
        envio = (EnvioMarketplace.objects.select_for_update(skip_locked=True)
                 .filter(pk=envio_id).first())
        if envio is None:
            return 'pulada'            # outra passada está com ela
        pedido = Pedido.objects.get(pk=envio.pedido_id)
        if not pedido.aguardando_etiqueta or pedido.status not in STATUS_QUE_ESPERAM:
            return 'pulada'
        if envio.parada not in PARADAS_QUE_VOLTAM and not mesmo_parada:
            return 'pulada'
        resultado = _decidir(envio, pedido, sit, modulo, cfg, agora)
        envio.save(update_fields=CAMPOS)
        if resultado == 'liberar':
            servicos.liberar(envio)
            resultado = 'liberada'
    return resultado


def reagendar_pela_configuracao(cfg=None, agora=None) -> int:
    """Nota que espera a janela de horário ou o prazo depois do pagamento foi agendada com a
    configuração DAQUELA hora; se o horário é ampliado, o prazo diminui ou o passo é desligado, o
    agendamento guardado fica velho (28/12/2026: horário mudado de 15:00 para 17:00 e duas notas
    continuaram "para amanhã às 07:00"). Aqui, a cada passada, o agendamento dessas notas é
    refeito com a configuração de agora — e só é mexido quando fica MAIS CEDO (mais tarde não
    precisa: na hora guardada o passo confere de novo e reagenda). Só o banco do Separa; quem
    consulta o marketplace e decide continua sendo `avancar_um`. Devolve quantas foram mexidas."""
    cfg = cfg or configuracao()
    agora = agora or timezone.now()
    linhas = list(
        EnvioMarketplace.objects
        .filter(pedido__aguardando_etiqueta=True, pedido__status__in=STATUS_QUE_ESPERAM,
                etapa=E.ENVIO, parada=P.NENHUMA, envio_organizado_em__isnull=True, liberada_em__isnull=True,
                detalhe__in=(DETALHE_PRAZO, DETALHE_FORA_DO_HORARIO), proxima_tentativa_em__gt=agora)
        .values_list('id', 'pago_em', 'criado_em', 'proxima_tentativa_em')
    )
    mexidas = 0
    for envio_id, pago_em, criado_em, marcado in linhas:
        if cfg.organizar_envio:
            quando = proxima_janela(max(agora, (pago_em or criado_em or agora) + cfg.espera), cfg.faixa)
        else:
            quando = agora          # passo desligado: volta à espera curta de "alguém organizar"
        if quando >= marcado:
            continue
        campos = {'proxima_tentativa_em': quando, 'atualizado_em': agora}
        if quando <= agora:
            campos['detalhe'] = DETALHE_CONFIGURACAO_MUDOU
        # só se ninguém mexeu na linha enquanto isso (uma passada, o "Tentar de novo")
        mexidas += (EnvioMarketplace.objects
                    .filter(pk=envio_id, proxima_tentativa_em=marcado, etapa=E.ENVIO, parada=P.NENHUMA,
                            envio_organizado_em__isnull=True, liberada_em__isnull=True)
                    .update(**campos))
    return mexidas


def pendentes(agora, limite=LIMITE_POR_PASSADA):
    return list(
        EnvioMarketplace.objects
        .filter(pedido__aguardando_etiqueta=True, pedido__status__in=STATUS_QUE_ESPERAM,
                canal__in=list(servicos.INTEGRACOES), parada__in=PARADAS_QUE_VOLTAM)
        .exclude(numero_pedido='')
        .filter(Q(proxima_tentativa_em__isnull=True) | Q(proxima_tentativa_em__lte=agora))
        .order_by(F('proxima_tentativa_em').asc(nulls_first=True), 'id')
        .values_list('id', 'canal', 'numero_pedido')[:limite]
    )


def avancar_todos(limite=LIMITE_POR_PASSADA) -> dict:
    """Uma passada da tarefa. `falhas` > 0 faz a execução aparecer com erro em Admin → Saúde."""
    resultado = {'entradas_completadas': servicos.completar_entradas()}
    if not settings.MARKETPLACE_ACOES:
        resultado['desligado'] = True      # este ambiente não fala com marketplace
        return resultado
    cfg = configuracao()
    agora = timezone.now()
    try:
        reagendadas = reagendar_pela_configuracao(cfg, agora)
        if reagendadas:
            resultado['reagendadas'] = reagendadas
            logger.info('marketplace: agendamento refeito pela configuração', extra={'notas': reagendadas})
    except Exception:       # nunca derruba a passada: as notas só continuam com o horário antigo
        logger.exception('marketplace: erro ao refazer o agendamento pela configuração')
    por_canal = defaultdict(list)
    for envio_id, canal, numero in pendentes(agora, limite):
        por_canal[canal].append((envio_id, numero))
    contagem, falhas, motivos = Counter(), 0, []
    for canal, linhas in por_canal.items():
        modulo = import_module(servicos.INTEGRACOES[canal])
        lote = max(int(getattr(modulo, 'LOTE', 1)), 1)
        for i in range(0, len(linhas), lote):
            parte = linhas[i:i + lote]
            try:
                situacoes = modulo.consultar([numero for _, numero in parte])
                for envio_id, numero in parte:
                    try:
                        contagem[avancar_um(envio_id, situacoes.get(numero), modulo, cfg)] += 1
                    except (CanalNaoConfigurado, CanalForaDoAr):
                        raise
                    except Exception:
                        falhas += 1
                        logger.exception('marketplace: erro ao andar um envio', extra={'envio': envio_id, 'canal': canal})
            except CanalNaoConfigurado:
                falhas += 1
                motivos.append(f'{canal}: não configurado ou loja sem autorização')
                break
            except CanalForaDoAr as exc:
                falhas += 1
                motivos.append(f'{canal}: sem resposta ({exc})')
                break
            except CanalRecusou as exc:
                falhas += 1
                motivos.append(f'{canal}: consulta recusada ({exc.codigo})')
                break
    resultado.update(contagem)
    resultado['falhas'] = falhas
    if motivos:
        resultado['motivos'] = motivos
    return resultado
