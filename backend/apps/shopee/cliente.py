"""Chamadas à Open API da Shopee (2026-12-21).

- As duas da autorização: trocar o código pelos primeiros tokens (rota de retorno) e
  renovar os tokens (tarefa periódica).
- `chamar_loja` (2026-12-23): qualquer chamada feita em nome da loja, com o token de
  acesso guardado em `LojaShopee` (pedidos, nota, envio, etiqueta — `apps/shopee/envio.py`).

Assinatura das chamadas públicas (guia "Authorization and Authentication"):
HMAC-SHA256 de `partner_id + caminho + timestamp`, chave = partner key, em
hexadecimal minúsculo. O timestamp vale 5 minutos. Nas chamadas de loja a base é
`partner_id + caminho + timestamp + access_token + shop_id`.

Nada daqui loga código, token, chave ou a URL assinada.
"""
import hashlib
import hmac
import time
from urllib.parse import urlencode

import requests
from django.conf import settings

CAMINHO_TOKEN = '/api/v2/auth/token/get'
CAMINHO_RENOVAR = '/api/v2/auth/access_token/get'
TIMEOUT_S = 15
TIMEOUT_LOJA_S = 25
ARQUIVO_MAX_BYTES = 20 * 1024 * 1024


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


def pode_autorizar() -> bool:
    """O servidor tem o aplicativo E o endereço de retorno (https) para montar o link."""
    return configurada() and settings.SHOPEE_RETORNO_URL.startswith('https://') \
        and settings.SHOPEE_AUTH_URL.startswith('https://')


def link_autorizacao() -> str | None:
    """Link em que a loja autoriza o aplicativo (2026-12-22), ou None se o servidor não pode.

    Método novo do guia "Authorization and Authentication" (07/2026): endereço fixo da
    Shopee + `partner_id`, `auth_type=seller`, `redirect_uri` e `response_type=code` —
    SEM assinatura e sem prazo (não leva a partner key). O domínio do `redirect_uri` tem
    de ser o cadastrado no aplicativo ("Domínio de URL de redirecionamento ao vivo").
    O link antigo (`/api/v2/shop/auth_partner` com `timestamp`, `sign` e `redirect`,
    válido 5 minutos) não é usado; é a alternativa se a Shopee recusar este.
    """
    if not pode_autorizar():
        return None
    return settings.SHOPEE_AUTH_URL + '?' + urlencode({
        'partner_id': int(settings.SHOPEE_PARTNER_ID),
        'auth_type': 'seller',
        'redirect_uri': settings.SHOPEE_RETORNO_URL,
        'response_type': 'code',
    })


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


def assinatura_loja(caminho: str, timestamp: int, access_token: str, shop_id: int) -> str:
    base = f'{int(settings.SHOPEE_PARTNER_ID)}{caminho}{timestamp}{access_token}{int(shop_id)}'
    return hmac.new(settings.SHOPEE_PARTNER_KEY.encode(), base.encode(), hashlib.sha256).hexdigest()


def _token_da_loja():
    """(token de acesso, loja) da loja configurada. Sem autorização → ShopeeNaoConfigurada;
    token vencido → ShopeeForaDoAr (quem renova é a tarefa `renovar_tokens_shopee`, não aqui)."""
    from django.utils import timezone
    from .models import LojaShopee
    if not configurada():
        raise ShopeeNaoConfigurada()
    loja = LojaShopee.objects.filter(shop_id=loja_configurada()).first()
    if loja is None or not loja.access_token:
        raise ShopeeNaoConfigurada()
    if loja.access_expira_em <= timezone.now():
        raise ShopeeForaDoAr('token de acesso vencido (a renovação não rodou)')
    return loja.access_token, loja.shop_id


def chamar_loja(metodo: str, caminho: str, *, params: dict | None = None, corpo: dict | None = None,
                formulario: dict | None = None, arquivos: dict | None = None) -> dict:
    """Chamada em nome da loja. Devolve o JSON inteiro da Shopee (`response`, `warning`…).

    `params` vai no endereço (GET); `corpo` é JSON (POST); `formulario` + `arquivos` é
    multipart (envio de arquivo). `error` preenchido → ErroShopee; rede, tempo esgotado, HTTP
    5xx ou resposta sem JSON → ShopeeForaDoAr. O endereço leva o token e a assinatura: nunca
    entra em mensagem de erro nem em log (só o tipo do erro).
    """
    token, shop_id = _token_da_loja()
    ts = int(time.time())
    consulta = {'partner_id': int(settings.SHOPEE_PARTNER_ID), 'timestamp': ts, 'access_token': token,
                'shop_id': shop_id, 'sign': assinatura_loja(caminho, ts, token, shop_id)}
    consulta.update(params or {})
    try:
        if metodo.upper() == 'GET':
            resp = requests.get(f'{settings.SHOPEE_API_URL}{caminho}', params=consulta, timeout=TIMEOUT_LOJA_S)
        elif arquivos is not None:
            resp = requests.post(f'{settings.SHOPEE_API_URL}{caminho}', params=consulta,
                                 data=formulario or {}, files=arquivos, timeout=TIMEOUT_LOJA_S)
        else:
            resp = requests.post(f'{settings.SHOPEE_API_URL}{caminho}', params=consulta,
                                 json=corpo or {}, timeout=TIMEOUT_LOJA_S)
    except Exception as e:
        raise ShopeeForaDoAr(type(e).__name__) from None
    if resp.status_code >= 500:
        raise ShopeeForaDoAr(f'resposta HTTP {resp.status_code}')
    try:
        dados = resp.json()
    except ValueError:
        raise ShopeeForaDoAr(f'resposta HTTP {resp.status_code} sem JSON') from None
    if not isinstance(dados, dict):
        raise ShopeeForaDoAr(f'resposta HTTP {resp.status_code} inesperada')
    if dados.get('error'):
        raise ErroShopee(dados.get('error'), dados.get('message'))
    return dados


def baixar_arquivo(link: str, limite=ARQUIVO_MAX_BYTES) -> bytes:
    """Baixa o arquivo de um link que a Shopee devolveu (a etiqueta). O link é assinado e vale
    30 minutos: não entra em log nem em mensagem de erro."""
    if not str(link or '').startswith('https://'):
        raise ShopeeForaDoAr('link de download inválido')
    try:
        resp = requests.get(link, timeout=TIMEOUT_LOJA_S, stream=True)
        if resp.status_code != 200:
            raise ShopeeForaDoAr(f'download respondeu HTTP {resp.status_code}')
        partes, total = [], 0
        for parte in resp.iter_content(65536):
            total += len(parte)
            if total > limite:
                raise ShopeeForaDoAr('arquivo maior que o limite')
            partes.append(parte)
    except ShopeeForaDoAr:
        raise
    except Exception as e:
        raise ShopeeForaDoAr(type(e).__name__) from None
    return b''.join(partes)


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
