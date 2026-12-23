"""Serviço de impressão das etiquetas de volume (ponto 7 da diretoria, 2026-10-07).

Regras fixas (decididas com o usuário em 2026-10-07):
  - imprime quando o pedido vira **Conferido** (no caso de sobra, isso é no
    fechamento pelo Sup. Pátio);
  - **só imprime se já tiver transportadora** — sem ela o pedido fica em
    "Etiquetas pendentes" e o beat `monitorar_cancelamentos` dispara a impressão
    automática quando o Senior preencher;
  - desde 2026-10-27, **só imprime pedido já faturado** (NF vinculada pela E140IPV,
    `Pedido.nf_*`) — regra ligável em `Configuracao.etiqueta_exige_nf` (default
    `sim`); o beat `vincular_nfs_pedidos` dispara a automática quando a NF chega.
    Documento do tipo NF já é a nota e não é afetado;
  - desde 2026-11-09, **só imprime se a quantidade de volumes do Separa for igual à da
    NF** (`Pedido.nf_volumes` = E140NFV.qtdemb) — diferente, o pedido fica em Etiquetas
    pendentes até a carta de correção ajustar a nota (a CC-e dispara a impressão quando
    iguala). Regra ligável em `Configuracao.etiqueta_exige_volumes` (default `sim`);
    NF sem `qtdemb` conhecido ainda não bloqueia;
  - reimpressão sempre disponível depois (web e mobile).

Ninguém sabe ainda como vai imprimir (quantas impressoras, onde). Por isso o
"o quê" (`etiqueta.py` + `zpl.py`) é separado do "por onde": Zebra de rede,
agente USB (`PrintJob`, módulo congelado reaproveitado) ou navegador (página
HTML 10x15 no frontend). A impressora padrão e o liga/desliga da impressão
automática ficam em `Configuracao`.
"""
import datetime as dt
import logging

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from apps.core import empresas as regras_empresa   # etiqueta de volume por empresa (2026-12-18)
from apps.core.models import Configuracao
from apps.etiquetas.printer import enviar_para_rede  # cliente TCP 9100 (congelado, reaproveitado)

# Vai na frente de todo envio direto pela rede, igual ao agente USB 1.0.2 (2026-11-19). `~JX` cancela
# um formato ZPL parcial preso no buffer da Zebra — preso, ela engole todo ^XA…^XZ em silêncio
# com a luz verde (visto em 13/11 na GC420t que agora está no servidor de impressão 172.18.18.230).
# Sem formato preso, não faz nada.
PREFIXO_ZPL = b'~JX\r\n'
from apps.pedidos.models import Impressora, Pedido, PedidoLog, PrintJob

from .etiqueta import dados_etiquetas, filtrar_volumes, formatar_volumes, normalizar_modelo
from .models import ImpressaoEtiqueta, ImpressoraUsuario
from .zpl import gerar_zpl

logger = logging.getLogger(__name__)


class ErroImpressao(Exception):
    def __init__(self, codigo: str, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------

def impressora_padrao() -> Impressora | None:
    valor = Configuracao.obter(Configuracao.Chave.IMPRESSORA_PADRAO)
    if not valor or not str(valor).isdigit():
        return None
    return Impressora.objects.filter(pk=int(valor), ativa=True).first()


def impressora_do_usuario(usuario) -> Impressora | None:
    """Impressora de etiquetas do conferente (2026-11-26), se ele tem uma e ela está ativa."""
    if usuario is None:
        return None
    pref = ImpressoraUsuario.objects.select_related('impressora').filter(usuario=usuario).first()
    return pref.impressora if pref and pref.impressora.ativa else None


def definir_impressora_usuario(usuario, impressora: Impressora | None, por=None) -> None:
    """Grava (ou, com None, apaga) a impressora do usuário."""
    if impressora is None:
        ImpressoraUsuario.objects.filter(usuario=usuario).delete()
        return
    ImpressoraUsuario.objects.update_or_create(
        usuario=usuario, defaults={'impressora': impressora, 'definido_por': por})


def trocar_impressora_usuarios(de: Impressora, para: Impressora, por=None) -> int:
    """Impressora parada: passa de uma vez todo mundo que imprime em `de` para `para`."""
    return ImpressoraUsuario.objects.filter(impressora=de).update(impressora=para, definido_por=por)


def impressao_automatica_ligada() -> bool:
    return Configuracao.obter(Configuracao.Chave.ETIQUETA_AUTOMATICA) != 'nao'


def modelo_etiqueta() -> str:
    """Modelo configurado (`padrao` | `compacta`) — ver `etiqueta.MODELOS`."""
    return normalizar_modelo(Configuracao.obter(Configuracao.Chave.ETIQUETA_MODELO))


def etiqueta_exige_nf() -> bool:
    """Pedido só imprime depois de faturado (NF vinculada)? Default sim (2026-10-27)."""
    return Configuracao.obter(Configuracao.Chave.ETIQUETA_EXIGE_NF) != 'nao'


def etiqueta_exige_volumes() -> bool:
    """Só imprime com volumes do Separa iguais aos da NF (`qtdemb`)? Default sim (2026-11-09)."""
    return Configuracao.obter(Configuracao.Chave.ETIQUETA_EXIGE_VOLUMES) != 'nao'


def _janela_dias() -> int:
    try:
        return max(int(Configuracao.obter(Configuracao.Chave.JANELA_SYNC_DIAS)), 1)
    except (TypeError, ValueError):
        return 5


# ---------------------------------------------------------------------------
# Elegibilidade
# ---------------------------------------------------------------------------

def etiqueta_marketplace(pedido: Pedido) -> dict | None:
    """Documento do e-commerce com a etiqueta do marketplace guardada (2026-12-23): é ELA que
    sai na impressora, no lugar da etiqueta de volume — `{canal, canal_label, formato}`; None =
    documento comum. Sem consulta para empresa que usa a etiqueta de volume e não tem a entrada
    do marketplace (a Altomax)."""
    if not regras_empresa.pode_ter_etiqueta_marketplace(pedido.empresa_id):
        return None
    from apps.marketplace.etiqueta import guardada   # lazy: evita ciclo
    return guardada(pedido)


def _verificar_marketplace(pedido: Pedido, mkt: dict) -> None:
    """As regras da etiqueta do marketplace: só depois de conferir, e só se o arquivo serve para
    a impressora. Transportadora, NF, volumes e cotação são regras da etiqueta de volume — aqui
    não valem (a nota do e-commerce nem tem transportadora no Senior)."""
    if pedido.status == Pedido.Status.CANCELADO:
        raise ErroImpressao('pedido_cancelado', 'documento cancelado no Senior — não imprime etiqueta')
    conferido = pedido.status == Pedido.Status.CONFERIDO or (
        pedido.status == Pedido.Status.EMBARCADO and pedido.status_anterior == Pedido.Status.CONFERIDO)
    if not conferido:
        raise ErroImpressao(
            'nao_conferido',
            f'etiqueta só depois da conferência concluída (status atual: "{pedido.get_status_display()}")',
        )
    from apps.marketplace.etiqueta import FORMATOS_SEM_ZPL
    if mkt['formato'] in FORMATOS_SEM_ZPL:
        raise ErroImpressao('etiqueta_sem_zpl', FORMATOS_SEM_ZPL[mkt['formato']])


def verificar_elegivel(pedido: Pedido, *, exige_nf: bool | None = None,
                       exige_volumes: bool | None = None, qtd_volumes: int | None = None) -> None:
    """Levanta ErroImpressao se o pedido não pode ter etiqueta agora.

    `exige_nf`/`exige_volumes` permitem passar a configuração já lida (listas); None = lê
    agora. `qtd_volumes` = volumes com itens já contados (evita a query por linha).
    A NF é checada antes da transportadora: quando a regra está ligada, é ela
    que falta de verdade — e a transportadora costuma chegar junto com a nota.
    Por último os volumes: só comparáveis com NF e `qtdemb` conhecidos.
    """
    # Etiqueta do marketplace guardada (2026-12-23): o documento imprime ELA, com regras próprias
    mkt = etiqueta_marketplace(pedido)
    if mkt is not None:
        _verificar_marketplace(pedido, mkt)
        return
    # Etiqueta de volume é por empresa (2026-12-18): empresa com ela desligada não imprime em
    # nenhuma situação — vem antes de tudo, é o motivo que a tela tem que mostrar.
    if not regras_empresa.imprime_etiqueta(pedido.empresa_id):
        raise ErroImpressao('empresa_sem_etiqueta', regras_empresa.MENSAGEM_SEM_ETIQUETA)
    if pedido.status == Pedido.Status.CANCELADO:
        raise ErroImpressao('pedido_cancelado', 'documento cancelado no Senior — não imprime etiqueta')
    # Embarcado que passou pela conferência ainda pode reimprimir (etiqueta perdida no
    # transporte); o que embarcou sem conferir não tem volumes.
    conferido = pedido.status == Pedido.Status.CONFERIDO or (
        pedido.status == Pedido.Status.EMBARCADO and pedido.status_anterior == Pedido.Status.CONFERIDO)
    if not conferido:
        raise ErroImpressao(
            'nao_conferido',
            f'etiqueta só depois da conferência concluída (status atual: "{pedido.get_status_display()}")',
        )
    # Em cotação de frete (2026-11-26): a transportadora da nota vai mudar — nada de etiqueta
    # com a transportadora errada. Vem antes dos outros motivos: é o que a tela precisa mostrar.
    if pedido.em_cotacao:
        from apps.pedidos.cotacao import MENSAGEM_BLOQUEIO
        raise ErroImpressao('em_cotacao', MENSAGEM_BLOQUEIO)
    if exige_nf is None:
        exige_nf = etiqueta_exige_nf()
    if exige_nf and pedido.identificacao_nf is None:
        raise ErroImpressao(
            'sem_nf',
            'pedido ainda sem nota fiscal emitida no Senior — a etiqueta fica pendente até faturar',
        )
    if not (pedido.transportadora or '').strip() and not retira_na_nota(pedido):
        raise ErroImpressao(
            'sem_transportadora',
            'documento ainda sem transportadora no Senior — a etiqueta fica pendente até ela chegar',
        )
    if exige_volumes is None:
        exige_volumes = etiqueta_exige_volumes()
    if exige_volumes and pedido.identificacao_nf is not None and pedido.nf_volumes is not None:
        if qtd_volumes is None:
            qtd_volumes = qtd_volumes_com_itens(pedido)
        if qtd_volumes != pedido.nf_volumes:
            raise ErroImpressao(
                'volumes_divergentes',
                f'a NF está com {pedido.nf_volumes} volume(s) e a conferência fechou {qtd_volumes} — '
                'corrija os volumes da nota (carta de correção) antes de imprimir',
            )


def retira_na_nota(pedido: Pedido) -> bool:
    """Nota com frete FOB (E140NFV.CIFFOB = F, cliente retira) — a etiqueta sai sem
    transportadora, com "RETIRA" no lugar dela (2026-12-04). Exige a nota: NF documento ou
    pedido já faturado (o frete segue a nota pelo `monitorar_cancelamentos`/`nf_vinculo`)."""
    return pedido.frete == Pedido.Frete.FOB and pedido.identificacao_nf is not None


def _q_retira_na_nota() -> Q:
    return Q(frete=Pedido.Frete.FOB) & (Q(tipo=Pedido.Tipo.NOTA_FISCAL) | Q(nf_numero__gt=''))


def motivo_bloqueio(pedido: Pedido, *, exige_nf: bool | None = None,
                    exige_volumes: bool | None = None, qtd_volumes: int | None = None) -> dict | None:
    try:
        verificar_elegivel(pedido, exige_nf=exige_nf, exige_volumes=exige_volumes, qtd_volumes=qtd_volumes)
    except ErroImpressao as e:
        return {'codigo': e.codigo, 'mensagem': e.mensagem}
    return None


def filtro_pronta() -> Q:
    """Q equivalente a `motivo_bloqueio(p) is None` num queryset de Conferidos anotado por
    `anotar_volumes` (contagens do painel Agora; `pendentes_qs` já vem anotado)."""
    q = (Q(transportadora__gt='') | _q_retira_na_nota()) & Q(em_cotacao=False)
    if etiqueta_exige_nf():
        q &= Q(tipo=Pedido.Tipo.NOTA_FISCAL) | Q(nf_numero__gt='')
    if etiqueta_exige_volumes():
        q &= Q(nf_volumes__isnull=True) | Q(nf_volumes=F('n_volumes'))
    return q


def anotar_volumes(qs):
    """`n_volumes` = volumes com itens (o que `qtd_volumes_com_itens` conta, em SQL)."""
    return qs.annotate(n_volumes=Count('volumes', filter=Q(volumes__itens__isnull=False), distinct=True))


# ---------------------------------------------------------------------------
# Impressão
# ---------------------------------------------------------------------------

def _registrar(pedido, *, canal, status, impressora=None, qtd=0, automatica=False,
               usuario=None, erro='', print_job=None, volumes=None, marketplace=None) -> ImpressaoEtiqueta:
    reg = ImpressaoEtiqueta.objects.create(
        pedido=pedido, impressora=impressora, canal=canal, status=status,
        qtd_etiquetas=qtd, automatica=automatica, usuario=usuario, erro=erro, print_job=print_job,
        volumes=volumes or None,
    )
    acao = {
        ImpressaoEtiqueta.Status.OK: 'etiqueta_impressa',
        ImpressaoEtiqueta.Status.NA_FILA: 'etiqueta_enfileirada',
    }.get(status, 'etiqueta_erro')
    payload = {
        'canal': canal, 'modelo': modelo_etiqueta(),
        'impressora': impressora.nome if impressora else None,
        'impressora_id': impressora.id if impressora else None,
        'qtd_etiquetas': qtd, 'automatica': automatica, 'erro': erro or None,
        'volumes': formatar_volumes(volumes) or None,
    }
    if marketplace:      # etiqueta do marketplace, não a de volume (2026-12-23)
        payload['modelo'] = 'marketplace'
        payload['marketplace'] = marketplace
    PedidoLog.objects.create(pedido=pedido, usuario=usuario, acao=acao, payload=payload)
    return reg


def imprimir(pedido: Pedido, *, impressora: Impressora | None = None, canal: str | None = None,
             usuario=None, automatica: bool = False, volumes: list[int] | None = None) -> ImpressaoEtiqueta:
    """Gera e despacha as etiquetas do pedido.

    - `impressora` de rede → ZPL direto na porta TCP;
    - `impressora` USB → `PrintJob` para o agente puxar;
    - `canal='navegador'` → só registra (o HTML já foi impresso pelo usuário).
    Erros de rede viram registro `erro` (não levantam) para o histórico mostrar.
    `volumes` (2026-11-19) = números dos volumes a (re)imprimir (`etiqueta.ler_volumes`); None = todos.
    Documento com a etiqueta do marketplace guardada (2026-12-23): sai ela, como veio, e `volumes`
    não vale (é uma etiqueta por pedido do marketplace).
    """
    mkt = etiqueta_marketplace(pedido)
    if mkt is not None:
        return _imprimir_marketplace(pedido, mkt, impressora=impressora, canal=canal,
                                     usuario=usuario, automatica=automatica)
    completar_dados_nf(pedido)
    verificar_elegivel(pedido)
    dados = dados_etiquetas(pedido, modelo_etiqueta())
    if not dados['etiquetas']:
        raise ErroImpressao('sem_volumes', 'pedido sem volume com itens — nada para imprimir')
    if volumes and set(volumes) == set(range(1, dados['total_volumes'] + 1)):
        volumes = None   # escolheu todos: registra como impressão completa
    try:
        filtrar_volumes(dados, volumes)
    except ValueError as e:
        raise ErroImpressao('volumes_invalidos', str(e))
    qtd = len(dados['etiquetas'])
    extra = {'volumes': volumes}

    if canal == ImpressaoEtiqueta.Canal.NAVEGADOR:
        return _registrar(
            pedido, canal=ImpressaoEtiqueta.Canal.NAVEGADOR, status=ImpressaoEtiqueta.Status.OK,
            qtd=qtd, automatica=False, usuario=usuario, **extra,
        )
    if impressora is None:
        raise ErroImpressao('sem_impressora', 'informe a impressora ou use o navegador')
    if not impressora.ativa:
        raise ErroImpressao('impressora_inativa', f'impressora "{impressora.nome}" está desativada')

    zpl = gerar_zpl(
        dados, dpi=impressora.dpi or 203,
        largura_mm=impressora.largura_mm or 100, altura_mm=impressora.altura_mm or 150,
    ).encode('latin-1', errors='replace')
    return _despachar(pedido, impressora, zpl, qtd=qtd, automatica=automatica, usuario=usuario, **extra)


def _imprimir_marketplace(pedido: Pedido, mkt: dict, *, impressora, canal, usuario, automatica) -> ImpressaoEtiqueta:
    """A etiqueta do marketplace para a impressora escolhida — os bytes que o marketplace
    mandou, sem mexer. Não há página do navegador para ela (não é o Separa que desenha)."""
    from apps.marketplace import etiqueta as etiqueta_mkt
    verificar_elegivel(pedido)
    if canal == ImpressaoEtiqueta.Canal.NAVEGADOR:
        raise ErroImpressao('so_impressora', 'a etiqueta do marketplace só sai numa impressora de etiquetas — escolha uma')
    if impressora is None:
        raise ErroImpressao('sem_impressora', 'escolha a impressora da etiqueta do marketplace')
    if not impressora.ativa:
        raise ErroImpressao('impressora_inativa', f'impressora "{impressora.nome}" está desativada')
    try:
        zpl, qtd = etiqueta_mkt.extrair_zpl(etiqueta_mkt.arquivo_guardado(pedido))
    except etiqueta_mkt.SemZpl as e:
        raise ErroImpressao('etiqueta_sem_zpl', e.motivo)
    return _despachar(pedido, impressora, zpl, qtd=qtd, automatica=automatica, usuario=usuario,
                      marketplace=mkt['canal'] or 'marketplace')


def _despachar(pedido: Pedido, impressora: Impressora, zpl: bytes, *, qtd, automatica, usuario,
               **extra) -> ImpressaoEtiqueta:
    """Manda o ZPL pronto para a impressora (rede: porta TCP; USB: fila do agente) e registra."""
    if impressora.tipo_conexao == Impressora.TipoConexao.REDE:
        if not impressora.ip:
            return _registrar(
                pedido, canal=ImpressaoEtiqueta.Canal.REDE, status=ImpressaoEtiqueta.Status.ERRO,
                impressora=impressora, qtd=qtd, automatica=automatica, usuario=usuario,
                erro='impressora sem IP cadastrado', **extra,
            )
        try:
            enviar_para_rede(impressora.ip, impressora.porta or 9100, PREFIXO_ZPL + zpl)
        except OSError as e:
            logger.warning(f'etiqueta {pedido}: falha TCP {impressora.ip}:{impressora.porta} — {e}')
            return _registrar(
                pedido, canal=ImpressaoEtiqueta.Canal.REDE, status=ImpressaoEtiqueta.Status.ERRO,
                impressora=impressora, qtd=qtd, automatica=automatica, usuario=usuario,
                erro=f'sem resposta em {impressora.ip}:{impressora.porta} ({e})', **extra,
            )
        return _registrar(
            pedido, canal=ImpressaoEtiqueta.Canal.REDE, status=ImpressaoEtiqueta.Status.OK,
            impressora=impressora, qtd=qtd, automatica=automatica, usuario=usuario, **extra,
        )

    # USB via agente: enfileira; o agente local (agente/separa_agente.py) puxa em
    # /etiquetas/agents/jobs/ e confirma em .../ack/. Fica `na_fila` até o ack
    # (`confirmar_job`, via signal do PrintJob) — desde 2026-11-11; antes contava `ok` aqui.
    with transaction.atomic():
        job = PrintJob.objects.create(impressora=impressora, conteudo=zpl)
        return _registrar(
            pedido, canal=ImpressaoEtiqueta.Canal.AGENTE, status=ImpressaoEtiqueta.Status.NA_FILA,
            impressora=impressora, qtd=qtd, automatica=automatica, usuario=usuario, print_job=job,
            **extra,
        )


def confirmar_job(job: PrintJob) -> ImpressaoEtiqueta | None:
    """Fecha o registro `na_fila` ligado ao `PrintJob` conforme o ack do agente USB:
    `retirado` → `ok` (etiqueta impressa de verdade), `erro` → `erro` (o pedido volta para
    Gestão → Etiquetas com o motivo). Chamado pelo signal de `PrintJob` (apps/impressao/signals.py)
    porque a view `ack_job` é do módulo congelado e não é alterada. Idempotente."""
    if job.status == PrintJob.Status.PENDENTE:
        return None
    reg = (
        ImpressaoEtiqueta.objects
        .filter(print_job=job, status=ImpressaoEtiqueta.Status.NA_FILA)
        .select_related('pedido', 'impressora')
        .first()
    )
    if reg is None:
        return None
    ok = job.status == PrintJob.Status.RETIRADO
    reg.status = ImpressaoEtiqueta.Status.OK if ok else ImpressaoEtiqueta.Status.ERRO
    reg.erro = '' if ok else (job.erro or 'o agente devolveu erro sem detalhe')
    reg.save(update_fields=['status', 'erro'])
    agente = None
    if reg.impressora and reg.impressora.agent_id:
        from apps.pedidos.models import PrintAgent
        agente = PrintAgent.objects.filter(token=reg.impressora.agent_id).values_list('hostname', flat=True).first()
    PedidoLog.objects.create(
        pedido=reg.pedido, usuario=None,
        acao='etiqueta_impressa' if ok else 'etiqueta_erro',
        payload={
            'canal': reg.canal, 'impressora': reg.impressora.nome if reg.impressora else None,
            'impressora_id': reg.impressora_id, 'qtd_etiquetas': reg.qtd_etiquetas,
            'automatica': reg.automatica, 'agente': agente, 'print_job_id': job.id,
            'erro': reg.erro or None, 'volumes': formatar_volumes(reg.volumes) or None,
        },
    )
    logger.info(
        f'etiqueta {reg.pedido}: agente {agente or "?"} {"imprimiu" if ok else "falhou"} o job {job.id}'
        + ('' if ok else f' — {reg.erro}'),
        extra={'pedido': reg.pedido_id, 'print_job': job.id},
    )
    return reg


def completar_dados_nf(pedido: Pedido) -> bool:
    """NF conhecida mas sem chave do DANFE ou volumes lidos (vínculo anterior a 2026-11-09,
    Conferido fora da janela do beat, DANFE transmitido depois): relê no Senior na hora, para
    a barra do DANFE e a regra dos volumes valerem já nesta etiqueta — vale para a Zebra, o
    ZPL e a página do navegador. Oracle fora → segue com o que tem. True = algo mudou."""
    if pedido.identificacao_nf is None or (pedido.nf_volumes is not None and pedido.nf_chave):
        return False
    from apps.pedidos.nf_vinculo import atualizar_nf_senior  # lazy: evita ciclo
    try:
        return atualizar_nf_senior(pedido)
    except Exception as e:
        logger.warning(f'etiqueta {pedido}: não deu para reler a NF no Senior ({e})')
        return False


def qtd_volumes_com_itens(pedido: Pedido) -> int:
    return pedido.volumes.filter(itens__isnull=False).distinct().count()


def disparar_automatica(pedido: Pedido, impressora: Impressora | None = None) -> dict:
    """Decide e, se der, enfileira a impressão automática (chamado ao virar Conferido
    e quando o beat preenche a transportadora). Devolve o veredito para a tela
    do conferente mostrar o que aconteceu.

    `impressora` (2026-12-02): destino escolhido por quem liberou a etiqueta (carta de correção
    feita à mão) — vale no lugar da do conferente e da padrão, mesmo com a automática desligada.
    Inativa = como se não tivesse vindo.
    """
    if impressora is not None and not impressora.ativa:
        impressora = None
    base = {'qtd_volumes': qtd_volumes_com_itens(pedido), 'impressora': None}
    # Etiqueta do marketplace (2026-12-23): sai na impressora do conferente; quem não tem recebe
    # "desligada", que é a resposta que faz a tela perguntar onde imprimir (a impressora padrão
    # e a impressão automática geral são da etiqueta de volume e não entram aqui).
    mkt = etiqueta_marketplace(pedido)
    if mkt is not None:
        base['marketplace'] = mkt['canal'] or 'marketplace'
        base['marketplace_label'] = mkt['canal_label']
        bloqueio = motivo_bloqueio(pedido)
        if bloqueio:
            return {**base, 'resultado': bloqueio['codigo'], 'mensagem': bloqueio['mensagem']}
        # abre o arquivo AGORA: zip que abre mas não traz ZPL não tem bloqueio (só se sabe abrindo)
        # e, enfileirado, a tela diria "etiqueta enviada" para uma etiqueta que não vai sair
        from apps.marketplace import etiqueta as etiqueta_mkt
        try:
            etiqueta_mkt.extrair_zpl(etiqueta_mkt.arquivo_guardado(pedido))
        except etiqueta_mkt.SemZpl as e:
            return {**base, 'resultado': 'etiqueta_sem_zpl', 'mensagem': e.motivo}
        imp = impressora or impressora_do_usuario(pedido.conferente)
        if imp is None:
            return {**base, 'resultado': 'desligada'}
        return _enfileirar(pedido, imp, base)
    # Empresa sem etiqueta de volume (2026-12-18): antes do "desligada", pelo mesmo motivo da
    # cotação logo abaixo. As telas do conferente não conhecem este veredito e não dizem nada.
    if not regras_empresa.imprime_etiqueta(pedido.empresa_id):
        return {**base, 'resultado': 'empresa_sem_etiqueta', 'mensagem': regras_empresa.MENSAGEM_SEM_ETIQUETA}
    # Em cotação (2026-11-26): antes do "desligada", senão a tela do conferente ofereceria
    # escolher impressora para uma etiqueta que o servidor vai recusar.
    if pedido.em_cotacao:
        from apps.pedidos.cotacao import MENSAGEM_BLOQUEIO
        return {**base, 'resultado': 'em_cotacao', 'mensagem': MENSAGEM_BLOQUEIO}
    # Impressora do conferente (2026-11-26): quem conferiu tem a sua → sai nela, sem pergunta,
    # mesmo com a impressão automática geral desligada (que é a da impressora padrão única).
    imp = impressora or impressora_do_usuario(pedido.conferente)
    if imp is None and not impressao_automatica_ligada():
        return {**base, 'resultado': 'desligada'}
    bloqueio = motivo_bloqueio(pedido)
    if bloqueio:
        return {**base, 'resultado': bloqueio['codigo'], 'mensagem': bloqueio['mensagem']}
    if imp is None:
        imp = impressora_padrao()
    if imp is None:
        return {
            **base, 'resultado': 'sem_impressora_padrao',
            'mensagem': 'nenhuma impressora padrão configurada — imprima pelo botão',
        }
    return _enfileirar(pedido, imp, base)


def _enfileirar(pedido: Pedido, imp: Impressora, base: dict) -> dict:
    try:
        from .tasks import imprimir_etiquetas
        imprimir_etiquetas.delay(pedido.id, imp.id)
    except Exception as e:  # broker fora do ar etc. — não derruba o concluir
        logger.exception(f'etiqueta {pedido}: falha ao enfileirar impressão automática')
        return {**base, 'resultado': 'erro', 'impressora': imp.nome, 'mensagem': str(e)}
    return {**base, 'resultado': 'enfileirada', 'impressora': imp.nome, 'impressora_id': imp.id}


def disparar_se_pendente(pedido: Pedido, impressora: Impressora | None = None) -> dict | None:
    """Versão para os beats (transportadora ou NF que acabou de chegar): só dispara
    se o pedido é Conferido **recente** (dentro da janela do sync) e ainda não teve
    impressão `ok` — nunca reimprime sozinho.

    Os beats já só percorrem Conferidos da janela e só chamam aqui no instante em que
    a NF/transportadora chega (depois disso o pedido sai do universo deles), então
    ligar a impressão automática mais tarde não dispara o acumulado. A checagem da
    janela aqui é a garantia disso independente de quem chama.
    """
    if not aguarda_primeira_etiqueta(pedido):
        return None
    if impressora is None:
        # Quem não é o conferente mexeu no documento depois da conferência (2026-12-07): a
        # etiqueta não sai sozinha na impressora do conferente — vale o que essa pessoa escolheu.
        mexeu, escolhida = escolha_de_quem_corrigiu(pedido)
        if mexeu and escolhida is None:
            logger.info('etiqueta %s: liberada, mas espera a impressão pelo botão (corrigida por quem não conferiu)',
                        pedido, extra={'pedido': pedido.id})
            return {'qtd_volumes': qtd_volumes_com_itens(pedido), 'impressora': None,
                    'resultado': 'aguardando_escolha', 'mensagem': MENSAGEM_AGUARDANDO_ESCOLHA}
        impressora = escolhida
    return disparar_automatica(pedido, impressora)


# Ações de usuário (nunca de beat: `usuario` preenchido) sobre um documento já Conferido que
# contam como "outra pessoa está cuidando desta nota": pôr / tirar de cotação e Mover itens
# entre volumes. A carta de correção feita à mão é lida da própria `CartaCorrecao`.
ACOES_DE_QUEM_CORRIGE = ('cotacao_marcada', 'cotacao_encerrada', 'volumes_reorganizados')
MENSAGEM_AGUARDANDO_ESCOLHA = ('o documento foi corrigido depois da conferência — imprima pelo botão Etiqueta, '
                               'escolhendo a impressora')


def escolha_de_quem_corrigiu(pedido: Pedido) -> tuple[bool, Impressora | None]:
    """(alguém que não é o conferente mexeu depois da conferência?, impressora que escolheu).

    Pedido do usuário (02/12 e de novo em 07/12, NF 152951): correção feita por quem não conferiu
    não pode soltar a etiqueta direto na impressora do conferente — quem corrige escolhe onde
    ela sai. A 152951 teve a carta de correção com "Não imprimir agora" e, cinco minutos depois,
    um clique em Em cotação / Tirar de cotação mandou a etiqueta para a Pré Separação.

    Vale a mexida mais recente desde `conferido_em`:
      - carta de correção feita à mão → a impressora escolhida nela; "Não imprimir agora" ou
        carta sem escolha → nenhuma (espera o botão Etiqueta);
      - pôr / tirar de cotação pelo botão, Mover itens entre volumes → nenhuma (esses botões
        não perguntam a impressora).
    Carta automática dos volumes e trocas vindas do Senior (beats) não contam: não têm usuário.
    """
    inicio = pedido.conferido_em
    if not inicio:
        return False, None
    from apps.carta_correcao.models import CartaCorrecao  # lazy: evita ciclo

    cartas = CartaCorrecao.objects.filter(pedido=pedido, automatica=False, usuario__isnull=False,
                                          criado_em__gte=inicio)
    logs = PedidoLog.objects.filter(pedido=pedido, acao__in=ACOES_DE_QUEM_CORRIGE, usuario__isnull=False,
                                    criado_em__gte=inicio)
    if pedido.conferente_id:
        cartas = cartas.exclude(usuario_id=pedido.conferente_id)
        logs = logs.exclude(usuario_id=pedido.conferente_id)
    carta = cartas.select_related('etiqueta_impressora').order_by('-criado_em').first()
    log = logs.order_by('-criado_em').first()
    if carta is None and log is None:
        return False, None
    if carta is not None and (log is None or carta.criado_em >= log.criado_em):
        escolhida = None if carta.etiqueta_nao_imprimir else carta.etiqueta_impressora
        return True, escolhida if escolhida is not None and escolhida.ativa else None
    return True, None


def aguarda_primeira_etiqueta(pedido: Pedido) -> bool:
    """Conferido recente (janela do sync) que nunca teve etiqueta `ok`/`na_fila` — é o que
    `disparar_se_pendente` imprime sozinho. O Corrigir NF usa para mostrar a escolha da
    impressora só quando a carta pode mesmo soltar a etiqueta (2026-12-02)."""
    if pedido.status != Pedido.Status.CONFERIDO:
        return False
    if not regras_empresa.imprime_etiqueta(pedido.empresa_id):
        return False
    limite = timezone.now() - dt.timedelta(days=_janela_dias())
    if not pedido.conferido_em or pedido.conferido_em < limite:
        return False
    return not pedido.impressoes_etiqueta.filter(
        status__in=[ImpressaoEtiqueta.Status.OK, ImpressaoEtiqueta.Status.NA_FILA],
    ).exists()


# ---------------------------------------------------------------------------
# Pendentes
# ---------------------------------------------------------------------------

def na_fila_do_agente(pedido: Pedido) -> ImpressaoEtiqueta | None:
    """Registro `na_fila` mais recente do pedido (job esperando o agente USB), ou None."""
    return (
        pedido.impressoes_etiqueta.filter(status=ImpressaoEtiqueta.Status.NA_FILA)
        .select_related('impressora').order_by('-criado_em').first()
    )


def pendentes_qs(empresas=None):
    """Conferidos dentro da janela do sync sem nenhuma impressão `ok`.

    Pedido com job `na_fila` do agente USB continua aqui (ainda não há etiqueta na caixa);
    a view marca `na_fila` para a tela mostrar "na fila do agente" em vez de convidar a
    imprimir de novo.

    Sem frete (X) sem transportadora nunca vai ter etiqueta e fica de fora; retira (FOB)
    na nota imprime sem transportadora (2026-12-04); entrega (CIF) sem transportadora
    entra como "aguardando Senior". Quem está "pronta" × "aguardando" é `motivo_bloqueio`
    (transportadora e, com `etiqueta_exige_nf`, NF vinculada).

    Empresa com a etiqueta de volume desligada (2026-12-18) fica de fora: não há etiqueta a esperar.
    """
    limite = timezone.now() - dt.timedelta(days=_janela_dias())
    from apps.core.empresas import restringir_ids, sem_etiqueta_fora
    # `empresas` = empresas de quem olha a lista (None = todas: beats e uma empresa só)
    return anotar_volumes(
        sem_etiqueta_fora(restringir_ids(Pedido.objects.all(), empresas))
        .filter(status=Pedido.Status.CONFERIDO, conferido_em__gte=limite)
        .exclude(impressoes_etiqueta__status=ImpressaoEtiqueta.Status.OK)
        .filter(Q(transportadora__gt='') | Q(frete=Pedido.Frete.CIF) | _q_retira_na_nota())
        .select_related('conferente', 'sequencia')
        .order_by('conferido_em')
        .distinct()
    )
