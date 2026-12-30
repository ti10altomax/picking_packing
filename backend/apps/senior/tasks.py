import datetime as dt
from decimal import Decimal, InvalidOperation
from celery import shared_task
from django.utils import timezone
import logging

from apps.core.tarefas import registrar_execucao

logger = logging.getLogger(__name__)


def _teve_falha_oracle(resultado) -> bool:
    """O sync/monitor não levantam quando o Oracle cai — devolvem 'falha_oracle'."""
    return 'falha_oracle' in str(resultado)


@shared_task(bind=True, max_retries=5, default_retry_delay=60)
def enviar_embalagem(self, pedido_id: int):
    """Envia notificação SOAP ao Senior (embalagempfa). Status já foi alterado pelo endpoint."""
    from apps.pedidos.models import Pedido, PedidoLog
    from .soap import notificar_embalagem

    pedido = Pedido.objects.get(pk=pedido_id)

    if pedido.embalagem_enviada_em:
        return

    try:
        notificar_embalagem(pedido.numero_externo)
        pedido.embalagem_enviada_em = timezone.now()
        pedido.save(update_fields=['embalagem_enviada_em'])
        PedidoLog.objects.create(
            pedido=pedido, usuario=None,
            acao='embalagem_enviada', payload={},
        )
    except Exception as exc:
        pedido.embalagem_tentativas += 1
        pedido.embalagem_ultimo_erro = str(exc)
        pedido.save(update_fields=['embalagem_tentativas', 'embalagem_ultimo_erro'])
        raise self.retry(exc=exc)


def _make_aware(value):
    if isinstance(value, dt.datetime) and value.tzinfo is None:
        return timezone.make_aware(value)
    return value or timezone.now()


def _oracle_fetch_safe(query, params=None):
    """Executa fetch no Oracle capturando erros de conexão/configuração."""
    import oracledb
    from .oracle import fetch
    try:
        return fetch(query, params)
    except oracledb.exceptions.NotSupportedError as e:
        logger.error(
            "Oracle thin mode não suporta este servidor (verifier 0x939). "
            "Instale o Oracle Instant Client e rebuilde o container. "
            f"Detalhe: {e}"
        )
        return None
    except Exception as e:
        logger.error(f"Erro ao conectar no Oracle: {e}")
        return None


def _por_empresa(pedidos) -> list:
    """[(CODEMP do Senior, [documentos])] — a numeração do Senior é por empresa (2026-12-18):
    cada consulta e cada casamento "linha do Senior × documento" é feito dentro de uma empresa
    só. Sem isso, um número da empresa 8 cancelaria ou embarcaria a nota de mesmo número da 1."""
    from apps.core.empresas import codigo_senior
    grupos: dict = {}
    for p in pedidos:
        grupos.setdefault(p.empresa_id, []).append(p)
    return [(codigo_senior(empresa_id), docs) for empresa_id, docs in sorted(grupos.items())]


def _janela_dias() -> int:
    """Janela do sync em dias (Configuracao 'janela_sync_dias'; default 3)."""
    from apps.core.models import Configuracao
    valor = Configuracao.obter(Configuracao.Chave.JANELA_SYNC_DIAS)
    try:
        return max(int(valor), 0)
    except (TypeError, ValueError):
        logger.warning(f"janela_sync_dias inválida ({valor!r}); usando 3")
        return 3


def codigo_barras(*valores) -> str:
    """Primeiro código de barras de verdade da lista (CODBAR → CODGTN → CODBAR do
    tamanho base). Vazio, só zeros ou None não contam; NUMBER do Oracle vira dígitos."""
    for v in valores:
        if v is None:
            continue
        if isinstance(v, (int, float)) or type(v).__name__ == 'Decimal':
            s = str(int(v))
        else:
            s = str(v).strip()
        if s and s.strip('0'):
            return s
    return ''


def _medida(v):
    try:
        d = Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return d if d > 0 else None


def medidas(row, base=None) -> tuple:
    """(comprimento, largura, altura) da derivação (E075DER.COMDER/LARDER/ALTDER). Se a
    derivação não tem as três medidas, usa as do tamanho base (G1/G2 → G), como no código
    de barras — vindas como `*_base` na mesma linha ou em `base` (outra linha da E075DER).
    Sem medida completa → (None, None, None)."""
    proprias = tuple(_medida(row.get(c)) for c in ('comder', 'larder', 'altder'))
    if all(proprias):
        return proprias
    if base is not None:
        da_base = tuple(_medida(base.get(c)) for c in ('comder', 'larder', 'altder'))
    else:
        da_base = tuple(_medida(row.get(f'{c}_base')) for c in ('comder', 'larder', 'altder'))
    if all(da_base):
        return da_base
    return (None, None, None)


def _importar_itens(pedido, query, params, col_qtd):
    """Busca os itens no Oracle (E120IPD ou E140IPV + E075DER/PRO) e popula PedidoItem.
    `query` já vem montada para a empresa do documento (`oracle.sql`)."""
    from .oracle import CODEMP_CADASTRO
    from apps.core.empresas import codemp_de
    from apps.pedidos.models import PedidoItem

    codemp = codemp_de(pedido)

    rows = _oracle_fetch_safe(query, params)
    if not rows:
        logger.warning(f"{pedido} sem itens no Senior")
        return 0

    criados = sem_codigo = 0
    for r in rows:
        codpro = str(r.get('codpro') or '').strip()
        codder = str(r.get('codder') or '').strip()
        if not codpro:
            continue

        qtd = int(r.get(col_qtd) or 0)
        if qtd <= 0:
            continue

        ean = codigo_barras(r.get('codbar'), r.get('codgtn'), r.get('codbar_base'))
        descricao = str(r.get('despro') or '').strip() or f'{codpro}-{codder}'
        # SKU = produto-derivação (ex.: 1234-GG). Até 2026-10-26 levava '-{codemp}' no fim;
        # a empresa fica só no campo `codemp` (migration pedidos.0016 limpou os antigos).
        sku = f'{codpro}-{codder}'

        comprimento, largura, altura = medidas(r)
        PedidoItem.objects.create(
            pedido=pedido,
            sku=sku,
            descricao=descricao[:255],
            ean=ean[:20],
            qtd_pedida=qtd,
            codpro=codpro,
            codder=codder,
            codemp=codemp,
            comprimento=comprimento,
            largura=largura,
            altura=altura,
        )
        criados += 1
        sem_codigo += int(not ean)
    if sem_codigo and codemp != CODEMP_CADASTRO:
        # O cadastro de produto desta empresa não tem a barra: procura no de referência na hora
        # (apps/senior/ean.py). Falhou → o beat `preencher_eans_vazios` tenta de novo.
        from . import ean as ean_senior
        try:
            ean_senior.preencher_vazios(ean_senior.itens_sem_codigo().filter(pedido=pedido))
        except Exception:
            logger.exception(f'{pedido}: falha ao procurar código de barras no cadastro de referência')
    return criados


def _transportadora(row) -> tuple[str, str]:
    """(codtra, nome) a partir da linha do Oracle. CODTRA é numérico no Senior e vem
    como int/Decimal; 0/None = sem transportadora (retira, sem frete). Sem nome no
    cadastro, usa o próprio código para não ficar vazio na tela."""
    bruto = row.get('codtra')
    try:
        codigo = int(bruto) if bruto is not None else 0
    except (TypeError, ValueError):
        codigo = 0
    if not codigo:
        return '', ''
    nome = str(row.get('nomtra') or '').strip()
    return str(codigo), (nome or f'Transportadora {codigo}')[:255]


def _alinhar_transportadora(pedido, row) -> str:
    """Deixa a transportadora do documento igual à do Senior (2026-12-01, NF 152700).

    Até aqui só se preenchia transportadora VAZIA: nota trocada direto no Senior depois de
    importada ficava com a antiga (a 152700 ficou com a do pedido de origem e a etiqueta saiu
    com ela). `row` é a linha da NF (documento NF ou pedido já faturado — vale a nota) ou do
    pedido sem nota. Senior sem transportadora não apaga a nossa (retira/sem frete troca junto
    com o frete, que é outro assunto). Documento em cotação com transportadora fica com o beat
    `verificar_cotacoes` (a troca é o que encerra a cotação). Troca de quem já tinha →
    `PedidoLog` `transportadora_alterada` pelo signal `pedidos.signals.registrar_troca_transportadora`
    (Histórico; a lista de Conferidos compara com a última etiqueta impressa e pede reimpressão).
    Devolve '' (nada), 'preenchida' ou 'alterada'."""
    codtra, nome = _transportadora(row)
    atual = (pedido.codtra or '').strip()
    if not codtra or codtra == atual:
        return ''
    if atual and pedido.em_cotacao:
        return ''
    pedido.codtra, pedido.transportadora = codtra, nome
    pedido._origem_troca = 'senior'
    pedido.save(update_fields=['codtra', 'transportadora'])
    if not atual:
        return 'preenchida'
    logger.info(f'{pedido}: transportadora trocada no Senior {atual} → {codtra}',
                extra={'pedido': pedido.id})
    return 'alterada'


def _alinhar_frete(pedido, row) -> bool:
    """Deixa o frete do documento igual ao da NOTA (E140NFV.CIFFOB; 2026-12-04). `row` é a linha
    da NF (documento NF ou NF vinculada do pedido faturado). Até aqui o frete só era preenchido
    vazio — pedido faturado ficava com o CIFFOB do E120PED e nota trocada C↔F no Senior não era
    vista. Importa para a etiqueta: FOB na nota imprime sem transportadora ("RETIRA").
    Valor fora de C/F/X não mexe. True = mudou (log `frete_alterado` → Histórico)."""
    from apps.pedidos.models import Pedido, PedidoLog
    ciffob = str(row.get('ciffob') or '').strip().upper()[:1]
    if ciffob not in dict(Pedido.Frete.choices) or ciffob == (pedido.frete or ''):
        return False
    antes = pedido.frete or ''
    pedido.frete = ciffob
    pedido.save(update_fields=['frete'])
    PedidoLog.objects.create(pedido=pedido, usuario=None, acao='frete_alterado',
                             payload={'antes': antes, 'depois': ciffob, 'origem': 'senior'})
    logger.info(f'{pedido}: frete da nota {antes or "-"} → {ciffob}', extra={'pedido': pedido.id})
    return True


def _localizar_ou_criar(empresa, tipo, numero, codfil, codsnf, cliente, criado_em, frete,
                        codtra='', transportadora='', pedidos_origem=None,
                        nf_chave='', nf_volumes=None, aguardando_etiqueta=False):
    """Localiza o documento pela identidade Senior (empresa, tipo, codfil, codsnf, numero) ou cria.
    `empresa` = a `core.Empresa` de onde a linha foi lida.

    Compat: pedidos importados antes de codfil existir ficaram com codfil=''.
    Se não houver linha com o codfil exato, adota a linha legada e preenche o codfil
    em vez de duplicar. Devolve (pedido, criado, atualizado).
    """
    from django.db import IntegrityError
    from apps.pedidos.models import Pedido
    from apps.pedidos.nf_vinculo import aplicar_dados_nf

    # A empresa faz parte da identidade (2026-12-17): a numeração do Senior é por empresa.
    base = Pedido.objects.filter(empresa=empresa, tipo=tipo, numero_externo=numero, codsnf=codsnf)
    pedido = base.filter(codfil=codfil).first()
    if pedido is None and codfil:
        pedido = base.filter(codfil='').first()

    if pedido is not None:
        campos = []
        if pedido.codfil != codfil:
            pedido.codfil = codfil
            campos.append('codfil')
        if not pedido.cliente and cliente:
            pedido.cliente = cliente
            campos.append('cliente')
        if not pedido.frete and frete:
            pedido.frete = frete
            campos.append('frete')
        if not pedido.codtra and codtra:
            pedido.codtra = codtra
            pedido.transportadora = transportadora
            campos += ['codtra', 'transportadora']
        if pedidos_origem and not pedido.pedidos_origem:
            pedido.pedidos_origem = pedidos_origem
            campos.append('pedidos_origem')
        if tipo == Pedido.Tipo.NOTA_FISCAL:
            # chave do DANFE e volumes mudam depois da emissão (transmissão, carta de correção)
            campos += aplicar_dados_nf(pedido, nf_chave, nf_volumes)
        if campos:
            pedido.save(update_fields=campos)
        return pedido, False, bool(campos)

    try:
        pedido = Pedido.objects.create(
            empresa=empresa, tipo=tipo, numero_externo=numero, codfil=codfil, codsnf=codsnf,
            cliente=cliente, criado_em=criado_em, frete=frete,
            codtra=codtra, transportadora=transportadora,
            pedidos_origem=pedidos_origem or [],
            nf_chave=nf_chave if len(nf_chave) == 44 else '', nf_volumes=nf_volumes,
            status=Pedido.Status.PENDENTE,
            # nota do e-commerce nasce SEGURA (2026-12-23): só `marketplace.servicos.liberar`
            # desmarca, depois de a etiqueta do marketplace ser baixada
            aguardando_etiqueta=aguardando_etiqueta,
        )
    except IntegrityError:
        # sync concorrente (beat + disparo manual) criou primeiro
        pedido = base.get(codfil=codfil)
        return pedido, False, False
    return pedido, True, False


def _dia(valor):
    """O dia de uma data do Senior (datetime ou date); None se não der para saber."""
    if valor is None:
        return None
    return valor.date() if hasattr(valor, 'hour') else valor


def _sincronizar_fonte(empresa, tipo, rows, col_numero, col_qtd, query_itens, params_itens):
    """Importa as linhas de uma fonte (pedidos ou NFs) de UMA empresa como Pendente + itens.
    `rows` e `query_itens` são dessa empresa (`oracle.sql`).

    NF que saiu de pedido (2026-11-05): se é o faturamento de um pedido que o Separa já está
    conferindo, só vincula a nota ao pedido (`vinculadas_a_pedido`); senão vira documento
    com `pedidos_origem` — é o caso do faturamento parcial conferido pela nota."""
    from apps.pedidos.models import Pedido
    from apps.pedidos.nf_vinculo import origens_da_linha

    # Entrada automática do marketplace (2026-12-23): só nota, e só de empresa com a chave ligada
    entrada_marketplace = tipo == Pedido.Tipo.NOTA_FISCAL and bool(getattr(empresa, 'entrada_marketplace', False))

    # ... e só nota emitida do dia em que a entrada foi ligada em diante: as anteriores já foram
    # despachadas à mão e ficariam presas na sequência para sempre (a janela do sync é de 30 dias).
    # (sem data — só acontece mexendo direto no banco — vale hoje: nunca a janela inteira)
    entrada_desde = (getattr(empresa, 'entrada_marketplace_desde', None) or timezone.localdate()) if entrada_marketplace else None

    criados = atualizados = itens_importados = vinculadas = anteriores = 0
    for row in rows:
        numero = str(row.get(col_numero) or '').strip()
        if not numero:
            continue
        if entrada_desde and _dia(row.get('datemi')) is not None and _dia(row.get('datemi')) < entrada_desde:
            anteriores += 1
            continue

        codfil = str(row.get('codfil') or '').strip()
        codsnf = str(row.get('codsnf') or '').strip() if tipo == Pedido.Tipo.NOTA_FISCAL else ''
        cliente = str(row.get('nomcli') or row.get('codcli') or '').strip()
        frete = str(row.get('ciffob') or '').strip().upper()[:1]
        codtra, transportadora = _transportadora(row)
        criado_em = _make_aware(row.get('datemi'))
        origens = origens_da_linha(row.get('pedidos_origem')) if tipo == Pedido.Tipo.NOTA_FISCAL else []

        if origens and _vincular_se_faturamento(empresa, row, origens, numero, codfil, codsnf):
            vinculadas += 1
            continue

        nf_chave = str(row.get('chvdoe') or '').strip()
        try:
            nf_volumes = int(row.get('qtdemb')) if row.get('qtdemb') is not None else None
        except (TypeError, ValueError):
            nf_volumes = None
        pedido, created, updated = _localizar_ou_criar(
            empresa, tipo, numero, codfil, codsnf, cliente, criado_em, frete,
            codtra, transportadora, [n for _, n in origens],
            nf_chave=nf_chave, nf_volumes=nf_volumes,
            aguardando_etiqueta=entrada_marketplace,
        )

        if created:
            criados += 1
            try:
                qtd = _importar_itens(pedido, query_itens, params_itens(numero, codfil, codsnf), col_qtd)
                itens_importados += qtd
                logger.info(f"{pedido}: {qtd} item(ns) importado(s)")
            except Exception as exc:
                logger.error(f"Erro importando itens de {pedido}: {exc}")
            if entrada_marketplace:
                # põe a nota na sequência do dia e abre o acompanhamento do envio. Se falhar
                # aqui, a nota continua segura (`aguardando_etiqueta`) e a tarefa do
                # marketplace completa a entrada na passada seguinte.
                try:
                    from apps.marketplace.servicos import registrar_entrada
                    registrar_entrada(pedido)
                except Exception:
                    logger.exception(f'marketplace: falha ao registrar a entrada de {pedido}',
                                     extra={'pedido': pedido.id})
        elif updated:
            atualizados += 1

    resultado = {'criados': criados, 'atualizados': atualizados, 'itens_importados': itens_importados}
    if tipo == Pedido.Tipo.NOTA_FISCAL:
        resultado['vinculadas_a_pedido'] = vinculadas
    if anteriores:
        resultado['anteriores_a_entrada'] = anteriores     # notas de antes de a entrada do marketplace ser ligada
    return resultado


def _vincular_se_faturamento(empresa, row, origens, numero, codfil, codsnf) -> bool:
    """NF ainda não importada que é o faturamento de pedido(s) em conferência no Separa →
    vincula a nota a eles (e dispara a etiqueta do Conferido que esperava a NF). True = não
    importar como documento. NF que já é documento segue o caminho normal (atualização)."""
    from apps.pedidos.models import Pedido
    from apps.pedidos.nf_vinculo import aplicar_vinculo, nf_e_faturamento_em_conferencia
    from apps.impressao.services import disparar_se_pendente

    if Pedido.objects.filter(empresa=empresa, tipo=Pedido.Tipo.NOTA_FISCAL, numero_externo=numero,
                             codsnf=codsnf, codfil__in=[codfil, '']).exists():
        return False
    pedidos = nf_e_faturamento_em_conferencia(row, origens, empresa.id)
    if not pedidos:
        return False
    if len(pedidos) < len(origens):
        logger.warning('NF de vários pedidos, só parte em conferência; tratada como faturamento', extra={
            'nf': numero, 'serie': codsnf, 'pedidos': [p.numero_externo for p in pedidos],
            'origens': [n for _, n in origens],
        })
    for pedido in pedidos:
        mudou = aplicar_vinculo(pedido, row)
        if (mudou['nf'] or mudou['dados_nf'] or mudou['transportadora']) and pedido.status == Pedido.Status.CONFERIDO:
            try:
                disparar_se_pendente(pedido)
            except Exception:
                logger.exception(f'etiqueta de volume: falha ao disparar para {pedido}')
    return True


def importar_nf(numnfv, aceita=None, empresas=None):
    """Traz uma NF pelo número na hora (fora da janela) — bipagem do DANFE de nota que o
    beat ainda não importou. Mesma regra do sync. `aceita(row)` filtra série/chave.
    `empresas`: ids das empresas de que se pode trazer — o `empresas_de(user)` de quem pediu
    (`None` = todas). Só entra empresa com a leitura do Senior ligada, e só as filiais dela.
    Levanta se o Oracle estiver fora."""
    from .oracle import QUERY_NF_POR_NUMERO, QUERY_ITENS_NF, fetch, sql
    from apps.core.empresas import empresas_lidas
    from apps.pedidos.models import Pedido

    total: dict = {}
    for empresa in empresas_lidas(empresas):
        consulta = sql(QUERY_NF_POR_NUMERO, empresa.codigo, empresa.filiais_lidas)
        rows = [r for r in fetch(consulta, [int(numnfv)]) if aceita is None or aceita(r)]
        parcial = _sincronizar_fonte(empresa, Pedido.Tipo.NOTA_FISCAL, rows, 'numnfv', 'qtdfat',
                                     sql(QUERY_ITENS_NF, empresa.codigo),
                                     lambda numero, codfil, codsnf: [numero, codfil, codsnf])
        for k, v in parcial.items():
            total[k] = total.get(k, 0) + v
    return total


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def sincronizar_pedidos_oracle():
    """
    Importa do Senior como Pendente no Postgres, dentro da janela configurada:
      - pedidos com sitPed=1 (Aberto Total) — E120PED/E120IPD;
      - notas fiscais de venda com sitNfv=2 — E140NFV/E140IPV. Desde 2026-11-05 inclui as
        que saíram de pedido (faturamento parcial), menos o faturamento de pedido que o
        Separa já está conferindo, que só é vinculado ao pedido.
    Para cada documento novo, importa os itens (+ E075DER + E075PRO).
    Roda a cada 2 minutos via Celery Beat.

    Uma passada por empresa com a leitura do Senior ligada (`Empresa.senior_ler`), só nas
    filiais dela (2026-12-18). Com uma empresa só o resultado tem o formato de sempre; com
    mais de uma, vem em `empresas` (uma entrada por CODEMP).
    """
    from .oracle import (
        QUERY_PEDIDOS_PENDENTES, QUERY_ITENS_PEDIDO,
        QUERY_NF_PENDENTES, QUERY_ITENS_NF, sql,
    )
    from apps.core.empresas import empresas_lidas
    from apps.pedidos.models import Pedido

    janela = _janela_dias()
    fontes = (
        ('pedidos', Pedido.Tipo.PEDIDO, QUERY_PEDIDOS_PENDENTES, 'numped', 'qtdabe',
         QUERY_ITENS_PEDIDO, lambda numero, codfil, codsnf: [numero, codfil]),
        ('notas_fiscais', Pedido.Tipo.NOTA_FISCAL, QUERY_NF_PENDENTES, 'numnfv', 'qtdfat',
         QUERY_ITENS_NF, lambda numero, codfil, codsnf: [numero, codfil, codsnf]),
    )

    def _da_empresa(empresa) -> dict:
        parciais = {}
        for chave, tipo, query_lista, col_numero, col_qtd, query_itens, params_itens in fontes:
            if tipo == Pedido.Tipo.PEDIDO and getattr(empresa, 'entrada_marketplace', False):
                # e-commerce (2026-12-23): o pedido é faturado em seguida e o documento é a nota
                parciais[chave] = {'criados': 0, 'atualizados': 0, 'itens_importados': 0, 'nao_lido': 'marketplace'}
                continue
            rows = _oracle_fetch_safe(sql(query_lista, empresa.codigo, empresa.filiais_lidas), [janela])
            if rows is None:
                parciais[chave] = {'erro': 'falha_oracle'}
                continue
            if not rows:
                logger.info(f"sincronizar_pedidos_oracle[{chave}]: nenhuma linha retornada",
                            extra={'empresa': empresa.codigo})
                parciais[chave] = {'criados': 0, 'atualizados': 0, 'itens_importados': 0}
                continue

            parcial = _sincronizar_fonte(empresa, tipo, rows, col_numero, col_qtd,
                                         sql(query_itens, empresa.codigo), params_itens)
            logger.info(
                f"sincronizar_pedidos_oracle[{chave}]: {parcial['criados']} criados, "
                f"{parcial['atualizados']} atualizados, {parcial['itens_importados']} itens",
                extra={'empresa': empresa.codigo},
            )
            parciais[chave] = parcial
        return parciais

    empresas = empresas_lidas()
    resultado = {'janela_dias': janela}
    if len(empresas) == 1:
        resultado.update(_da_empresa(empresas[0]))
    else:
        resultado['empresas'] = {str(e.codigo): _da_empresa(e) for e in empresas}
    return resultado


def _blocos(lista, tamanho=500):
    for i in range(0, len(lista), tamanho):
        yield lista[i:i + tamanho]


def _situacoes_no_senior(query, numeros, chave_fn):
    """Consulta a situação dos números no Oracle em blocos; devolve {chave: situacao}.

    Devolve None se alguma consulta falhar — melhor não cancelar nada do que
    cancelar com informação parcial.
    """
    situacoes = {}
    for bloco in _blocos(sorted(set(numeros))):
        placeholders = ','.join(':' + str(i + 1) for i in range(len(bloco)))
        rows = _oracle_fetch_safe(query.format(placeholders=placeholders), bloco)
        if rows is None:
            return None
        for r in rows:
            situacoes[chave_fn(r)] = r
    return situacoes


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def monitorar_cancelamentos(passada_completa: bool = False):
    """
    Detecta documentos cancelados no Senior depois de importados (2026-09-30).
      - pedido: E120PED.sitPed = 5
      - nota fiscal: E140NFV.sitNfv = 3 **e** E140IDE.sitDoe = 9 (`oracle.nota_cancelada`;
        até 2026-12-18 o código esperava sitNfv = 9, que não existe, e nenhuma nota era cancelada)
    Olha todo documento em andamento (Selecionado … Não conforme), mais Pendentes e
    Conferidos dentro da janela do sync. Quem foi cancelado vira Cancelado aqui,
    preservando volumes e progresso para a transferência (apps.pedidos.cancelamento).
    Roda a cada 60 s via Celery Beat. A tela do conferente descobre pelo polling do
    detalhe e pelo 409 `pedido_cancelado` em qualquer ação.

    Pendentes fora da janela são ignorados no beat — são milhares acumulados (o sync
    não reconcilia) e a checagem levaria dezenas de segundos. `passada_completa=True`
    inclui todos; usar à mão (`manage.py monitorar_cancelamentos --completa`).

    De carona (2026-10-05): a mesma consulta traz codtra/nomtra, e documentos em
    andamento ainda sem transportadora (importados antes do campo existir, ou fora
    da janela do sync) são preenchidos aqui — sem passada extra no Oracle.
    """
    from .oracle import (
        QUERY_SITUACAO_PEDIDOS, QUERY_SITUACAO_NFS, SITPED_CANCELADO, nota_cancelada, sql,
    )
    from apps.pedidos.models import Pedido
    from apps.pedidos.cancelamento import STATUS_MONITORADOS, cancelar
    from apps.pedidos.nf_vinculo import aplicar_dados_nf
    from apps.impressao.services import disparar_se_pendente

    limite = timezone.now() - dt.timedelta(days=max(_janela_dias(), 1))
    qs = Pedido.objects.filter(status__in=STATUS_MONITORADOS).select_related('sequencia')
    qs = qs.exclude(status=Pedido.Status.CONFERIDO, conferido_em__lt=limite)
    # conferido fora do Separa (2026-12-03): mesma janela do Conferido (nota de retira nunca embarca)
    qs = qs.exclude(status=Pedido.Status.CONFERIDO_FORA, conferido_fora_em__lt=limite)
    if not passada_completa:
        qs = qs.exclude(status=Pedido.Status.PENDENTE, criado_em__lt=limite)
    candidatos = list(qs)
    if not candidatos:
        return {'verificados': 0, 'cancelados': 0}

    def _s(v):
        return str(v or '').strip()

    fontes = {
        Pedido.Tipo.PEDIDO: (
            QUERY_SITUACAO_PEDIDOS,
            lambda r: (_s(r.get('codfil')), '', _s(r.get('numped'))),
            lambda r: _s(r.get('sitped')) == str(SITPED_CANCELADO),
        ),
        Pedido.Tipo.NOTA_FISCAL: (
            QUERY_SITUACAO_NFS,
            lambda r: (_s(r.get('codfil')), _s(r.get('codsnf')), _s(r.get('numnfv'))),
            nota_cancelada,
        ),
    }

    cancelados = transportadoras = alteradas = dados_nf = 0
    resultado = {'verificados': len(candidatos)}

    def _transportadora_do_senior(pedido, row):
        """Alinha a transportadora; Conferido que esperava por ela pode imprimir agora
        (2026-10-07). Etiqueta já impressa não sai de novo sozinha — a tela pede reimpressão."""
        nonlocal transportadoras, alteradas
        mudou = _alinhar_transportadora(pedido, row)
        if not mudou:
            return
        if mudou == 'preenchida':
            transportadoras += 1
        else:
            alteradas += 1
        if pedido.status == Pedido.Status.CONFERIDO:
            try:
                disparar_se_pendente(pedido)
            except Exception:
                logger.exception(f'etiqueta de volume: falha ao disparar para {pedido}')

    def _dados_nf(pedido, row):
        """Chave do DANFE / volumes / frete da NF que mudaram no Senior (transmissão, carta de
        correção feita lá) → salva e, se é Conferido que ainda espera a etiqueta, dispara."""
        nonlocal dados_nf
        campos = aplicar_dados_nf(pedido, row.get('chvdoe'), row.get('qtdemb'))
        if campos:
            pedido.save(update_fields=campos)
        frete = _alinhar_frete(pedido, row)
        if not campos and not frete:
            return
        dados_nf += 1
        if pedido.status == Pedido.Status.CONFERIDO:
            try:
                disparar_se_pendente(pedido)
            except Exception:
                logger.exception(f'etiqueta de volume: falha ao disparar para {pedido}')
    # Uma empresa de cada vez (2026-12-18): a consulta leva o CODEMP dela e as linhas só casam
    # com os documentos dela.
    for codemp, da_empresa in _por_empresa(candidatos):
        for tipo, (query, chave_fn, cancelado_fn) in fontes.items():
            do_tipo = [p for p in da_empresa if p.tipo == tipo]
            if not do_tipo:
                continue
            situacoes = _situacoes_no_senior(sql(query, codemp), [p.numero_externo for p in do_tipo], chave_fn)
            if situacoes is None:
                resultado[tipo] = 'falha_oracle'
                continue
            for pedido in do_tipo:
                # Compat: linhas antigas sem codfil casam só pelo número
                row = situacoes.get((pedido.codfil, pedido.codsnf, pedido.numero_externo))
                if row is None and not pedido.codfil:
                    row = next(
                        (r for k, r in situacoes.items() if k[1] == pedido.codsnf and k[2] == pedido.numero_externo),
                        None,
                    )
                if row is None:
                    continue
                # Pedido já faturado: vale a transportadora da nota (passada `com_nf` abaixo),
                # não a do E120PED (2026-12-01)
                if tipo == Pedido.Tipo.NOTA_FISCAL or not pedido.nf_numero:
                    _transportadora_do_senior(pedido, row)
                if tipo == Pedido.Tipo.NOTA_FISCAL:
                    _dados_nf(pedido, row)
                if not cancelado_fn(row):
                    continue
                situacao = _s(row.get('sitped') or row.get('sitnfv'))
                payload = {'situacao_senior': situacao}
                if tipo == Pedido.Tipo.NOTA_FISCAL:
                    payload['sitdoe'] = _s(row.get('sitdoe'))
                cancelar(pedido, Pedido.OrigemCancelamento.SENIOR, payload=payload)
                cancelados += 1
                logger.info(f"{pedido} cancelado no Senior (situação {situacao}) → status CANCELADO")

        # Pedido já faturado: a NF vinculada (E140IPV) também é reconsultada — chave do DANFE e
        # volumes (`qtdemb`) para a etiqueta de volume (2026-11-09). Mesma query da NF documento.
        com_nf = [p for p in da_empresa if p.tipo == Pedido.Tipo.PEDIDO and p.nf_numero]
        if com_nf:
            situacoes = _situacoes_no_senior(
                sql(QUERY_SITUACAO_NFS, codemp), [p.nf_numero for p in com_nf], fontes[Pedido.Tipo.NOTA_FISCAL][1],
            )
            if situacoes is None:
                resultado['nf_dos_pedidos'] = 'falha_oracle'
            else:
                for pedido in com_nf:
                    row = situacoes.get((pedido.nf_codfil, pedido.nf_codsnf, pedido.nf_numero))
                    if row is not None and pedido.status != Pedido.Status.CANCELADO:
                        _transportadora_do_senior(pedido, row)
                        _dados_nf(pedido, row)

    resultado['cancelados'] = cancelados
    resultado['transportadoras_preenchidas'] = transportadoras
    resultado['transportadoras_alteradas'] = alteradas
    resultado['dados_nf_atualizados'] = dados_nf
    logger.info(f"monitorar_cancelamentos: {len(candidatos)} verificados, {cancelados} cancelados")
    return resultado


# Cancelamento tardio (2026-12-07): até onde olhar para trás, em dias
CANCELAMENTO_TARDIO_DIAS = 30


def cancelamentos_tardios(dias: int | None = None):
    """Decide, **sem gravar nada**, quem o `monitorar_cancelamentos` não olha e foi cancelado no
    Senior: os **Embarcados** dos últimos `dias` dias (pela data do embarque) e, se a janela do
    sync for menor que isso, os Conferidos / Conferidos fora que já saíram dela.

    Vale a **nota** do documento (a própria NF, ou a NF vinculada do pedido): `sitnfv` = 3 e
    `sitdoe` = 9 (`oracle.nota_cancelada`). O
    `sitped` só decide para pedido sem nota — pedido faturado em parte fica com `sitped` 5 no
    saldo e a nota dele continua valendo (2 casos em produção em 07/12).

    Devolve `(verificados, [(pedido, payload do cancelamento)])`, ou None se o Oracle falhou
    (melhor não cancelar nada do que cancelar com informação parcial)."""
    from django.db.models import Q
    from .oracle import (
        QUERY_SITUACAO_PEDIDOS, QUERY_SITUACAO_NFS, SITPED_CANCELADO, SITNFV_CANCELADO, nota_cancelada, sql,
    )
    from apps.pedidos.models import Pedido
    from apps.pedidos.embarque import _achar, chave_do_pedido, chave_nota

    def _s(v):
        return str(v or '').strip()

    agora = timezone.now()
    limite = agora - dt.timedelta(days=max(int(dias or CANCELAMENTO_TARDIO_DIAS), 1))
    janela = agora - dt.timedelta(days=max(_janela_dias(), 1))
    S = Pedido.Status
    docs = list(Pedido.objects.filter(
        Q(status=S.EMBARCADO, embarcado_em__gte=limite)
        | Q(status=S.EMBARCADO, embarcado_em__isnull=True, criado_em__gte=limite)
        | Q(status=S.CONFERIDO, conferido_em__lt=janela, conferido_em__gte=limite)
        | Q(status=S.CONFERIDO_FORA, conferido_fora_em__lt=janela, conferido_fora_em__gte=limite)
    ))
    if not docs:
        return 0, []

    achados = []
    for codemp, da_empresa in _por_empresa(docs):     # uma empresa de cada vez (2026-12-18)
        com_nota = [(p, chave_do_pedido(p)) for p in da_empresa]
        sem_nota = [p for p, chave in com_nota if not chave and p.tipo == Pedido.Tipo.PEDIDO]
        com_nota = [(p, chave) for p, chave in com_nota if chave]

        if com_nota:
            linhas = _situacoes_no_senior(
                sql(QUERY_SITUACAO_NFS, codemp), [chave[2] for _, chave in com_nota],
                lambda r: chave_nota(r.get('codfil'), r.get('codsnf'), r.get('numnfv')),
            )
            if linhas is None:
                return None
            for pedido, chave in com_nota:
                _, row = _achar(linhas, chave)
                if nota_cancelada(row):
                    payload = {'situacao_senior': str(SITNFV_CANCELADO), 'sitdoe': _s(row.get('sitdoe')), 'tardio': True}
                    if pedido.tipo == Pedido.Tipo.PEDIDO:
                        payload['nota'] = pedido.nf_numero
                    achados.append((pedido, payload))
        if sem_nota:
            linhas = _situacoes_no_senior(
                sql(QUERY_SITUACAO_PEDIDOS, codemp), [p.numero_externo for p in sem_nota],
                lambda r: (_s(r.get('codfil')), _s(r.get('numped'))),
            )
            if linhas is None:
                return None
            for pedido in sem_nota:
                row = linhas.get((_s(pedido.codfil), _s(pedido.numero_externo)))
                if row is None and not pedido.codfil:   # compat: linha antiga sem filial casa pelo número
                    row = next((r for k, r in linhas.items() if k[1] == _s(pedido.numero_externo)), None)
                if row is not None and _s(row.get('sitped')) == str(SITPED_CANCELADO):
                    achados.append((pedido, {'situacao_senior': str(SITPED_CANCELADO), 'tardio': True}))
    return len(docs), achados


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def monitorar_cancelamentos_tardios(dias: int | None = None):
    """
    Nota cancelada no Senior **depois de embarcada** (2026-12-07, pedido do usuário): o
    `monitorar_cancelamentos` não olha Embarcado, e a nota continuava segurando as OPs — a
    caixa voltava para o galpão e não entrava em nota nova. Esta passada olha os Embarcados
    dos últimos 30 dias (e Conferido / Conferido fora que já saíram da janela do sync); nota
    cancelada → **Cancelado** aqui (`origem` Senior, `tardio` no log), o que libera as OPs
    (`conferencia.fardo.STATUS_LIBERAM_OP`). Volumes e dados do embarque ficam no documento.
    `status_anterior` fica "Embarcado": não entra na lista de transferência de conferência
    (a nota nova é conferida relendo as OPs). Decisão em `cancelamentos_tardios` (só leitura).
    A cada 30 min via Celery Beat; ~4 mil notas = 8 consultas, ~1 s.
    """
    from django.db import transaction
    from apps.pedidos.models import Pedido
    from apps.pedidos.cancelamento import cancelar

    achado = cancelamentos_tardios(dias)
    if achado is None:
        return {'erro': 'falha_oracle'}
    verificados, cancelar_agora = achado
    olhados = (Pedido.Status.EMBARCADO, Pedido.Status.CONFERIDO, Pedido.Status.CONFERIDO_FORA)
    cancelados = []
    for candidato, payload in cancelar_agora:
        with transaction.atomic():
            pedido = Pedido.objects.select_for_update(of=('self',)).select_related('sequencia').get(pk=candidato.pk)
            if pedido.status not in olhados:   # mudou enquanto o Oracle respondia (devolução, embarque desfeito)
                continue
            if pedido.status == Pedido.Status.EMBARCADO:
                payload = {**payload, 'antes_do_embarque': pedido.status_anterior, 'embarque': pedido.embarque_numero}
            ops = pedido.volumes.exclude(op='').count()
            if ops:
                payload = {**payload, 'ops_liberadas': ops}
            cancelar(pedido, Pedido.OrigemCancelamento.SENIOR, payload=payload)
        cancelados.append(pedido.numero_externo)
        logger.info('cancelado no Senior depois de embarcado/conferido → CANCELADO',
                    extra={'pedido': pedido.id, 'numero': pedido.numero_externo, **payload})
    return {'verificados': verificados, 'cancelados': len(cancelados), 'documentos': cancelados[:50]}


def atualizar_transportadoras(pedidos) -> int | None:
    """Relê no Senior a transportadora de documentos que estão sem ela e preenche quem já tem —
    relatório de Conferidos sem transportadora (2026-11-23). O `monitorar_cancelamentos` faz o
    mesmo de carona, mas só olha Conferido dentro da janela do sync: nota mais antiga acertada
    direto no Senior (carta de correção digitada lá) ficaria no relatório para sempre.
    Documento com nota conhecida (NF, ou pedido já faturado) vale a nota; pedido sem nota vale o
    pedido. Só a transportadora: não mexe em situação nem dispara etiqueta.
    Devolve quantos preencheu; None se o Oracle falhou (quem chama segue com o que tem)."""
    from .oracle import QUERY_SITUACAO_PEDIDOS, QUERY_SITUACAO_NFS, sql
    from apps.pedidos.models import Pedido

    def _s(v):
        return str(v or '').strip()

    alvo = [p for p in pedidos if not p.transportadora]
    preenchidos = 0

    def _preencher(pedido, row):
        nonlocal preenchidos
        codtra, nome = _transportadora(row) if row is not None else ('', '')
        if codtra:
            pedido.codtra, pedido.transportadora = codtra, nome
            pedido.save(update_fields=['codtra', 'transportadora'])
            preenchidos += 1

    for codemp, da_empresa in _por_empresa(alvo):     # uma empresa de cada vez (2026-12-18)
        pelas_notas = [(p, p.identificacao_nf) for p in da_empresa if p.identificacao_nf]
        pelos_pedidos = [p for p in da_empresa if not p.identificacao_nf and p.tipo == Pedido.Tipo.PEDIDO]
        if pelas_notas:
            situacoes = _situacoes_no_senior(
                sql(QUERY_SITUACAO_NFS, codemp), [ident[2] for _, ident in pelas_notas],
                lambda r: (_s(r.get('codfil')), _s(r.get('codsnf')), _s(r.get('numnfv'))),
            )
            if situacoes is None:
                return None
            for pedido, ident in pelas_notas:
                codfil, codsnf, numero = (_s(x) for x in ident)
                row = situacoes.get((codfil, codsnf, numero))
                if row is None and not codfil:   # compat: linha antiga sem filial casa pela série + número
                    row = next((r for k, r in situacoes.items() if k[1] == codsnf and k[2] == numero), None)
                _preencher(pedido, row)
        if pelos_pedidos:
            situacoes = _situacoes_no_senior(
                sql(QUERY_SITUACAO_PEDIDOS, codemp), [p.numero_externo for p in pelos_pedidos],
                lambda r: (_s(r.get('codfil')), _s(r.get('numped'))),
            )
            if situacoes is None:
                return None
            for pedido in pelos_pedidos:
                row = situacoes.get((_s(pedido.codfil), _s(pedido.numero_externo)))
                if row is None and not pedido.codfil:
                    row = next((r for k, r in situacoes.items() if k[1] == _s(pedido.numero_externo)), None)
                _preencher(pedido, row)
    if preenchidos:
        logger.info(f"atualizar_transportadoras: {preenchidos} de {len(alvo)} preenchidos pelo Senior")
    return preenchidos


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def vincular_nfs_pedidos():
    """
    Vínculo pedido → NF emitida (2026-10-22). Para cada pedido em andamento (ou Pendente /
    Conferido dentro da janela do sync) ainda sem `nf_numero`, pergunta à E140IPV se já
    saiu nota fechada e guarda filial/série/número no Pedido. É o que permite a carta de
    correção em nota que nasceu de pedido — a maioria. De carona, pedido sem transportadora
    ou frete ganha o da nota. Conferido que ganhou NF ou transportadora e ainda não imprimiu
    dispara a etiqueta de volume (com `etiqueta_exige_nf`, é aqui que ela sai).
    A cada 5 min via Celery Beat; uma consulta IN por bloco de 500 (E140IPV tem índice em numped).
    """
    from apps.pedidos.models import Pedido
    from apps.pedidos.cancelamento import STATUS_MONITORADOS
    from apps.pedidos.nf_vinculo import vincular_em_lote
    from apps.impressao.services import disparar_se_pendente

    limite = timezone.now() - dt.timedelta(days=max(_janela_dias(), 1))
    qs = Pedido.objects.filter(tipo=Pedido.Tipo.PEDIDO, nf_numero='', status__in=STATUS_MONITORADOS)
    qs = qs.exclude(status=Pedido.Status.CONFERIDO, conferido_em__lt=limite)
    qs = qs.exclude(status=Pedido.Status.CONFERIDO_FORA, conferido_fora_em__lt=limite)
    qs = qs.exclude(status=Pedido.Status.PENDENTE, criado_em__lt=limite)
    vinc = vincular_em_lote(list(qs))
    for pedido, mudou in vinc['alterados']:
        if (mudou['nf'] or mudou['dados_nf'] or mudou['transportadora']) and pedido.status == Pedido.Status.CONFERIDO:
            try:
                disparar_se_pendente(pedido)
            except Exception:
                logger.exception(f'etiqueta de volume: falha ao disparar para {pedido}')
    # `_teve_falha_oracle` procura a string 'falha_oracle' no resultado — só pode aparecer quando falhou
    resultado = {k: v for k, v in vinc.items() if k not in ('alterados', 'falha_oracle')}
    if vinc['falha_oracle']:
        resultado['oracle'] = 'falha_oracle'
    logger.info(f"vincular_nfs_pedidos: {vinc['consultados']} consultados, {vinc['vinculados']} vinculados")
    return resultado


# Janela (dias sobre a geração do embarque) que o beat relê a cada passada. O embarque é
# lançado no Senior na hora em que o caminhão sai (saída e geração no mesmo dia), então a
# janela larga só serve para o documento que chega depois ao Separa (pedido faturado cujo
# vínculo com a NF demorou) e para a primeira passada depois do deploy.
EMBARQUE_JANELA_DIAS = 30


def _embarque_com_problema(resultado) -> bool:
    """Oracle fora, ou o desfazer foi travado por leitura suspeita (aparece em Admin → Saúde)."""
    return _teve_falha_oracle(resultado) or "'desfazer': 'ignorado_" in str(resultado)


@shared_task
@registrar_execucao()
def verificar_cotacoes():
    """Notas em cotação de frete (2026-11-26): relê a transportadora no Senior e, se mudou,
    encerra a cotação e libera a etiqueta. Os outros beats só preenchem transportadora vazia;
    este é o que enxerga a troca feita direto no ERP. Regra em apps/pedidos/cotacao.py."""
    from apps.pedidos import cotacao
    resultado = cotacao.verificar_no_senior()
    if resultado['em_cotacao']:
        logger.info('verificar_cotacoes: %s', resultado)
    return resultado


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def sincronizar_quantidades_derivacao():
    """Multiplicador (E075DER.QTDEMB) e caixa da fábrica (USU_VAZURE_CADPRO.QUANT_PY) de cada
    derivação para a previsão de conferência (2026-12-04). Regra em apps/pedidos/previsao.py."""
    from apps.pedidos import previsao
    return previsao.sincronizar()


@shared_task
@registrar_execucao()
def calibrar_previsao_conferencia():
    """Calibração da previsão de conferência pelos últimos 30 dias (~10 s; 2026-12-04)."""
    from apps.pedidos import previsao
    d = previsao.calibracao(forcar=True)
    return {k: d.get(k) for k in ('s_leitura', 's_op', 's_documento', 'aproveitamento', 'conferencias')}


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def sincronizar_embalagens():
    """Embalagens do Senior (2026-12-01): E059EMB + embalagem de cada derivação (E075DER.CODEMB)
    para a escolha do volume na conferência. Regra em apps/pedidos/embalagens.py."""
    from apps.pedidos import embalagens
    return embalagens.sincronizar()


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def sincronizar_classes_produto():
    """Família e marca de cada produto (2026-12-30): E075PRO + E012FAM + E076MAR para o filtro das
    notas do e-commerce na tela do conferente. Regra em apps/pedidos/classes_produto.py."""
    from apps.pedidos import classes_produto
    return classes_produto.sincronizar()


@shared_task
@registrar_execucao(erro_se=_teve_falha_oracle)
def preencher_eans_vazios():
    """Item sem código de barras em documento em andamento → relê a E075DER e preenche o que o
    Senior já tem (produto que ganhou barra depois de importado; 2026-12-04). Só preenche vazio.
    Regra em apps/senior/ean.py."""
    from . import ean
    r = ean.preencher_vazios(ean.itens_sem_codigo().filter(pedido__status__in=ean.em_andamento()))
    if r.get('atualizados'):
        logger.info('preencher_eans_vazios: %s', r)
    return 'falha_oracle' if r.get('falha_oracle') else r


@shared_task
def preencher_eans_pedido(pedido_id: int):
    """Itens sem código de barras de UM documento (abertura na conferência; apps/senior/ean.py)."""
    from . import ean
    return ean.preencher_vazios(ean.itens_sem_codigo().filter(pedido_id=pedido_id))


@shared_task
@registrar_execucao(erro_se=_embarque_com_problema)
def sincronizar_embarques(dias: int | None = None):
    """
    Embarque das notas (2026-11-24): lê E145EBQ + E145NFV e leva para **Embarcado** o
    documento cuja nota entrou num embarque — Conferido (caminho normal) e também Pendente /
    Selecionado (saiu sem conferência; deixa as filas de Vendas e do Pátio). Documento na mão
    de um conferente ou Não conforme só ganha o aviso. Nota tirada do embarque no Senior →
    volta à situação anterior. Regra em `apps.pedidos.embarque`.
    Uma consulta por passada (≈ 3 mil linhas em 30 dias); a cada 2 min via Celery Beat.

    Uma passada por empresa com a leitura do Senior ligada (2026-12-18): os embarques dela só
    mexem nos documentos dela — inclusive o "desfazer", que de outro jeito veria todo
    embarcado da outra empresa como "saiu do embarque".
    """
    from .oracle import QUERY_EMBARQUES_RECENTES, QUERY_EMBARQUES_DAS_NOTAS, sql
    from apps.core.empresas import empresas_lidas
    from apps.pedidos import embarque

    janela = max(int(dias or EMBARQUE_JANELA_DIAS), 1)

    def _da_empresa(empresa) -> dict:
        rows = _oracle_fetch_safe(sql(QUERY_EMBARQUES_RECENTES, empresa.codigo, empresa.filiais_lidas), [janela])
        if rows is None:
            return {'erro': 'falha_oracle'}
        das_notas = sql(QUERY_EMBARQUES_DAS_NOTAS, empresa.codigo, empresa.filiais_lidas)

        def _das_notas(numeros):
            linhas = []
            for bloco in _blocos(sorted({int(n) for n in numeros if str(n).isdigit()})):
                placeholders = ','.join(':' + str(i + 1) for i in range(len(bloco)))
                parte = _oracle_fetch_safe(das_notas.format(placeholders=placeholders), bloco)
                if parte is None:
                    return None
                linhas += parte
            return linhas

        parcial = embarque.sincronizar(rows, empresa.id, consultar_notas=_das_notas)
        if parcial['embarcados'] or parcial['desfeitos']:
            logger.info(
                f"sincronizar_embarques: {parcial['embarcados']} embarcados "
                f"({parcial['sem_conferencia']} sem conferência), {parcial['desfeitos']} desfeitos",
                extra={'empresa': empresa.codigo},
            )
        return parcial

    empresas = empresas_lidas()
    if len(empresas) == 1:
        parcial = _da_empresa(empresas[0])
        return parcial if 'erro' in parcial else {'janela_dias': janela, **parcial}
    return {'janela_dias': janela, 'empresas': {str(e.codigo): _da_empresa(e) for e in empresas}}


@shared_task
def monitorar_faturamento():
    """
    Detecta pedidos que o Senior faturou (sitPed=4 Liquidado).
    Para cada pedido nosso em status SEPARADA, verifica o sitPed no Oracle.
    Quando sitPed=4, transita para FATURADO no Postgres.
    Roda a cada 2 minutos via Celery Beat.
    """
    from .oracle import QUERY_SITPED_POR_NUMEROS, fetch
    from apps.pedidos.models import Pedido, PedidoLog
    import oracledb

    pedidos_conferidos = list(
        Pedido.objects.filter(status=Pedido.Status.CONFERINDO)
        .values_list('id', 'numero_externo')
    )

    if not pedidos_conferidos:
        return {'verificados': 0, 'faturados': 0}

    numeros = [n for _, n in pedidos_conferidos]
    placeholders = ','.join([':' + str(i + 1) for i in range(len(numeros))])
    query = QUERY_SITPED_POR_NUMEROS.format(placeholders=placeholders)

    rows = _oracle_fetch_safe(query, numeros)
    if rows is None:
        return {'erro': 'falha_oracle'}

    # sitPed=4 significa Liquidado (faturado pelo Senior)
    faturados_senior = {
        str(r.get('numped', '')).strip()
        for r in rows
        if str(r.get('sitped', '')).strip() == '4'
    }

    faturados = 0
    for pedido_id, numero in pedidos_conferidos:
        if numero not in faturados_senior:
            continue
        Pedido.objects.filter(pk=pedido_id, status=Pedido.Status.CONFERINDO).update(
            status=Pedido.Status.FATURADO,
            faturado_em=timezone.now(),
        )
        PedidoLog.objects.create(
            pedido_id=pedido_id,
            usuario=None,
            acao='faturado_senior',
            payload={'sitped': 4},
        )
        faturados += 1
        logger.info(f"Pedido {numero} faturado pelo Senior → status FATURADO")

    logger.info(f"monitorar_faturamento: {len(pedidos_conferidos)} verificados, {faturados} faturados")
    return {'verificados': len(pedidos_conferidos), 'faturados': faturados}
