"""Doca — o que já chegou na frente para embarcar (2026-12-02, pedido do usuário). Ver
`models.DocaLeitura`.

Regras:
- só o QR da etiqueta (chave + id do volume) marca a caixa; a barra/número da nota não diz qual
  caixa é → recusa e oferece "Nota inteira na doca" (etiqueta antiga, sem QR do volume);
- só documento **Conferido**: Cancelado, Devolução, Embarcado e os que ainda estão na
  conferência são recusados com o motivo; em cotação entra com aviso (a transportadora vai mudar);
- a mesma caixa uma vez (OneToOne no volume);
- a tela agrupa por transportadora com números agregados; o detalhe de uma transportadora traz
  as notas, as caixas e as medidas (gráfico de ocupação e 3D no web). Nenhuma lista manda tudo.
- medida do volume = a da embalagem do Senior escolhida ao abrir o volume (cm); volume sem
  embalagem ou embalagem sem medida conta em `sem_medida`. Peso ainda não existe (`peso_kg` None).
"""
import logging
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.pedidos.models import Pedido, PedidoLog, Volume, VolumeItem

from .models import DocaLeitura, EmbarqueNota, EmbarqueSepara, Veiculo
from .servicos import Recusa, _rotulo, identificar

logger = logging.getLogger(__name__)

PERFIS = ('embarcador', 'supervisor_patio', 'admin')
S = Pedido.Status
SEM_TRANSPORTADORA = '_'   # codtra vazio na URL


# ---------------------------------------------------------------------------
# Documento aceito
# ---------------------------------------------------------------------------

def _checar(p: Pedido) -> None:
    if p.status == S.CONFERIDO:
        # já saiu num embarque do Separa fechado (o Senior ainda não marcou Embarcado): não volta
        # para a doca — a tela nem mostraria a caixa
        fechado = (EmbarqueNota.objects.filter(pedido=p, embarque__status=EmbarqueSepara.Status.FECHADO)
                   .select_related('embarque').first())
        if fechado:
            raise Recusa('ja_embarcada', f'{_rotulo(p)}: já saiu no embarque {fechado.embarque.numero} do Separa (fechado).', p)
        return
    motivos = {
        S.CANCELADO: 'cancelamento no Senior. Não leve para a doca.',
        S.DEVOLUCAO: 'marcação de devolução. Não leve para a doca.',
        S.CONFERIDO_FORA: 'conferido fora do Separa — não há volumes no Separa. Leve sem bipar.',
        S.EMBARCADO: 'já embarcou no Senior.',
        S.NAO_CONFORME: 'Não conforme — a conferência não terminou.',
        S.AGUARDANDO_FECHAMENTO: 'sobra esperando o fechamento pelo Pátio.',
    }
    motivo = motivos.get(p.status, f'conferência ainda não terminou ({p.get_status_display()}).')
    raise Recusa('nao_conferida', f'{_rotulo(p)}: {motivo}', p)


# ---------------------------------------------------------------------------
# Bipar / marcar / desfazer
# ---------------------------------------------------------------------------

def _log_chegada(p: Pedido, usuario, origem: str) -> None:
    """Uma linha no Histórico na primeira caixa da nota que chega (não por caixa)."""
    PedidoLog.objects.create(pedido=p, usuario=usuario, acao='doca_chegada', payload={'origem': origem})


def bipar(codigo: str, usuario) -> dict:
    p, volume, _origem = identificar(codigo, usuario)
    if volume is None:
        raise Recusa('sem_qr', f'{_rotulo(p)}: leu a barra ou o número da nota, não o QR da caixa. Bipe o '
                               'quadrado (QR) da etiqueta. Etiqueta antiga, sem o QR do volume? Use '
                               '"Nota inteira na doca".', p)
    _checar(p)
    with transaction.atomic():
        # pelo volume, não pelo campo pedido: a transferência de cancelado muda o volume de documento
        primeira = not DocaLeitura.objects.filter(volume__pedido=p).exists()
        try:
            with transaction.atomic():
                DocaLeitura.objects.create(pedido=p, volume=volume, origem=DocaLeitura.Origem.QR, lido_por=usuario)
        except IntegrityError:
            anterior = DocaLeitura.objects.select_related('lido_por').get(volume=volume)
            quem = f' por {anterior.lido_por.username}' if anterior.lido_por else ''
            raise Recusa('repetida', f'Esta caixa já está na doca desde {timezone.localtime(anterior.lido_em):%d/%m %H:%M}{quem}.', p)
        if primeira:
            _log_chegada(p, usuario, DocaLeitura.Origem.QR)
    nota = resumo_nota(p)
    avisos = []
    if p.em_cotacao:
        avisos.append('Nota em cotação de frete: a transportadora ainda vai mudar.')
    if p.nf_volumes is not None and p.nf_volumes != len(nota['volumes']):
        avisos.append(f'Volumes diferentes da NF: {len(nota["volumes"])} no Separa, {p.nf_volumes} na nota.')
    numero = next((v['numero'] for v in nota['volumes'] if v['id'] == volume.id), None)
    return {'resultado': 'ok', 'avisos': avisos, 'volume_numero': numero, 'nota': nota}


def marcar_nota_inteira(codigo: str, usuario) -> dict:
    """Etiqueta sem o QR do volume (impressa antes de 28/11) ou caixas sem etiqueta: marca todas
    as caixas da nota de uma vez."""
    p, _volume, _origem = identificar(codigo, usuario)
    _checar(p)
    ids = _ids_volumes(p)
    if not ids:
        raise Recusa('sem_volumes', f'{_rotulo(p)} não tem volumes no Separa.', p)
    with transaction.atomic():
        ja = set(DocaLeitura.objects.filter(volume_id__in=ids).values_list('volume_id', flat=True))
        novos = [DocaLeitura(pedido=p, volume_id=v, origem=DocaLeitura.Origem.NOTA_INTEIRA, lido_por=usuario)
                 for v in ids if v not in ja]
        DocaLeitura.objects.bulk_create(novos, ignore_conflicts=True)
        if not ja and novos:
            _log_chegada(p, usuario, DocaLeitura.Origem.NOTA_INTEIRA)
    return {'resultado': 'ok', 'avisos': [], 'volume_numero': None, 'marcados': len(novos), 'nota': resumo_nota(p)}


def tirar_volume(volume_id: int, empresas=None) -> Pedido | None:
    from apps.core.empresas import restringir_ids
    leitura = (restringir_ids(DocaLeitura.objects.all(), empresas, 'volume__pedido__empresa_id')
               .select_related('volume__pedido').filter(volume_id=volume_id).first())
    if leitura is None:
        return None
    pedido = leitura.volume.pedido
    leitura.delete()
    return pedido


def tirar_nota(pedido: Pedido) -> int:
    n, _ = DocaLeitura.objects.filter(volume__pedido=pedido).delete()
    return n


# ---------------------------------------------------------------------------
# Leitura da tela
# ---------------------------------------------------------------------------

def _ids_volumes(p: Pedido) -> list[int]:
    return list(Volume.objects.filter(pedido=p).filter(Exists(VolumeItem.objects.filter(volume=OuterRef('pk'))))
                .order_by('criado_em', 'id').values_list('id', flat=True))


def _cm(valor) -> float | None:
    return float(valor) if valor not in (None, Decimal(0)) and float(valor) > 0 else None


def _medidas(row: dict) -> dict | None:
    c, l, a = (_cm(row['embalagem__comprimento']), _cm(row['embalagem__largura']), _cm(row['embalagem__altura']))
    if not (c and l and a):
        return None
    return {'comprimento': c, 'largura': l, 'altura': a}


def _m3(med: dict | None) -> float:
    return med['comprimento'] * med['largura'] * med['altura'] / 1_000_000 if med else 0.0


def _volumes_qs(empresas=None):
    """Volumes com itens dos documentos Conferidos que ainda não saíram num embarque fechado.
    `empresas` = empresas de quem olha (apps.core.empresas.empresas_de; None = sem filtro)."""
    from apps.core.empresas import restringir_ids
    return (restringir_ids(Volume.objects.all(), empresas, 'pedido__empresa_id')
            .filter(pedido__status=S.CONFERIDO)
            .filter(Exists(VolumeItem.objects.filter(volume=OuterRef('pk'))))
            .exclude(Exists(EmbarqueNota.objects.filter(pedido=OuterRef('pedido_id'),
                                                        embarque__status=EmbarqueSepara.Status.FECHADO)))
            .annotate(na_doca=Exists(DocaLeitura.objects.filter(volume=OuterRef('pk')))))


_CAMPOS = ('id', 'pedido_id', 'pedido__codtra', 'pedido__transportadora', 'na_doca', 'tipo', 'op',
           'embalagem__codigo', 'embalagem__abreviacao', 'embalagem__descricao',
           'embalagem__comprimento', 'embalagem__largura', 'embalagem__altura')


def _vazio() -> dict:
    return {'notas': 0, 'notas_completas': 0, 'notas_na_doca': 0, 'volumes': 0, 'volumes_na_doca': 0,
            'm3': 0.0, 'm3_na_doca': 0.0, 'sem_medida': 0, 'sem_medida_na_doca': 0}


def _somar(t: dict, med: dict | None, na_doca: bool) -> None:
    t['volumes'] += 1
    t['m3'] += _m3(med)
    t['sem_medida'] += 0 if med else 1
    if na_doca:
        t['volumes_na_doca'] += 1
        t['m3_na_doca'] += _m3(med)
        t['sem_medida_na_doca'] += 0 if med else 1


def _arredondar(t: dict) -> dict:
    t['m3'] = round(t['m3'], 3)
    t['m3_na_doca'] = round(t['m3_na_doca'], 3)
    return t


def painel(empresas=None) -> dict:
    """Por transportadora: notas, caixas na doca × total e m³ (agregado, sem lista de notas)."""
    grupos: dict[str, dict] = {}
    por_nota: dict[int, list[bool]] = {}
    nota_de: dict[int, str] = {}
    for r in _volumes_qs(empresas).values(*_CAMPOS).iterator():
        cod = r['pedido__codtra'] or ''
        g = grupos.setdefault(cod, {'codtra': cod, 'transportadora': r['pedido__transportadora'] or '', **_vazio()})
        _somar(g, _medidas(r), r['na_doca'])
        por_nota.setdefault(r['pedido_id'], []).append(r['na_doca'])
        nota_de[r['pedido_id']] = cod
    for pid, marcas in por_nota.items():
        g = grupos[nota_de[pid]]
        g['notas'] += 1
        if any(marcas):
            g['notas_na_doca'] += 1
        if all(marcas):
            g['notas_completas'] += 1
    lista = sorted(grupos.values(), key=lambda g: (-g['volumes_na_doca'], -g['volumes'], g['transportadora']))
    total = _vazio()
    for g in lista:
        _arredondar(g)
        for k in total:
            total[k] += g[k]
    return {'transportadoras': lista, 'totais': _arredondar(total), 'gerado_em': timezone.now()}


def _serializar_volume(r: dict, numero: int, lido: dict | None) -> dict:
    med = _medidas(r)
    if r['embalagem__codigo'] is not None:
        nome = r['embalagem__abreviacao'] or r['embalagem__descricao']
    else:
        nome = f"{'Fardo' if r['tipo'] == 'fardo' else 'Caixa'}{' OP' if r['op'] else ''}"
    return {
        'id': r['id'], 'numero': numero, 'na_doca': r['na_doca'], 'embalagem': nome,
        'tipo': r['tipo'],   # caixa | fardo | outro — o 3D desenha fardo diferente
        'medidas': med, 'm3': round(_m3(med), 4), 'peso_kg': None,
        'lido_em': lido['lido_em'] if lido else None, 'lido_por': lido['lido_por__username'] if lido else None,
        'origem': lido['origem'] if lido else None,
    }


def detalhe(codtra: str, empresas=None) -> dict:
    """Uma transportadora: notas com as caixas (na doca ou não) e as medidas de cada caixa."""
    cod = '' if codtra == SEM_TRANSPORTADORA else codtra
    rows = list(_volumes_qs(empresas).filter(pedido__codtra=cod).order_by('pedido_id', 'criado_em', 'id').values(*_CAMPOS))
    pids = sorted({r['pedido_id'] for r in rows})
    pedidos = {p.id: p for p in Pedido.objects.filter(id__in=pids)}
    lidos = {l['volume_id']: l for l in DocaLeitura.objects.filter(volume_id__in=[r['id'] for r in rows])
             .values('volume_id', 'lido_em', 'lido_por__username', 'origem')}
    notas: dict[int, dict] = {}
    total = _vazio()
    for r in rows:
        p = pedidos[r['pedido_id']]
        n = notas.get(p.id)
        if n is None:
            n = notas[p.id] = _cabecalho_nota(p)
        v = _serializar_volume(r, len(n['volumes']) + 1, lidos.get(r['id']))
        n['volumes'].append(v)
        _somar(total, v['medidas'], v['na_doca'])
    lista = []
    for n in notas.values():
        _fechar_nota(n)
        total['notas'] += 1
        total['notas_na_doca'] += 1 if n['na_doca'] else 0
        total['notas_completas'] += 1 if n['completa'] else 0
        lista.append(n)
    # quem tem caixa na doca primeiro (incompletas antes: é o que falta trazer), depois o resto
    lista.sort(key=lambda n: (not n['na_doca'], n['completa'], n['conferido_em'] or timezone.now()))
    transportadora = next((p.transportadora for p in pedidos.values() if p.transportadora), '')
    return {'codtra': cod, 'transportadora': transportadora, 'notas': lista, 'totais': _arredondar(total),
            'gerado_em': timezone.now()}


def _cabecalho_nota(p: Pedido) -> dict:
    return {
        'pedido_id': p.id, 'tipo': p.tipo, 'numero_externo': p.numero_externo,
        'nf_numero': p.nf_numero if p.tipo == Pedido.Tipo.PEDIDO else p.numero_externo,
        'cliente': p.cliente, 'codtra': p.codtra, 'transportadora': p.transportadora,
        'conferido_em': p.conferido_em, 'em_cotacao': p.em_cotacao, 'nf_volumes': p.nf_volumes,
        'volumes': [],
    }


def _fechar_nota(n: dict) -> dict:
    vols = n['volumes']
    na = [v for v in vols if v['na_doca']]
    n['na_doca'] = len(na)
    n['total'] = len(vols)
    n['completa'] = bool(vols) and len(na) == len(vols)
    n['faltam'] = [v['numero'] for v in vols if not v['na_doca']]
    n['m3'] = round(sum(v['m3'] for v in vols), 4)
    n['sem_medida'] = sum(1 for v in vols if not v['medidas'])
    return n


def resumo_nota(p: Pedido) -> dict:
    """A nota de uma leitura, no mesmo formato do detalhe (para a tela atualizar a linha)."""
    rows = list(Volume.objects.filter(pedido=p).filter(Exists(VolumeItem.objects.filter(volume=OuterRef('pk'))))
                .annotate(na_doca=Exists(DocaLeitura.objects.filter(volume=OuterRef('pk'))))
                .order_by('criado_em', 'id')
                .values(*_CAMPOS))
    lidos = {l['volume_id']: l for l in DocaLeitura.objects.filter(volume__pedido=p)
             .values('volume_id', 'lido_em', 'lido_por__username', 'origem')}
    n = _cabecalho_nota(p)
    for i, r in enumerate(rows, start=1):
        n['volumes'].append(_serializar_volume(r, i, lidos.get(r['id'])))
    return _fechar_nota(n)


# ---------------------------------------------------------------------------
# Veículo
# ---------------------------------------------------------------------------

def normalizar_placa(placa: str) -> str:
    return ''.join(ch for ch in (placa or '').upper() if ch.isalnum())[:20]


def serializar_veiculo(v: Veiculo) -> dict:
    return {
        'placa': v.placa, 'descricao': v.descricao,
        'comprimento_cm': v.comprimento_cm, 'largura_cm': v.largura_cm, 'altura_cm': v.altura_cm,
        'peso_max_kg': v.peso_max_kg,
        'm3': round(v.comprimento_cm * v.largura_cm * v.altura_cm / 1_000_000, 3),
        'atualizado_em': v.atualizado_em,
    }


LIMITES_CM = (50, 2000)   # meio metro a 20 m — pega erro de digitação (metros no lugar de cm)


def salvar_veiculo(placa: str, dados: dict, usuario) -> Veiculo:
    placa = normalizar_placa(placa)
    if len(placa) < 5:
        raise Recusa('placa_invalida', 'Informe a placa do caminhão.')
    medidas = {}
    for campo, rotulo in (('comprimento_cm', 'comprimento'), ('largura_cm', 'largura'), ('altura_cm', 'altura')):
        try:
            valor = int(dados.get(campo))
        except (TypeError, ValueError):
            raise Recusa('medida_invalida', f'Informe o {rotulo} do baú em cm.')
        if not LIMITES_CM[0] <= valor <= LIMITES_CM[1]:
            raise Recusa('medida_invalida', f'{rotulo.capitalize()} do baú fora do normal ({valor} cm). '
                                            'As medidas são em centímetros.')
        medidas[campo] = valor
    peso = dados.get('peso_max_kg')
    if peso in (None, ''):
        peso = None
    else:
        try:
            peso = int(peso)
        except (TypeError, ValueError):
            raise Recusa('peso_invalido', 'Peso máximo em kg (número inteiro) ou vazio.')
        if peso <= 0:
            peso = None
    v, _ = Veiculo.objects.update_or_create(placa=placa, defaults={
        **medidas, 'peso_max_kg': peso, 'descricao': str(dados.get('descricao') or '').strip()[:80],
        'atualizado_por': usuario})
    return v
