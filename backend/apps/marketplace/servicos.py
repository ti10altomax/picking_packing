"""Entrada e liberação da nota do e-commerce (2026-12-23).

Caminho da nota de empresa com `Empresa.entrada_marketplace`:
  1. o sync do Senior cria a nota JÁ SEGURA (`Pedido.aguardando_etiqueta`);
  2. `registrar_entrada` a põe Selecionada na sequência automática do dia e abre o
     acompanhamento (`EnvioMarketplace`) com o número do pedido lido da observação da nota;
  3. a tarefa `avancar_envios` (apps/marketplace/fluxo.py) anda os passos no marketplace;
  4. `liberar` desmarca `aguardando_etiqueta` quando a etiqueta está guardada — só então o
     conferente consegue pegar a nota.

Regra de segurança: a nota de VENDA nasce segura e só `liberar` solta. Qualquer falha no meio
deixa a nota segura, com o motivo à vista. A única outra saída é a nota que o Senior diz que
NÃO é de venda (devolução, perda — `_entrada_sem_venda`): ela não tem pedido nem etiqueta a
esperar. Tipo de nota desconhecido conta como venda.
"""
import logging

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.pedidos.models import Pedido, PedidoLog, Sequencia

from . import canais
from .models import EnvioMarketplace

logger = logging.getLogger(__name__)

# Marketplaces com que o Separa já sabe falar: canal → módulo (contrato em fluxo.py).
INTEGRACOES = {
    canais.SHOPEE: 'apps.shopee.envio',
}


TIPNFS_VENDA = 1   # E140NFV.tipnfs: 1 = nota de venda; 0 = entrada (devolução); 4 = outras saídas (perda)…


def _dados_da_nota(pedido) -> tuple[str, bool]:
    """Lê no Senior a observação da nota (onde está o número do pedido do marketplace) e se
    ela é nota de VENDA. Tipo desconhecido conta como venda — a nota fica segura."""
    from apps.core.empresas import codemp_de
    from apps.senior import oracle
    linhas = oracle.fetch(oracle.sql(oracle.QUERY_OBSERVACAO_NF, codemp_de(pedido)),
                          [pedido.codfil, pedido.codsnf, int(pedido.numero_externo)])
    if not linhas:
        return '', True
    tipo = linhas[0].get('tipnfs')
    return str(linhas[0].get('obsnfv') or ''), (tipo is None or int(tipo) == TIPNFS_VENDA)


def sequencia_do_dia(empresa_id, dia=None) -> Sequencia:
    """A sequência automática da empresa para o dia (cria se ainda não existe).

    Uma por dia, e não uma só para sempre: a tela da sequência carrega todos os documentos
    de uma vez (lição de 24/11 — nenhuma lista manda "tudo")."""
    dia = dia or timezone.localdate()
    for _ in range(5):
        seq = Sequencia.objects.filter(empresa_id=empresa_id, entrada_automatica=dia).first()
        if seq is not None:
            return seq
        try:
            with transaction.atomic():
                # o número é único entre todas as empresas (o Pátio cria ao mesmo tempo)
                numero = (Sequencia.objects.aggregate(m=Max('numero'))['m'] or 0) + 1
                return Sequencia.objects.create(
                    numero=numero, empresa_id=empresa_id, entrada_automatica=dia,
                    descricao=f'E-commerce {dia:%d/%m}',
                )
        except IntegrityError:
            continue   # outro processo criou a do dia, ou pegou o número: tenta de novo
    raise RuntimeError('não consegui criar a sequência automática do dia')


def _motivo_inicial(numero: str, canal: str) -> str:
    P = EnvioMarketplace.Parada
    if not numero:
        return P.SEM_NUMERO
    if not canal:
        return P.CANAL_DESCONHECIDO
    if canal not in INTEGRACOES:
        return P.SEM_INTEGRACAO
    return P.NENHUMA


def registrar_entrada(pedido, observacao=None, venda=True) -> EnvioMarketplace:
    """Põe a nota recém-importada na sequência do dia e abre o acompanhamento do envio.

    Pode ser chamada de novo sem dano (a tarefa completa o que o sync não conseguiu).
    `observacao`: a da nota, se quem chama já tem; senão ela e o tipo da nota são lidos no
    Senior — se o Senior estiver fora a exceção sobe e a nota continua segura, sem sequência,
    até a próxima vez.

    Nota que NÃO é de venda (devolução do comprador, perda): não tem pedido nem etiqueta a
    esperar — fica Pendente, solta, fora da sequência automática, como em qualquer empresa.
    """
    if observacao is None:
        observacao, venda = _dados_da_nota(pedido)
    numero = canais.numero_do_pedido(observacao)
    canal = canais.palpite(numero)
    parada = _motivo_inicial(numero, canal)
    if not venda and not numero:
        return _entrada_sem_venda(pedido)

    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
        envio, criado = EnvioMarketplace.objects.get_or_create(
            pedido=pedido,
            defaults={'canal': canal, 'numero_pedido': numero, 'parada': parada,
                      'detalhe': EnvioMarketplace.Parada(parada).label if parada else ''},
        )
        campos = []
        if not pedido.aguardando_etiqueta and not envio.liberada_em:
            pedido.aguardando_etiqueta = True      # nunca solta por omissão
            campos.append('aguardando_etiqueta')
        if pedido.status == Pedido.Status.PENDENTE:
            pedido.status = Pedido.Status.SELECIONADO
            pedido.selecionado_em = timezone.now()
            campos += ['status', 'selecionado_em']
        seq = None
        if pedido.status == Pedido.Status.SELECIONADO and pedido.sequencia_id is None:
            seq = sequencia_do_dia(pedido.empresa_id)
            pedido.sequencia = seq
            campos.append('sequencia')
            if seq.status == Sequencia.Status.CONCLUIDA:
                # a do dia já tinha fechado e chegou mais nota: reabre
                seq.status = Sequencia.Status.EM_ANDAMENTO
                seq.concluida_em = None
                seq.save(update_fields=['status', 'concluida_em'])
        if campos:
            pedido.save(update_fields=campos)
        if criado:
            PedidoLog.objects.create(
                pedido=pedido, usuario=None, acao='marketplace_entrada',
                payload={'canal': canal, 'pedido_marketplace': numero, 'parada': parada,
                         'sequencia_id': seq.id if seq else pedido.sequencia_id,
                         'numero': seq.numero if seq else None},
            )
    return envio


def _entrada_sem_venda(pedido) -> EnvioMarketplace:
    with transaction.atomic():
        pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
        P = EnvioMarketplace.Parada
        envio, criado = EnvioMarketplace.objects.get_or_create(
            pedido=pedido, defaults={'parada': P.NAO_E_VENDA, 'detalhe': P.NAO_E_VENDA.label})
        # só solta o que este mesmo caminho classificou e que ninguém mexeu ainda
        if (envio.parada == P.NAO_E_VENDA and pedido.aguardando_etiqueta
                and pedido.status == Pedido.Status.PENDENTE):
            pedido.aguardando_etiqueta = False
            pedido.save(update_fields=['aguardando_etiqueta'])
        if criado:
            PedidoLog.objects.create(pedido=pedido, usuario=None, acao='marketplace_entrada',
                                     payload={'canal': '', 'pedido_marketplace': '', 'parada': P.NAO_E_VENDA})
    return envio


def completar_entradas(limite=200) -> int:
    """Notas seguras que ficaram sem acompanhamento (o sync falhou no meio) → tenta de novo."""
    feitas = 0
    pendentes = (Pedido.objects
                 .filter(aguardando_etiqueta=True, envio_marketplace__isnull=True)
                 .order_by('id')[:limite])
    for pedido in pendentes:
        try:
            registrar_entrada(pedido)
            feitas += 1
        except Exception:
            logger.exception(f'marketplace: entrada de {pedido} ainda não completada', extra={'pedido': pedido.id})
    return feitas


def liberar(envio: EnvioMarketplace, *, origem='etiqueta') -> bool:
    """Solta a nota de venda para conferência (o único lugar que faz isso).

    Só solta com a etiqueta guardada. Devolve True se soltou agora."""
    with transaction.atomic():
        envio = EnvioMarketplace.objects.select_for_update().get(pk=envio.pk)
        pedido = Pedido.objects.select_for_update().get(pk=envio.pedido_id)
        if not envio.etiqueta or not envio.etiqueta_baixada_em:
            raise ValueError('sem etiqueta guardada: a nota não pode ser liberada')
        if not pedido.aguardando_etiqueta:
            return False
        agora = timezone.now()
        pedido.aguardando_etiqueta = False
        pedido.save(update_fields=['aguardando_etiqueta'])
        envio.etapa = EnvioMarketplace.Etapa.PRONTA
        envio.parada = ''
        envio.detalhe = ''
        envio.liberada_em = agora
        envio.proxima_tentativa_em = None
        envio.save(update_fields=['etapa', 'parada', 'detalhe', 'liberada_em', 'proxima_tentativa_em', 'atualizado_em'])
        PedidoLog.objects.create(
            pedido=pedido, usuario=None, acao='marketplace_liberada',
            payload={'canal': envio.canal, 'pedido_marketplace': envio.numero_pedido,
                     'rastreio': envio.rastreio, 'origem': origem},
        )
    return True


MENSAGEM_AGUARDANDO = 'aguardando a etiqueta do marketplace — ainda não pode ser conferida'


def resumo(pedido) -> dict | None:
    """O que as telas mostram do envio de um documento (None = documento sem marketplace).
    Quem lista em lote deve trazer `select_related('envio_marketplace')`."""
    try:
        envio = pedido.envio_marketplace
    except EnvioMarketplace.DoesNotExist:
        return None
    return {
        'canal': envio.canal,
        'canal_label': envio.get_canal_display(),
        'pedido': envio.numero_pedido,
        'etapa': envio.etapa,
        'etapa_label': envio.get_etapa_display(),
        'parada': envio.parada,
        'parada_label': envio.get_parada_display() if envio.parada else '',
        'detalhe': envio.detalhe,
        'rastreio': envio.rastreio,
        'tem_etiqueta': bool(envio.etiqueta_baixada_em),
        'liberada_em': envio.liberada_em,
    }
