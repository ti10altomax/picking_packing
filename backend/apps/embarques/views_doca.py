"""API da doca (2026-12-02). Regras em doca.py."""
from rest_framework import status as http
from rest_framework.decorators import api_view
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.pedidos.models import Pedido

from . import doca
from .models import Veiculo
from .views import _exige, _recusa
from apps.core.empresas import empresas_de, pedidos_de


def _perm(request):
    return _exige(request, doca.PERFIS)


@api_view(['GET'])
def painel(request):
    """Por transportadora: notas e caixas na doca × total, m³ (agregado)."""
    err = _perm(request)
    if err:
        return err
    return Response(doca.painel(empresas_de(request.user)))


@api_view(['GET'])
def transportadora(request, codtra):
    """Notas da transportadora com as caixas (na doca ou não) e as medidas. `_` = sem transportadora."""
    err = _perm(request)
    if err:
        return err
    return Response(doca.detalhe(codtra, empresas_de(request.user)))


@api_view(['POST'])
def bipar(request):
    """`{codigo}`: QR da etiqueta do volume. `{codigo, nota_inteira: true}`: marca todas as caixas da nota."""
    err = _perm(request)
    if err:
        return err
    codigo = str(request.data.get('codigo') or '')
    try:
        if request.data.get('nota_inteira'):
            return Response(doca.marcar_nota_inteira(codigo, request.user))
        return Response(doca.bipar(codigo, request.user))
    except doca.Recusa as e:
        return _recusa(e)


@api_view(['DELETE'])
def tirar_volume(request, volume_id):
    """Desfaz a marca de uma caixa (bipada por engano / voltou para a separação)."""
    err = _perm(request)
    if err:
        return err
    p = doca.tirar_volume(volume_id, empresas_de(request.user))
    if p is None:
        return Response({'erro': 'esta caixa não está na doca'}, status=http.HTTP_404_NOT_FOUND)
    return Response({'nota': doca.resumo_nota(p)})


@api_view(['DELETE'])
def tirar_nota(request, pedido_id):
    err = _perm(request)
    if err:
        return err
    p = get_object_or_404(pedidos_de(request.user), pk=pedido_id)
    doca.tirar_nota(p)
    return Response({'nota': doca.resumo_nota(p)})


@api_view(['GET', 'PUT'])
def veiculo(request, placa):
    """GET: medidas do baú já informadas para a placa (404 = primeira vez). PUT: grava/atualiza
    `{comprimento_cm, largura_cm, altura_cm, peso_max_kg?, descricao?}`."""
    err = _perm(request)
    if err:
        return err
    placa_n = doca.normalizar_placa(placa)
    if request.method == 'PUT':
        try:
            v = doca.salvar_veiculo(placa_n, request.data, request.user)
        except doca.Recusa as e:
            return _recusa(e, http.HTTP_400_BAD_REQUEST)
        return Response(doca.serializar_veiculo(v))
    v = Veiculo.objects.filter(placa=placa_n).first()
    if v is None:
        return Response({'erro': 'placa sem medidas ainda'}, status=http.HTTP_404_NOT_FOUND)
    return Response(doca.serializar_veiculo(v))


@api_view(['GET'])
def veiculos(request):
    """Placas já informadas (para escolher sem digitar)."""
    err = _perm(request)
    if err:
        return err
    return Response({'veiculos': [doca.serializar_veiculo(v) for v in Veiculo.objects.order_by('-atualizado_em')[:200]]})
