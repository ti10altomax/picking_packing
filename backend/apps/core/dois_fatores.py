"""Autenticação de dois fatores no login (2026-12-23) — código de 6 dígitos de um aplicativo
autenticador no celular (Google Authenticator, Microsoft Authenticator…), padrão TOTP
(RFC 6238, SHA-1, 30 s). Sem biblioteca nova: o cálculo é `hmac` + `struct`.

Vale para admin e supervisores (`PERFIS`) e só com a chave `dois_fatores` = `sim` em
Django Admin → Configurações (desligada por padrão: o deploy não liga nada).

Como o login fica:

1. `POST /api/auth/token/` com usuário e senha. Senha certa e perfil que exige o código →
   a resposta NÃO traz os tokens; traz um `desafio` assinado (vale 5 min) e diz a etapa:
   `verificar` (já tem o aplicativo cadastrado) ou `cadastrar` (primeiro acesso: vai junto o
   segredo, que a tela mostra como QR Code).
2. `POST /api/auth/dois-fatores/` com o `desafio` e o `codigo` → os tokens de sempre.

O desafio é do `django.core.signing`, não um JWT, de propósito: um JWT "pendente" seria
aceito pelo `JWTAuthentication` em qualquer rota.

Cliente que não avisa que conhece a segunda etapa (o APK antigo do coletor não manda
`dois_fatores: true`) recebe 403 com o recado em `detail`, que é o campo que ele mostra.

Regras: aceita o passo atual e um para cada lado (relógio do celular torto); o mesmo código
não vale duas vezes (`ultimo_passo`); `MAX_FALHAS` erros seguidos travam o usuário por
`BLOQUEIO_S`, contados no banco (o cache do Django é por processo do gunicorn). O segredo,
o código e o desafio nunca vão para log nem para o Django Admin.
"""
import base64
import datetime as dt
import hashlib
import hmac
import logging
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

logger = logging.getLogger(__name__)

PERFIS = ('admin', 'supervisor_vendas', 'supervisor_patio')
DIGITOS = 6
PASSO_S = 30
JANELA = 1                    # passos aceitos para cada lado do atual
DESAFIO_VALIDADE_S = 300      # tempo para digitar o código depois da senha
CADASTRO_VALIDADE_S = 900     # primeiro acesso: instalar o aplicativo e ler o QR leva mais
MAX_FALHAS = 5
BLOQUEIO_S = 300
EMISSOR = 'Separa'
_SAL = 'separa.dois_fatores'

VERIFICAR = 'verificar'
CADASTRAR = 'cadastrar'


class Recusa(Exception):
    """Código ou desafio recusado. `codigo` é o motivo para a tela; `status` o HTTP."""

    def __init__(self, codigo, mensagem, status=400, **extra):
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem
        self.status = status
        self.extra = extra


# ---------------------------------------------------------------------------
# Liga / desliga
# ---------------------------------------------------------------------------

def ligado() -> bool:
    from .models import Configuracao
    return Configuracao.obter(Configuracao.Chave.DOIS_FATORES).strip().lower() == 'sim'


def exige(user) -> bool:
    """Este usuário precisa do código para entrar?"""
    return user.perfil in PERFIS and ligado()


# ---------------------------------------------------------------------------
# TOTP (RFC 6238) — puro, sem banco
# ---------------------------------------------------------------------------

def novo_segredo() -> str:
    """160 bits em base32 (32 letras, sem `=`), o formato que os aplicativos leem."""
    return base64.b32encode(secrets.token_bytes(20)).decode('ascii')


def passo_atual(agora=None) -> int:
    return int((time.time() if agora is None else agora) // PASSO_S)


def totp(segredo: str, passo: int) -> str:
    chave = base64.b32decode(segredo.upper() + '=' * (-len(segredo) % 8))
    resumo = hmac.new(chave, struct.pack('>Q', passo), hashlib.sha1).digest()
    inicio = resumo[-1] & 0x0F
    numero = struct.unpack('>I', resumo[inicio:inicio + 4])[0] & 0x7FFFFFFF
    return str(numero % (10 ** DIGITOS)).zfill(DIGITOS)


def passo_do_codigo(segredo: str, codigo: str, agora=None):
    """O passo de tempo em que `codigo` vale (atual ± JANELA) ou None. Compara todos os
    candidatos em tempo constante, sem parar no primeiro."""
    base = passo_atual(agora)
    achado = None
    for desvio in range(-JANELA, JANELA + 1):
        if hmac.compare_digest(totp(segredo, base + desvio), codigo) and achado is None:
            achado = base + desvio
    return achado


def uri(username: str, segredo: str) -> str:
    """O conteúdo do QR Code (formato "Key URI" dos aplicativos autenticadores)."""
    rotulo = quote(f'{EMISSOR}:{username}')
    return f'otpauth://totp/{rotulo}?' + urlencode({
        'secret': segredo, 'issuer': EMISSOR, 'algorithm': 'SHA1',
        'digits': DIGITOS, 'period': PASSO_S,
    })


def so_digitos(valor) -> str:
    return ''.join(c for c in str(valor or '') if c.isdigit())


# ---------------------------------------------------------------------------
# Desafio: o "vale" entre a senha e o código
# ---------------------------------------------------------------------------

def _versao(user, registro) -> str:
    """Muda quando a senha muda ou quando o cadastro do aplicativo é zerado/refeito —
    um desafio emitido antes disso deixa de valer."""
    return salted_hmac(_SAL, f'{user.pk}|{user.password}|{registro.pk}|{registro.segredo}').hexdigest()[:20]


def _criar_desafio(user, registro, etapa) -> str:
    return signing.dumps({'u': user.pk, 'e': etapa, 'v': _versao(user, registro)}, salt=_SAL)


def _ler_desafio(texto):
    vencido = Recusa('desafio_vencido', 'O tempo para digitar o código acabou. Entre de novo com usuário e senha.')
    if not isinstance(texto, str) or not texto or len(texto) > 600:
        raise vencido
    try:
        # o prazo maior é o do cadastro; a etapa de dentro diz qual prazo vale de fato
        dados = signing.loads(texto, salt=_SAL, max_age=CADASTRO_VALIDADE_S)
        etapa = dados['e']
        if etapa == VERIFICAR:
            signing.loads(texto, salt=_SAL, max_age=DESAFIO_VALIDADE_S)
        elif etapa != CADASTRAR:
            raise vencido
        return int(dados['u']), etapa, str(dados['v'])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        raise vencido


# ---------------------------------------------------------------------------
# Etapa 1 — depois da senha certa
# ---------------------------------------------------------------------------

def iniciar(user) -> dict:
    """Resposta do login (no lugar dos tokens) para quem precisa do código."""
    from .models import DoisFatores
    registro, _ = DoisFatores.objects.get_or_create(user=user, defaults={'segredo': novo_segredo()})
    if registro.confirmado_em:
        return {
            'dois_fatores': VERIFICAR,
            'desafio': _criar_desafio(user, registro, VERIFICAR),
            'validade_s': DESAFIO_VALIDADE_S,
        }
    # Ainda não confirmou o aplicativo: o mesmo segredo volta até a pessoa confirmar (quem leu
    # o QR e fechou a janela continua com o cadastro valendo no celular).
    return {
        'dois_fatores': CADASTRAR,
        'desafio': _criar_desafio(user, registro, CADASTRAR),
        'validade_s': CADASTRO_VALIDADE_S,
        'usuario': user.username,
        'segredo': registro.segredo,
        'uri': uri(user.username, registro.segredo),
    }


# ---------------------------------------------------------------------------
# Etapa 2 — o código
# ---------------------------------------------------------------------------

def verificar(desafio, codigo):
    """Confere o desafio e o código. Devolve `(user, etapa)` ou levanta `Recusa`."""
    from .models import DoisFatores, User

    user_id, etapa, versao = _ler_desafio(desafio)
    codigo = so_digitos(codigo)
    if len(codigo) != DIGITOS:
        raise Recusa('codigo_invalido', f'Digite os {DIGITOS} dígitos do código.')

    recusa = None
    with transaction.atomic():
        # a linha fica travada: duas tentativas ao mesmo tempo contam uma depois da outra
        registro = (DoisFatores.objects.select_for_update().select_related('user')
                    .filter(user_id=user_id).first())
        user = registro.user if registro else User.objects.filter(pk=user_id).first()
        if (registro is None or user is None or not user.is_active
                or not hmac.compare_digest(_versao(user, registro), versao)
                or (etapa == CADASTRAR and registro.confirmado_em)
                or (etapa == VERIFICAR and not registro.confirmado_em)):
            # usuário desativado, senha trocada, cadastro zerado ou já confirmado no meio do caminho
            raise Recusa('desafio_vencido', 'Esse acesso não vale mais. Entre de novo com usuário e senha.')

        agora = timezone.now()
        if registro.bloqueado_ate and registro.bloqueado_ate > agora:
            espera = int((registro.bloqueado_ate - agora).total_seconds()) + 1
            recusa = _recusa_bloqueio(espera)
        else:
            passo = passo_do_codigo(registro.segredo, codigo)
            if passo is not None and passo > registro.ultimo_passo:
                registro.ultimo_passo = passo
                registro.falhas = 0
                registro.bloqueado_ate = None
                registro.ultimo_uso_em = agora
                if not registro.confirmado_em:
                    registro.confirmado_em = agora
                registro.save()
            else:
                registro.falhas += 1
                if registro.falhas >= MAX_FALHAS:
                    registro.falhas = 0
                    registro.bloqueado_ate = agora + dt.timedelta(seconds=BLOQUEIO_S)
                    recusa = _recusa_bloqueio(BLOQUEIO_S)
                elif passo is not None:
                    recusa = Recusa('codigo_usado', 'Esse código já foi usado. Espere o aplicativo mostrar o próximo.',
                                    tentativas_restantes=MAX_FALHAS - registro.falhas)
                else:
                    recusa = Recusa('codigo_incorreto', 'Código incorreto. Confira no aplicativo e tente de novo.',
                                    tentativas_restantes=MAX_FALHAS - registro.falhas)
                registro.save(update_fields=['falhas', 'bloqueado_ate'])

    if recusa:
        logger.warning('2 fatores: código recusado', extra={'usuario': user.username, 'motivo': recusa.codigo, 'etapa': etapa})
        raise recusa
    logger.info('2 fatores: código aceito', extra={'usuario': user.username, 'etapa': etapa})
    return user, etapa


def _recusa_bloqueio(espera_s: int) -> Recusa:
    minutos = max(1, -(-espera_s // 60))
    return Recusa('bloqueado',
                  f'Muitas tentativas erradas. Espere {minutos} min e entre de novo.',
                  status=429, espera_s=espera_s)


# ---------------------------------------------------------------------------
# Django Admin
# ---------------------------------------------------------------------------

def zerar(usuarios) -> int:
    """Apaga o cadastro do aplicativo (celular novo ou perdido): no próximo login a pessoa
    lê um QR Code novo. Devolve quantos tinham cadastro."""
    from .models import DoisFatores
    apagados, _ = DoisFatores.objects.filter(user__in=usuarios).delete()
    return apagados
