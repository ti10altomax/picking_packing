"""Regras do embarque conferido por volume (2026-11-28). Ver models.py."""
import logging
import re

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from apps.core.empresas import empresa_unica, empresas_de
from apps.impressao.etiqueta import ler_qr
from apps.pedidos.models import Pedido, PedidoLog, Volume

from .models import EmbarqueLeitura, EmbarqueNota, EmbarqueSepara

logger = logging.getLogger(__name__)

PERFIS = ('embarcador', 'supervisor_patio', 'admin')
PERFIS_REABRIR = ('supervisor_patio', 'admin')
S = Pedido.Status


class Recusa(Exception):
    """Leitura que não entra no embarque (a tela fica vermelha e diz o porquê)."""

    def __init__(self, codigo: str, mensagem: str, pedido: Pedido | None = None):
        super().__init__(mensagem)
        self.codigo, self.mensagem, self.pedido = codigo, mensagem, pedido


# ---------------------------------------------------------------------------
# Volumes de um documento
# ---------------------------------------------------------------------------

def conferida(p: Pedido) -> bool:
    """Passou pela conferência (os volumes do Separa valem)."""
    return p.status == S.CONFERIDO or (p.status == S.EMBARCADO and p.status_anterior == S.CONFERIDO)


def volumes_com_itens(p: Pedido) -> list[int]:
    """Ids dos volumes com mercadoria, na ordem das etiquetas (VOLUME 1/N, 2/N…)."""
    return list(Volume.objects.filter(pedido=p, itens__isnull=False).distinct()
                .order_by('criado_em', 'id').values_list('id', flat=True))


def esperados(p: Pedido, ids_volumes: list[int] | None = None) -> int | None:
    """Quantos volumes a nota deve ter no caminhão: os da conferência; sem conferência, os da NF
    (`qtdemb`); None quando nem isso se sabe."""
    if conferida(p):
        return len(ids_volumes if ids_volumes is not None else volumes_com_itens(p))
    return p.nf_volumes


# ---------------------------------------------------------------------------
# O que foi bipado
# ---------------------------------------------------------------------------

def _documentos(usuario):
    """Documentos que quem está lendo enxerga (2026-12-17: só os das empresas dele)."""
    if usuario is None:
        return Pedido.objects.all()
    from apps.core.empresas import pedidos_de
    return pedidos_de(usuario)


def _por_chave(chave: str, usuario=None) -> Pedido | None:
    base = _documentos(usuario)
    docs = list(base.filter(nf_chave=chave).order_by('-criado_em')[:5])
    if not docs:
        numero = str(int(chave[25:34]))
        docs = list(base.filter(Q(tipo=Pedido.Tipo.NOTA_FISCAL, numero_externo=numero) | Q(nf_numero=numero))
                    .order_by('-criado_em')[:5])
    return _melhor(docs)


def _por_numero(numero: str, usuario=None) -> Pedido | None:
    """Número digitado/bipado: a NF (documento ou vinculada ao pedido); senão o pedido."""
    base = _documentos(usuario)
    docs = list(base.filter(Q(tipo=Pedido.Tipo.NOTA_FISCAL, numero_externo=numero) | Q(nf_numero=numero))
                .order_by('-criado_em')[:5])
    if not docs:
        docs = list(base.filter(tipo=Pedido.Tipo.PEDIDO, numero_externo=numero).order_by('-criado_em')[:5])
    return _melhor(docs)


def _melhor(docs: list[Pedido]) -> Pedido | None:
    """Entre documentos com o mesmo número, o que está andando (não cancelado; conferido primeiro)."""
    if not docs:
        return None
    vivos = [d for d in docs if d.status != S.CANCELADO] or docs
    return next((d for d in vivos if conferida(d)), vivos[0])


def identificar(codigo: str, usuario=None) -> tuple[Pedido, Volume | None, str]:
    """Código lido → (documento, volume ou None, origem). Levanta Recusa se não acha.
    Com `usuario`, só acha documento das empresas dele: o de outra empresa "não está no Separa"."""
    bruto = (codigo or '').strip()
    qr = ler_qr(bruto)
    if qr:
        chave, volume_id = qr
        volume = (Volume.objects.select_related('pedido')
                  .filter(pk=volume_id, pedido__in=_documentos(usuario).values('id')).first())
        if volume is None or volume.pedido.nf_chave != chave:
            p = _por_chave(chave, usuario)
            if p is None and volume is None:
                raise Recusa('nao_encontrada', 'Nota da etiqueta lida não está no Separa.')
            raise Recusa('etiqueta_antiga',
                         'Esta etiqueta é de um volume que não existe mais: os volumes da nota mudaram depois da '
                         'impressão. Reimprima as etiquetas da nota.', p)
        if not volume.itens.exists():
            raise Recusa('etiqueta_antiga', 'Este volume ficou vazio depois da impressão da etiqueta. '
                                            'Reimprima as etiquetas da nota.', volume.pedido)
        return volume.pedido, volume, EmbarqueLeitura.Origem.QR
    digitos = re.sub(r'\D', '', bruto)
    if not digitos:
        raise Recusa('codigo_invalido', 'Código não reconhecido. Bipe o QR da etiqueta do volume.')
    if len(digitos) == 44:
        p = _por_chave(digitos, usuario)
        origem = EmbarqueLeitura.Origem.CHAVE
    else:
        p = _por_numero(str(int(digitos)), usuario)
        origem = EmbarqueLeitura.Origem.NUMERO
    if p is None:
        raise Recusa('nao_encontrada', f'Nota {"da chave lida" if len(digitos) == 44 else int(digitos)} não está no Separa.')
    return p, None, origem


# ---------------------------------------------------------------------------
# Bipar
# ---------------------------------------------------------------------------

def _checar_documento(emb: EmbarqueSepara, p: Pedido) -> None:
    if emb.empresa_id and p.empresa_id != emb.empresa_id:
        # embarque não mistura empresas (2026-12-17)
        raise Recusa('outra_empresa', f'{_rotulo(p)} é de outra empresa, não deste embarque.', p)
    if p.status == S.CANCELADO:
        raise Recusa('cancelada', f'{_rotulo(p)} está cancelada no Senior. Não embarque.', p)
    if p.em_cotacao:
        raise Recusa('em_cotacao', f'{_rotulo(p)} está em cotação de frete: a transportadora vai mudar. '
                                   'Não embarque até a cotação terminar.', p)
    if emb.codtra and p.codtra and p.codtra != emb.codtra:
        raise Recusa('outra_transportadora',
                     f'{_rotulo(p)} é da transportadora {p.transportadora or p.codtra}, não deste embarque.', p)
    outro = (EmbarqueNota.objects.filter(pedido=p).exclude(embarque=emb)
             .exclude(embarque__status=EmbarqueSepara.Status.CANCELADO).select_related('embarque').first())
    if outro:
        raise Recusa('outro_embarque', f'{_rotulo(p)} já está no embarque {outro.embarque.numero} do Separa.', p)


def _assumir_empresa(emb: EmbarqueSepara, p: Pedido) -> None:
    """Embarque aberto por quem tem mais de uma empresa nasce sem empresa: fica com a da 1ª nota."""
    if emb.empresa_id is None:
        EmbarqueSepara.objects.filter(pk=emb.pk, empresa__isnull=True).update(empresa_id=p.empresa_id)
        emb.empresa_id = p.empresa_id


def bipar(emb: EmbarqueSepara, codigo: str, usuario) -> dict:
    """Uma leitura do coletor. Devolve {resultado: 'ok', avisos, nota, resumo} ou levanta Recusa."""
    if emb.status != EmbarqueSepara.Status.ABERTO:
        raise Recusa('embarque_fechado', f'O embarque {emb.numero} está {emb.get_status_display().lower()}.')
    p, volume, origem = identificar(codigo, usuario)
    _checar_documento(emb, p)
    with transaction.atomic():
        EmbarqueSepara.objects.select_for_update().get(pk=emb.pk)   # leituras do mesmo embarque em fila
        _assumir_empresa(emb, p)
        nota, criada = EmbarqueNota.objects.get_or_create(
            embarque=emb, pedido=p, defaults={'incluida_por': usuario, 'sem_conferencia': not conferida(p)})
        if volume is not None:
            anterior = EmbarqueLeitura.objects.filter(embarque=emb, volume=volume).first()
            if anterior:
                raise Recusa('repetida', f'Esta caixa já foi bipada às {timezone.localtime(anterior.lido_em):%H:%M}.', p)
        EmbarqueLeitura.objects.create(embarque=emb, nota=nota, volume=volume, origem=origem,
                                       codigo=(codigo or '')[:80], lido_por=usuario)
        if criada:
            PedidoLog.objects.create(pedido=p, usuario=usuario, acao='embarque_separa_incluida', payload={
                'embarque': emb.numero, 'transportadora': emb.transportadora, 'sem_conferencia': nota.sem_conferencia})
    linha = serializar_nota(nota)
    avisos = list(linha['avisos'])
    if origem != EmbarqueLeitura.Origem.QR and conferida(p) and linha['esperados']:
        avisos.append('Leu a barra/número da nota, não o QR do volume: conta 1 caixa sem saber qual. '
                      'Prefira o QR (o quadrado da etiqueta).')
    return {'resultado': 'ok', 'avisos': avisos, 'nota': linha, 'volume_numero': linha['ultimo_volume_numero']}


def confirmar_manual(emb: EmbarqueSepara, nota: EmbarqueNota, quantidade: int, usuario) -> dict:
    """Nota sem etiqueta (sem conferência ou leitor com problema): o embarcador conta as caixas."""
    if emb.status != EmbarqueSepara.Status.ABERTO:
        raise Recusa('embarque_fechado', f'O embarque {emb.numero} está {emb.get_status_display().lower()}.')
    if not 1 <= quantidade <= 500:
        raise Recusa('quantidade_invalida', 'Informe de 1 a 500 volumes.')
    EmbarqueLeitura.objects.bulk_create([
        EmbarqueLeitura(embarque=emb, nota=nota, origem=EmbarqueLeitura.Origem.MANUAL, lido_por=usuario)
        for _ in range(quantidade)])
    return serializar_nota(nota)


def incluir_por_codigo(emb: EmbarqueSepara, codigo: str, usuario) -> EmbarqueNota:
    """Põe a nota no embarque sem contar volume (para depois confirmar à mão)."""
    if emb.status != EmbarqueSepara.Status.ABERTO:
        raise Recusa('embarque_fechado', f'O embarque {emb.numero} está {emb.get_status_display().lower()}.')
    p, _volume, _origem = identificar(codigo, usuario)
    _checar_documento(emb, p)
    _assumir_empresa(emb, p)
    nota, criada = EmbarqueNota.objects.get_or_create(
        embarque=emb, pedido=p, defaults={'incluida_por': usuario, 'sem_conferencia': not conferida(p)})
    if criada:
        PedidoLog.objects.create(pedido=p, usuario=usuario, acao='embarque_separa_incluida', payload={
            'embarque': emb.numero, 'transportadora': emb.transportadora, 'sem_conferencia': nota.sem_conferencia})
    return nota


# ---------------------------------------------------------------------------
# Leitura da tela
# ---------------------------------------------------------------------------

def _rotulo(p: Pedido) -> str:
    return f"{'NF' if p.tipo == Pedido.Tipo.NOTA_FISCAL else 'Pedido'} {p.numero_externo}"


def _situacao(lidos: int, esp: int | None) -> str:
    if esp is None:
        return 'sem_referencia'
    if lidos == esp:
        return 'ok'
    return 'falta' if lidos < esp else 'sobra'


def serializar_nota(nota: EmbarqueNota) -> dict:
    p = nota.pedido
    ids = volumes_com_itens(p)
    numero_de = {vid: i for i, vid in enumerate(ids, start=1)}
    esp = esperados(p, ids)
    leituras = list(nota.leituras.select_related('lido_por').order_by('lido_em'))
    lidos = len(leituras)
    avisos = []
    if nota.sem_conferencia or not conferida(p):
        avisos.append('Sem conferência no Separa' + (f' — a NF diz {p.nf_volumes} volume(s)' if p.nf_volumes else
                                                     ' — confira as caixas à mão'))
    elif p.nf_volumes is not None and p.nf_volumes != len(ids):
        avisos.append(f'Volumes diferentes da NF: {len(ids)} na conferência, {p.nf_volumes} na nota (falta a carta de correção)')
    if p.status == S.CANCELADO:
        avisos.append('Cancelada no Senior')
    if p.em_cotacao:
        avisos.append('Em cotação de frete')
    lidos_ids = {l.volume_id for l in leituras if l.volume_id}
    faltam = [numero_de[v] for v in ids if v not in lidos_ids] if conferida(p) else []
    ultimo = leituras[-1] if leituras else None
    return {
        'id': nota.id, 'pedido_id': p.id, 'tipo': p.tipo, 'numero_externo': p.numero_externo,
        'nf_numero': p.nf_numero if p.tipo == Pedido.Tipo.PEDIDO else p.numero_externo,
        'cliente': p.cliente, 'transportadora': p.transportadora, 'status': p.status,
        'esperados': esp, 'lidos': lidos, 'situacao': _situacao(lidos, esp),
        'sem_conferencia': nota.sem_conferencia, 'avisos': avisos,
        # caixas com QR que ainda não subiram (só quando todas as leituras foram pelo QR isso é exato)
        'volumes_faltando': faltam if all(l.volume_id for l in leituras) else [],
        'ultimo_volume_numero': numero_de.get(ultimo.volume_id) if ultimo and ultimo.volume_id else None,
        'embarque_senior': p.embarque_numero or None,
        'leituras': [{
            'id': l.id, 'origem': l.origem, 'origem_label': l.get_origem_display(),
            'volume_numero': numero_de.get(l.volume_id) if l.volume_id else None,
            'lido_em': l.lido_em, 'lido_por': l.lido_por.username if l.lido_por else None,
        } for l in leituras],
    }


def pendentes(emb: EmbarqueSepara, limite: int = 300, empresas=None) -> tuple[list[dict], int]:
    """Notas conferidas desta transportadora que ainda não estão em nenhum embarque do Separa
    (nem embarcadas no Senior) — o "faltou a nota inteira"."""
    if not emb.codtra:
        return [], 0
    from apps.core.empresas import restringir_ids
    # só notas da empresa do embarque; embarque ainda sem empresa: as das empresas de quem olha
    base = (Pedido.objects.filter(empresa_id=emb.empresa_id) if emb.empresa_id
            else restringir_ids(Pedido.objects.all(), empresas))
    qs = (base.filter(status=S.CONFERIDO, codtra=emb.codtra)
          .exclude(embarques_separa__embarque__status__in=[EmbarqueSepara.Status.ABERTO, EmbarqueSepara.Status.FECHADO])
          .annotate(n_vol=Count('volumes', filter=Q(volumes__itens__isnull=False), distinct=True))
          .order_by('conferido_em'))
    total = qs.count()
    return [{
        'pedido_id': p.id, 'tipo': p.tipo, 'numero_externo': p.numero_externo,
        'nf_numero': p.nf_numero if p.tipo == Pedido.Tipo.PEDIDO else p.numero_externo,
        'cliente': p.cliente, 'volumes': p.n_vol, 'conferido_em': p.conferido_em,
        'em_cotacao': p.em_cotacao,
    } for p in qs[:limite]], total


def resumo(emb: EmbarqueSepara, com_pendentes: bool = True, empresas=None) -> dict:
    notas = [serializar_nota(n) for n in emb.notas.select_related('pedido').order_by('incluida_em')]
    pend, n_pend = pendentes(emb, empresas=empresas) if com_pendentes and emb.status == EmbarqueSepara.Status.ABERTO else ([], 0)
    conta = {k: sum(1 for n in notas if n['situacao'] == k) for k in ('ok', 'falta', 'sobra', 'sem_referencia')}
    return {
        'embarque': serializar_embarque(emb),
        'notas': notas,
        'pendentes': pend,
        'pendentes_total': n_pend,
        'totais': {
            'notas': len(notas), **conta,
            'sem_conferencia': sum(1 for n in notas if n['sem_conferencia']),
            'volumes_lidos': sum(n['lidos'] for n in notas),
            'volumes_esperados': sum(n['esperados'] or 0 for n in notas),
        },
        'embarques_senior': sorted({n['embarque_senior'] for n in notas if n['embarque_senior']}),
    }


def serializar_embarque(emb: EmbarqueSepara) -> dict:
    return {
        'id': emb.id, 'numero': emb.numero, 'status': emb.status, 'status_label': emb.get_status_display(),
        'codtra': emb.codtra, 'transportadora': emb.transportadora, 'placa': emb.placa,
        'motorista': emb.motorista, 'observacao': emb.observacao,
        'criado_em': emb.criado_em, 'criado_por': emb.criado_por.username if emb.criado_por else None,
        'fechado_em': emb.fechado_em, 'fechado_por': emb.fechado_por.username if emb.fechado_por else None,
        'divergencias_no_fechamento': emb.divergencias_no_fechamento,
    }


# ---------------------------------------------------------------------------
# Abrir / fechar
# ---------------------------------------------------------------------------

def criar(usuario, codtra: str, transportadora: str, placa: str = '', motorista: str = '', observacao: str = '') -> EmbarqueSepara:
    for _ in range(5):
        try:
            with transaction.atomic():
                numero = (EmbarqueSepara.objects.aggregate(m=Max('numero'))['m'] or 0) + 1
                return EmbarqueSepara.objects.create(
                    empresa_id=empresa_unica(usuario),     # None = fica com a da primeira nota
                    numero=numero, codtra=codtra, transportadora=transportadora[:255], placa=placa[:20].upper(),
                    motorista=motorista[:120], observacao=observacao, criado_por=usuario)
        except IntegrityError:   # dois abrindo ao mesmo tempo: tenta o número seguinte
            continue
    raise Recusa('numero', 'Não foi possível numerar o embarque. Tente de novo.')


def divergencias(dados: dict) -> list[str]:
    linhas = []
    for n in dados['notas']:
        rot = f"{'NF' if n['tipo'] == 'nota_fiscal' else 'Pedido'} {n['numero_externo']}"
        if n['situacao'] == 'falta':
            linhas.append(f"{rot}: faltam {n['esperados'] - n['lidos']} volume(s) ({n['lidos']} de {n['esperados']})")
        elif n['situacao'] == 'sobra':
            linhas.append(f"{rot}: sobram {n['lidos'] - n['esperados']} leitura(s) ({n['lidos']} de {n['esperados']})")
        elif n['situacao'] == 'sem_referencia':
            linhas.append(f"{rot}: sem quantidade de referência ({n['lidos']} volume(s) contados)")
    if dados['pendentes_total']:
        linhas.append(f"{dados['pendentes_total']} nota(s) conferida(s) desta transportadora ficaram fora do embarque")
    return linhas


def fechar(emb: EmbarqueSepara, usuario, confirmar: bool) -> dict:
    """Com falta/sobra ou nota da transportadora de fora, só fecha confirmando."""
    if emb.status != EmbarqueSepara.Status.ABERTO:
        raise Recusa('embarque_fechado', f'O embarque {emb.numero} já está {emb.get_status_display().lower()}.')
    dados = resumo(emb, empresas=empresas_de(usuario))
    if not dados['notas']:
        raise Recusa('vazio', 'Nenhuma nota bipada neste embarque.')
    div = divergencias(dados)
    if div and not confirmar:
        return {'fechado': False, 'precisa_confirmar': True, 'divergencias': div}
    with transaction.atomic():
        emb.status = EmbarqueSepara.Status.FECHADO
        emb.fechado_em = timezone.now()
        emb.fechado_por = usuario
        emb.divergencias_no_fechamento = div
        emb.save(update_fields=['status', 'fechado_em', 'fechado_por', 'divergencias_no_fechamento'])
        PedidoLog.objects.bulk_create([PedidoLog(
            pedido_id=n['pedido_id'], usuario=usuario, acao='embarque_separa_fechado',
            payload={'embarque': emb.numero, 'transportadora': emb.transportadora, 'placa': emb.placa,
                     'lidos': n['lidos'], 'esperados': n['esperados'], 'situacao': n['situacao']},
        ) for n in dados['notas']])
    logger.info('embarque %s fechado: %d nota(s), %d divergência(s)', emb.numero, len(dados['notas']), len(div))
    return {'fechado': True, 'divergencias': div}


def reabrir(emb: EmbarqueSepara) -> None:
    if emb.status != EmbarqueSepara.Status.FECHADO:
        raise Recusa('nao_fechado', 'Só embarque fechado pode ser reaberto.')
    emb.status = EmbarqueSepara.Status.ABERTO
    emb.fechado_em = None
    emb.fechado_por = None
    emb.save(update_fields=['status', 'fechado_em', 'fechado_por'])


def cancelar(emb: EmbarqueSepara) -> None:
    if emb.status != EmbarqueSepara.Status.ABERTO:
        raise Recusa('nao_aberto', 'Só embarque aberto pode ser cancelado.')
    emb.status = EmbarqueSepara.Status.CANCELADO
    emb.save(update_fields=['status'])


def transportadoras_com_notas(empresas=None) -> list[dict]:
    """Transportadoras com notas conferidas esperando embarque (para abrir o embarque)."""
    from apps.core.empresas import restringir_ids
    rows = (restringir_ids(Pedido.objects.all(), empresas).filter(status=S.CONFERIDO).exclude(codtra='')
            .exclude(embarques_separa__embarque__status__in=[EmbarqueSepara.Status.ABERTO, EmbarqueSepara.Status.FECHADO])
            .values('codtra', 'transportadora').annotate(n=Count('id')).order_by('-n', 'transportadora'))
    return [{'codtra': r['codtra'], 'transportadora': r['transportadora'], 'notas': r['n']} for r in rows]
