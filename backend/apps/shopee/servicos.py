"""Regra da autorização da loja na Shopee (2026-12-21).

`registrar_autorizacao` é o que a rota de retorno chama: troca o código pelos
tokens e guarda. Só a loja do ambiente (`SHOPEE_SHOP_ID`) é aceita — o endereço
de retorno é público e não pode servir para ligar outra loja ao Separa.

`renovar` / `renovar_todas` mantêm os tokens vivos (tarefa `renovar_tokens_shopee`).
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.utils import timezone

from . import cliente
from .models import LojaShopee

logger = logging.getLogger(__name__)

# Sem `expire_in` na resposta, vale o que o guia diz: 4 horas.
ACCESS_VALIDADE_PADRAO_S = 4 * 3600

# Renovação: o token de acesso vale 4 h; renova quando falta 1 h. Com o beat a cada 10 min
# sobram umas seis tentativas antes de o token vencer.
RENOVAR_FALTANDO_S = 3600
# Depois de uma RECUSA da Shopee (não de falta de rede) espera antes de insistir: recusa
# costuma ser definitiva (autorização vencida ou cancelada) e não adianta chamar a cada 10 min.
ESPERA_APOS_RECUSA_S = 3600
_CLASSE_TRAVA = 26113       # 1º número do pg_advisory_lock (26112 é o da carta automática)

# Resultados de `renovar` que contam como falha (a tarefa aparece com erro em Admin → Saúde).
FALHAS = ('recusada', 'sem_resposta', 'vencida', 'em_espera', 'nao_configurada')


class OutraLoja(Exception):
    """O retorno veio de uma loja que não é a configurada no Separa."""


def _validade(dados: dict) -> int:
    try:
        return int(dados.get('expire_in') or ACCESS_VALIDADE_PADRAO_S)
    except (TypeError, ValueError):
        return ACCESS_VALIDADE_PADRAO_S


def registrar_autorizacao(codigo: str, *, shop_id: int | None = None,
                          main_account_id: int | None = None) -> LojaShopee:
    """Troca o código do retorno pelos tokens e guarda os da loja configurada.

    Levanta OutraLoja (sem chamar a Shopee quando o `shop_id` do endereço já é
    outro) e os erros de `cliente.trocar_codigo`.
    """
    loja = cliente.loja_configurada()
    if shop_id is not None and int(shop_id) != loja:
        raise OutraLoja()

    dados = cliente.trocar_codigo(codigo, shop_id=shop_id, main_account_id=main_account_id)

    # Autorização pela conta principal: a resposta diz quais lojas entraram.
    if shop_id is None:
        lojas = {int(x) for x in (dados.get('shop_id_list') or [])}
        if loja not in lojas:
            raise OutraLoja()

    agora = timezone.now()
    # Vale sempre o par da autorização mais nova: uma renovação que esteja no meio da chamada
    # não grava por cima (ela só grava se o token de renovação ainda for o que ela enviou).
    registro, criada = LojaShopee.objects.update_or_create(
        shop_id=loja,
        defaults={
            'access_token': dados['access_token'],
            'refresh_token': dados['refresh_token'],
            'access_expira_em': agora + timedelta(seconds=_validade(dados)),
            'autorizada_em': agora,
            'renovada_em': None,
            'ultimo_erro': '', 'ultimo_erro_em': None, 'tentar_de_novo_em': None,
        },
    )
    logger.info('Shopee: loja autorizada', extra={
        'shop_id': loja, 'primeira_vez': criada, 'pela_conta_principal': shop_id is None,
    })
    return registro


def autorizada_ha_pouco(minutos: int = 10) -> LojaShopee | None:
    """A loja configurada, se foi autorizada nos últimos `minutos` — o navegador
    recarregou a página de retorno com um código que já foi usado."""
    limite = timezone.now() - timedelta(minutes=minutos)
    return LojaShopee.objects.filter(shop_id=cliente.loja_configurada(), autorizada_em__gte=limite).first()


# ---------------------------------------------------------------------------
# Renovação dos tokens
# ---------------------------------------------------------------------------

def renovacao_ligada() -> bool:
    return bool(settings.SHOPEE_RENOVAR_TOKENS)


def _sem_segredo(texto: str, *segredos: str) -> str:
    """Tira do texto qualquer token que a Shopee tenha repetido na mensagem de erro."""
    for s in segredos:
        if s:
            texto = texto.replace(s, '…')
    return texto[:500]


def _anotar_erro(loja_id: int, token_enviado: str, erro: str, *, esperar: bool, agora) -> None:
    """Guarda o erro sem tocar nos tokens — a próxima passada tenta com os mesmos. Só anota
    se a linha ainda tem o token que foi enviado (uma autorização nova no meio limpa o erro)."""
    LojaShopee.objects.filter(pk=loja_id, refresh_token=token_enviado).update(
        ultimo_erro=erro, ultimo_erro_em=agora,
        tentar_de_novo_em=(agora + timedelta(seconds=ESPERA_APOS_RECUSA_S)) if esperar else None,
        atualizado_em=agora)


def renovar(loja_id: int, *, forcar: bool = False) -> dict:
    """Renova os tokens de uma loja, se estiver na hora. Devolve `{'shop_id', 'resultado',
    'erro'?}`; `resultado`:

    - `em_dia`      ainda falta mais de 1 h para o token de acesso vencer (nada chamado)
    - `renovada`    par novo guardado
    - `ocupada`     outra passada está renovando esta loja agora
    - `descartada`  a loja foi autorizada de novo enquanto a Shopee respondia: vale o par da
                    autorização, a resposta daqui foi jogada fora
    - `outra_loja`  a linha não é da loja configurada no ambiente (nada chamado)
    - falhas (`FALHAS`): `recusada` (a Shopee respondeu com erro), `sem_resposta` (rede),
      `vencida` (o token de renovação passou dos 30 dias: a loja precisa autorizar de novo),
      `em_espera` (recusada há pouco; ainda não é hora de insistir), `nao_configurada`

    Falha nunca mexe nos tokens guardados: a passada seguinte tenta com os mesmos (pela FAQ da
    Shopee o token de renovação já usado continua valendo por 4 h e devolve o mesmo par novo).
    `forcar` pula o "ainda está em dia" e a espera depois da recusa.
    """
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_lock(%s, %s)', [_CLASSE_TRAVA, loja_id])
        if not cur.fetchone()[0]:
            return {'loja': loja_id, 'resultado': 'ocupada'}
    try:
        # relida DEPOIS da trava: a passada que acabou de soltar pode ter renovado
        loja = LojaShopee.objects.filter(pk=loja_id).first()
        if loja is None:
            return {'loja': loja_id, 'resultado': 'inexistente'}
        saida = {'shop_id': loja.shop_id}
        if not cliente.configurada():
            return {**saida, 'resultado': 'nao_configurada',
                    'erro': 'faltam os dados do aplicativo da Shopee no ambiente'}
        if loja.shop_id != cliente.loja_configurada():
            return {**saida, 'resultado': 'outra_loja'}

        agora = timezone.now()
        if not forcar and (loja.access_expira_em - agora).total_seconds() > RENOVAR_FALTANDO_S:
            return {**saida, 'resultado': 'em_dia'}
        if agora >= loja.refresh_expira_em:
            erro = ('o token de renovação venceu em '
                    f'{timezone.localtime(loja.refresh_expira_em):%d/%m/%Y %H:%M} — a loja precisa autorizar de novo')
            if loja.ultimo_erro != erro:
                _anotar_erro(loja.pk, loja.refresh_token, erro, esperar=False, agora=agora)
            return {**saida, 'resultado': 'vencida', 'erro': erro}
        if not forcar and loja.tentar_de_novo_em and agora < loja.tentar_de_novo_em:
            return {**saida, 'resultado': 'em_espera', 'erro': loja.ultimo_erro}

        enviado = loja.refresh_token
        try:
            dados = cliente.renovar_tokens(enviado, loja.shop_id)
            if dados.get('shop_id') not in (None, '') and int(dados['shop_id']) != loja.shop_id:
                raise cliente.ErroShopee('loja_diferente', 'a resposta veio de outra loja')
        except cliente.ShopeeForaDoAr as e:
            erro = f'sem resposta da Shopee ({e})'
            _anotar_erro(loja.pk, enviado, erro, esperar=False, agora=agora)
            logger.warning('Shopee: renovação sem resposta', extra={'shop_id': loja.shop_id, 'motivo': str(e)})
            return {**saida, 'resultado': 'sem_resposta', 'erro': erro}
        except cliente.ErroShopee as e:
            erro = _sem_segredo(f'{e.codigo}: {e.mensagem}', enviado, loja.access_token)
            _anotar_erro(loja.pk, enviado, erro, esperar=True, agora=agora)
            logger.error('Shopee: renovação recusada', extra={'shop_id': loja.shop_id, 'erro_shopee': erro})
            return {**saida, 'resultado': 'recusada', 'erro': erro}

        # Nada que possa falhar entre a resposta e o UPDATE. Só grava se o token de renovação
        # ainda é o que foi enviado: se a loja autorizou de novo no meio, vale o par de lá.
        agora = timezone.now()
        gravadas = LojaShopee.objects.filter(pk=loja.pk, refresh_token=enviado).update(
            access_token=dados['access_token'], refresh_token=dados['refresh_token'],
            access_expira_em=agora + timedelta(seconds=_validade(dados)),
            renovada_em=agora, ultimo_erro='', ultimo_erro_em=None, tentar_de_novo_em=None,
            atualizado_em=agora)
        if not gravadas:
            logger.warning('Shopee: renovação descartada — a loja foi autorizada de novo no meio',
                           extra={'shop_id': loja.shop_id})
            return {**saida, 'resultado': 'descartada'}
        logger.info('Shopee: tokens renovados', extra={'shop_id': loja.shop_id})
        return {**saida, 'resultado': 'renovada'}
    finally:
        with connection.cursor() as cur:
            cur.execute('SELECT pg_advisory_unlock(%s, %s)', [_CLASSE_TRAVA, loja_id])


def renovar_todas(*, forcar: bool = False) -> dict:
    """Uma passada da renovação. Devolve `{'ligada', 'lojas': [...], 'falhas': n}` — sem
    nenhum token (o resultado da tarefa fica guardado e aparece em Admin → Saúde)."""
    if not renovacao_ligada():
        return {'ligada': False}
    lojas = [renovar(pk, forcar=forcar) for pk in LojaShopee.objects.order_by('pk').values_list('pk', flat=True)]
    return {'ligada': True, 'lojas': lojas, 'falhas': sum(1 for x in lojas if x['resultado'] in FALHAS)}
