"""API do embarque conferido por volume (2026-11-28). Regras em servicos.py."""
from datetime import timedelta

from django.utils import timezone
from rest_framework import status as http
from rest_framework.decorators import api_view
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from . import servicos
from .models import EmbarqueLeitura, EmbarqueNota, EmbarqueSepara
from apps.core.empresas import embarques_de, empresas_de


def _exige(request, perfis=servicos.PERFIS):
    if request.user.perfil not in perfis:
        return Response({'erro': 'sem permissão'}, status=http.HTTP_403_FORBIDDEN)
    return None


def _recusa(e: servicos.Recusa, status=http.HTTP_409_CONFLICT):
    corpo = {'resultado': 'recusado', 'codigo': e.codigo, 'erro': e.mensagem}
    if e.pedido is not None:
        corpo['documento'] = {'id': e.pedido.id, 'numero_externo': e.pedido.numero_externo, 'tipo': e.pedido.tipo,
                              'transportadora': e.pedido.transportadora, 'cliente': e.pedido.cliente}
    return Response(corpo, status=status)


def _aberto(emb: EmbarqueSepara):
    if emb.status != EmbarqueSepara.Status.ABERTO:
        return Response({'erro': 'o embarque não está aberto'}, status=http.HTTP_409_CONFLICT)
    return None


@api_view(['GET', 'POST'])
def embarques(request):
    """GET: embarques (`?status=aberto|fechado|cancelado`; padrão: abertos + fechados dos últimos 7 dias).
    POST: abre um embarque `{codtra, transportadora, placa, motorista, observacao}`."""
    err = _exige(request)
    if err:
        return err
    if request.method == 'POST':
        d = request.data
        codtra = str(d.get('codtra') or '').strip()
        if not codtra:
            return Response({'erro': 'escolha a transportadora'}, status=http.HTTP_400_BAD_REQUEST)
        emb = servicos.criar(request.user, codtra, str(d.get('transportadora') or ''), str(d.get('placa') or '').strip(),
                             str(d.get('motorista') or '').strip(), str(d.get('observacao') or '').strip())
        return Response(servicos.serializar_embarque(emb), status=http.HTTP_201_CREATED)
    qs = embarques_de(request.user).select_related('criado_por', 'fechado_por')
    st = request.query_params.get('status')
    if st:
        qs = qs.filter(status=st)
    else:
        qs = (qs.filter(status=EmbarqueSepara.Status.ABERTO)
              | qs.filter(status=EmbarqueSepara.Status.FECHADO, fechado_em__gte=timezone.now() - timedelta(days=7)))
    saida = []
    for emb in qs.order_by('-criado_em')[:100]:
        linha = servicos.serializar_embarque(emb)
        linha['notas'] = emb.notas.count()
        linha['volumes_lidos'] = emb.leituras.count()
        saida.append(linha)
    return Response({'embarques': saida})


@api_view(['GET'])
def transportadoras(request):
    """Transportadoras com notas conferidas esperando embarque (para abrir um)."""
    err = _exige(request)
    if err:
        return err
    return Response({'transportadoras': servicos.transportadoras_com_notas(empresas_de(request.user))})


@api_view(['GET', 'PATCH'])
def embarque(request, pk):
    """GET: tudo da tela (notas, leituras, pendentes da transportadora, totais).
    PATCH: placa / motorista / observação."""
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    if request.method == 'PATCH':
        for campo, limite in (('placa', 20), ('motorista', 120), ('observacao', 2000)):
            if campo in request.data:
                valor = str(request.data.get(campo) or '').strip()[:limite]
                setattr(emb, campo, valor.upper() if campo == 'placa' else valor)
        emb.save()
    return Response(servicos.resumo(emb, empresas=empresas_de(request.user)))


@api_view(['POST'])
def bipar(request, pk):
    """`{codigo}`: QR da etiqueta do volume (chave + id), chave da nota (44 dígitos) ou número."""
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    try:
        r = servicos.bipar(emb, str(request.data.get('codigo') or ''), request.user)
    except servicos.Recusa as e:
        return _recusa(e)
    r['totais'] = servicos.resumo(emb, com_pendentes=False)['totais']
    return Response(r)


@api_view(['POST'])
def incluir(request, pk):
    """`{codigo}`: põe a nota no embarque sem contar volume (depois confirma à mão)."""
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    try:
        nota = servicos.incluir_por_codigo(emb, str(request.data.get('codigo') or ''), request.user)
    except servicos.Recusa as e:
        return _recusa(e)
    return Response(servicos.serializar_nota(nota))


@api_view(['POST'])
def confirmar(request, pk, nota_id):
    """`{quantidade}`: caixas contadas à mão (nota sem etiqueta / leitor com problema)."""
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    nota = get_object_or_404(EmbarqueNota, pk=nota_id, embarque=emb)
    try:
        quantidade = int(request.data.get('quantidade') or 0)
    except (TypeError, ValueError):
        quantidade = 0
    try:
        return Response(servicos.confirmar_manual(emb, nota, quantidade, request.user))
    except servicos.Recusa as e:
        return _recusa(e, http.HTTP_400_BAD_REQUEST)


@api_view(['DELETE'])
def apagar_leitura(request, pk, leitura_id):
    """Desfaz uma leitura; a nota sai do embarque quando fica sem nenhuma."""
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    err = _aberto(emb)
    if err:
        return err
    leitura = get_object_or_404(EmbarqueLeitura, pk=leitura_id, embarque=emb)
    nota = leitura.nota
    leitura.delete()
    if not nota.leituras.exists():
        nota.delete()
    return Response(servicos.resumo(emb, empresas=empresas_de(request.user)))


@api_view(['DELETE'])
def remover_nota(request, pk, nota_id):
    """Tira a nota (e as leituras dela) do embarque."""
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    err = _aberto(emb)
    if err:
        return err
    get_object_or_404(EmbarqueNota, pk=nota_id, embarque=emb).delete()
    return Response(servicos.resumo(emb, empresas=empresas_de(request.user)))


@api_view(['POST'])
def fechar(request, pk):
    """`{confirmar}`: com falta/sobra ou nota da transportadora de fora, a primeira chamada devolve
    a lista e só fecha com `confirmar: true`."""
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    try:
        r = servicos.fechar(emb, request.user, bool(request.data.get('confirmar')))
    except servicos.Recusa as e:
        return _recusa(e)
    return Response({**servicos.resumo(emb, empresas=empresas_de(request.user)), **r})


@api_view(['POST'])
def reabrir(request, pk):
    err = _exige(request, servicos.PERFIS_REABRIR)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    try:
        servicos.reabrir(emb)
    except servicos.Recusa as e:
        return _recusa(e)
    return Response(servicos.resumo(emb, empresas=empresas_de(request.user)))


@api_view(['POST'])
def cancelar(request, pk):
    err = _exige(request)
    if err:
        return err
    emb = get_object_or_404(embarques_de(request.user), pk=pk)
    try:
        servicos.cancelar(emb)
    except servicos.Recusa as e:
        return _recusa(e)
    return Response(servicos.resumo(emb, com_pendentes=False))
