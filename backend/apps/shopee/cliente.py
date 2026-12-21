"""Chamadas à Open API da Shopee (2026-12-21). Por enquanto só as duas da
autorização: trocar o código pelos primeiros tokens (rota de retorno) e renovar
os tokens (tarefa periódica).

Assinatura das chamadas públicas (guia "Authorization and Authentication"):
HMAC-SHA256 de `partner_id + caminho + timestamp`, chave = partner key, em
hexadecimal minúsculo. O timestamp vale 5 minutos.

Nada daqui loga código, token, chave ou a URL assinada.
"""
import hashlib
import hmac
import time

import requests
from django.conf import settings

CAMINHO_TOKEN = '/api/v2/auth/token/get'
CAMINHO_RENOVAR = '/api/v2/auth/access_token/get'
TIMEOUT_S = 15


class ShopeeNaoConfigurada(Exception):
    """Falta partner id, partner key ou a loja no ambiente."""


class ErroShopee(Exception):
    """A Shopee respondeu com erro (`error` preenchido ou resposta sem tokens)."""

    def __init__(self, codigo, mensagem=''):
        self.codigo = codigo or 'erro'
        self.mensagem = mensagem or ''
        super().__init__(f'{self.codigo}: {self.mensagem}')


class ShopeeForaDoAr(Exception):
    """Não deu para falar com a Shopee (rede, tempo esgotado, resposta ilegível)."""


def configurada() -> bool:
    return bool(settings.SHOPEE_PARTNER_ID and settings.SHOPEE_PARTNER_KEY and settings.SHOPEE_SHOP_ID)


def loja_configurada() -> int:
    return int(settings.SHOPEE_SHOP_ID)


def assinatura(caminho: str, timestamp: int) -> str:
    base = f'{int(settings.SHOPEE_PARTNER_ID)}{caminho}{timestamp}'
    return hmac.new(settings.SHOPEE_PARTNER_KEY.encode(), base.encode(), hashlib.sha256).hexdigest()


def trocar_codigo(codigo: str, *, shop_id: int | None = None, main_account_id: int | None = None) -> dict:
    """Troca o código que veio no endereço de retorno pelos primeiros tokens.

    O código vale uma vez e por 10 minutos. Informar `shop_id` (autorização feita
    pela conta da loja) OU `main_account_id` (pela conta principal — aí a resposta
    traz `shop_id_list`). Devolve o JSON da Shopee (access_token, refresh_token,
    expire_in…). Levanta ErroShopee / ShopeeForaDoAr / ShopeeNaoConfigurada.
    """
    if not configurada():
        raise ShopeeNaoConfigurada()
    partner_id = int(settings.SHOPEE_PARTNER_ID)
    corpo = {'code': codigo, 'partner_id': partner_id}
    if shop_id is not None:
        corpo['shop_id'] = int(shop_id)
    elif main_account_id is not None:
        corpo['main_account_id'] = int(main_account_id)
    else:
        raise ValueError('informe shop_id ou main_account_id')

    return _chamar(CAMINHO_TOKEN, corpo)


def renovar_tokens(refresh_token: str, shop_id: int) -> dict:
    """Troca o token de renovação por um par novo (acesso de 4 h + renovação de 30 dias).

    Pela FAQ da Shopee ("What can I do if I don't save the new access_token and
    refresh_token?"), o token de renovação enviado continua valendo por 4 horas depois do
    primeiro uso e devolve sempre o MESMO par novo — então repetir a chamada depois de uma
    resposta perdida é seguro nesse prazo. O guia de autorização diz só "uso único"; quem
    chama não deve contar com nenhum dos dois: guardar o par novo assim que ele chega.
    Devolve o JSON da Shopee. Levanta ErroShopee / ShopeeForaDoAr / ShopeeNaoConfigurada.
    """
    if not configurada():
        raise ShopeeNaoConfigurada()
    return _chamar(CAMINHO_RENOVAR, {
        'refresh_token': refresh_token, 'partner_id': int(settings.SHOPEE_PARTNER_ID), 'shop_id': int(shop_id)})


def _chamar(caminho: str, corpo: dict) -> dict:
    """POST de uma chamada pública (sem token de acesso) que devolve tokens."""
    partner_id = int(settings.SHOPEE_PARTNER_ID)
    ts = int(time.time())
    try:
        resp = requests.post(
            f'{settings.SHOPEE_API_URL}{caminho}',
            params={'partner_id': partner_id, 'timestamp': ts, 'sign': assinatura(caminho, ts)},
            json=corpo, timeout=TIMEOUT_S,
        )
    except Exception as e:
        # str(e) traz a URL assinada — fica só o tipo do erro
        raise ShopeeForaDoAr(type(e).__name__) from None
    if resp.status_code >= 500:
        # problema do lado da Shopee, com ou sem JSON: não é recusa — quem chamou tenta de novo
        raise ShopeeForaDoAr(f'resposta HTTP {resp.status_code}')
    try:
        dados = resp.json()
    except ValueError:
        raise ShopeeForaDoAr(f'resposta HTTP {resp.status_code} sem JSON') from None
    if not isinstance(dados, dict):
        raise ShopeeForaDoAr(f'resposta HTTP {resp.status_code} inesperada')
    if dados.get('error'):
        raise ErroShopee(dados.get('error'), dados.get('message'))
    if not dados.get('access_token') or not dados.get('refresh_token'):
        raise ErroShopee('sem_tokens', 'a resposta não trouxe os tokens')
    return dados
