from rest_framework import status as http_status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

import datetime as dt
import logging

from django.utils import timezone
from rest_framework.throttling import AnonRateThrottle
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

from . import dois_fatores, saude
from .empresas import usuarios_de
from .models import ErroCliente, User

logger = logging.getLogger(__name__)

PERFIS_GESTAO = ('supervisor_patio', 'supervisor_vendas', 'admin')


class SeparaTokenSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['username'] = user.username
        token['perfil'] = user.perfil
        return token


def _tokens_de(user) -> dict:
    refresh = SeparaTokenSerializer.get_token(user)
    return {'refresh': str(refresh), 'access': str(refresh.access_token)}


class SeparaTokenView(TokenObtainPairView):
    """Login. Com os dois fatores ligados (Django Admin → Configurações, `dois_fatores`),
    admin e supervisores NÃO recebem os tokens aqui: recebem o desafio da segunda etapa
    (`apps/core/dois_fatores.py`) e só `POST /api/auth/dois-fatores/` entrega os tokens."""
    serializer_class = SeparaTokenSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)   # senha errada → 401, como sempre
        except TokenError as e:
            raise InvalidToken(e.args[0])
        user = serializer.user
        if not dois_fatores.exige(user):
            return Response(serializer.validated_data)
        dados = request.data if isinstance(request.data, dict) else {}
        if dados.get('dois_fatores') not in (True, 'true', '1', 1):
            # Cliente que não conhece a segunda etapa (APK do coletor anterior ao código de
            # verificação): o recado vai em `detail`, que é o campo que ele mostra na tela.
            return Response({
                'detail': 'Este usuário entra com código de verificação. Atualize o aplicativo '
                          'ou entre pelo computador.',
                'codigo': 'dois_fatores_sem_suporte',
            }, status=http_status.HTTP_403_FORBIDDEN)
        return Response(dois_fatores.iniciar(user))


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def dois_fatores_verificar(request):
    """Segunda etapa do login: `{desafio, codigo}` → os tokens. Sem login (é o login).
    O código vai no corpo, nunca na URL; nem ele nem o desafio entram em log."""
    dados = request.data if isinstance(request.data, dict) else {}
    try:
        user, etapa = dois_fatores.verificar(dados.get('desafio'), dados.get('codigo'))
    except dois_fatores.Recusa as r:
        return Response({'erro': r.mensagem, 'codigo': r.codigo, **r.extra}, status=r.status)
    resposta = _tokens_de(user)
    if etapa == dois_fatores.CADASTRAR:
        resposta['cadastrado'] = True
    return Response(resposta)


@api_view(['GET'])
def listar_conferentes(request):
    # só conferentes que dividem alguma empresa com quem pede a lista (2026-12-17)
    qs = usuarios_de(User.objects.filter(
        perfil=User.Perfil.CONFERENTE, is_active=True,
    ), request.user).order_by('username').values('id', 'username', 'first_name', 'last_name')
    return Response(list(qs))


# ---------------------------------------------------------------------------
# Saúde do sistema (observabilidade, 2026-10-08)
# ---------------------------------------------------------------------------

@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def health(request):
    """Liveness para o healthcheck do Docker: Postgres + Redis. 200 ok / 503 erro.

    Sem autenticação de propósito (o Docker não tem token). Devolve só o
    status — o detalhe fica no /api/saude/, que exige login.
    """
    resultado = saude.vivo()
    codigo = http_status.HTTP_200_OK if resultado['status'] == saude.OK else http_status.HTTP_503_SERVICE_UNAVAILABLE
    return Response({'status': resultado['status']}, status=codigo)


@api_view(['GET'])
def saude_completa(request):
    """Tela Admin → Saúde: componentes (Postgres, Redis, worker, Oracle, agentes)
    e heartbeat das tarefas periódicas. Supervisores e admin."""
    if request.user.perfil not in PERFIS_GESTAO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    return Response(saude.completo())


@api_view(['GET'])
def desempenho_dia(request):
    """Tela Admin → Desempenho (2026-11-26): atividade e tempos de resposta de um dia
    (`?data=AAAA-MM-DD`, padrão hoje). Só admin."""
    if request.user.perfil != 'admin':
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    import datetime as dt
    from django.utils import timezone
    from . import desempenho
    bruto = (request.query_params.get('data') or '').strip()
    try:
        dia = dt.date.fromisoformat(bruto) if bruto else timezone.localdate()
    except ValueError:
        return Response({'erro': 'data inválida — use AAAA-MM-DD'}, status=http_status.HTTP_400_BAD_REQUEST)
    desempenho.descarregar()   # o que este processo ainda tinha em memória entra na conta
    return Response(desempenho.relatorio(dia))


# ---------------------------------------------------------------------------
# Erros de cliente — web e coletor (observabilidade, 2026-10-08)
# ---------------------------------------------------------------------------

class ErroClienteThrottle(AnonRateThrottle):
    """Um loop de erro no cliente não pode virar milhares de linhas."""
    scope = 'erros_cliente'
    rate = '60/min'


class _JWTOpcional(JWTAuthentication):
    """Autentica se vier token válido; sem token (tela de login) segue anônimo.
    Token inválido/expirado também vira anônimo — o erro tem que chegar."""
    def authenticate(self, request):
        try:
            return super().authenticate(request)
        except Exception:
            return None


def _texto(valor, limite):
    return str(valor or '')[:limite]


@api_view(['POST'])
@authentication_classes([_JWTOpcional])
@permission_classes([AllowAny])
@throttle_classes([ErroClienteThrottle])
def registrar_erro_cliente(request):
    d = request.data if isinstance(request.data, dict) else {}
    origem = d.get('origem') if d.get('origem') in ('web', 'mobile') else 'web'
    mensagem = _texto(d.get('mensagem'), 500) or '(sem mensagem)'
    usuario = request.user if request.user and request.user.is_authenticated else None
    # retenção de 30 dias
    ErroCliente.objects.filter(criado_em__lt=timezone.now() - dt.timedelta(days=30)).delete()
    erro = ErroCliente.objects.create(
        origem=origem,
        tela=_texto(d.get('tela'), 200),
        mensagem=mensagem,
        stack=_texto(d.get('stack'), 8000),
        versao=_texto(d.get('versao'), 40),
        dispositivo=_texto(d.get('dispositivo'), 200),
        usuario=usuario,
        extra=d.get('extra') if isinstance(d.get('extra'), dict) else None,
    )
    logger.error(
        f'erro no cliente ({origem}): {mensagem}',
        extra={
            'origem': origem, 'tela': erro.tela, 'versao': erro.versao,
            'usuario': usuario.username if usuario else None, 'erro_cliente_id': erro.id,
        },
    )
    return Response({'id': erro.id}, status=http_status.HTTP_201_CREATED)


@api_view(['GET'])
def listar_erros_cliente(request):
    """Admin → Saúde: últimos erros (default 24 h, máx. 200). Supervisores e admin."""
    if request.user.perfil not in PERFIS_GESTAO:
        return Response({'erro': 'sem permissão'}, status=http_status.HTTP_403_FORBIDDEN)
    try:
        horas = max(1, min(int(request.query_params.get('horas', 24)), 24 * 30))
    except (TypeError, ValueError):
        horas = 24
    qs = ErroCliente.objects.select_related('usuario').filter(
        criado_em__gte=timezone.now() - dt.timedelta(hours=horas),
    )
    origem = request.query_params.get('origem')
    if origem in ('web', 'mobile'):
        qs = qs.filter(origem=origem)
    return Response({
        'horas': horas,
        'total': qs.count(),
        'erros': [
            {
                'id': e.id, 'origem': e.origem, 'tela': e.tela, 'mensagem': e.mensagem,
                'stack': e.stack[:1500], 'versao': e.versao, 'dispositivo': e.dispositivo,
                'usuario': e.usuario.username if e.usuario else None,
                'extra': e.extra, 'criado_em': e.criado_em,
            }
            for e in qs[:200]
        ],
    })


# ---------------------------------------------------------------------------
# /metrics/ do django-prometheus (observabilidade, 2026-10-08)
# ---------------------------------------------------------------------------

_REDES_INTERNAS = ('10.', '127.', '172.16.', '172.17.', '172.18.', '172.19.', '172.2', '172.30.', '172.31.')


def metrics_protegido(request):
    """Expõe as métricas só para quem chega pela rede Docker (o mp-prometheus
    entra na `separa_default`). A porta 8003 é publicada na VM, então uma
    requisição direta da LAN (192.168.x) ou via proxy (X-Forwarded-For) leva 403.
    Em DEBUG libera para testar com curl."""
    from django.conf import settings as cfg
    from django.http import HttpResponseForbidden
    from django_prometheus.exports import ExportToDjangoView

    ip = request.META.get('REMOTE_ADDR', '')
    encaminhado = request.META.get('HTTP_X_FORWARDED_FOR')
    if not cfg.DEBUG and (encaminhado or not ip.startswith(_REDES_INTERNAS)):
        return HttpResponseForbidden('metrics: só pela rede interna')
    return ExportToDjangoView(request)
