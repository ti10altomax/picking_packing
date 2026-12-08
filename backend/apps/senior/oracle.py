import os
import glob
import threading
import oracledb
from django.conf import settings

_pool = None
_pool_lock = threading.Lock()
_client_initialized = False
_client_lock = threading.Lock()


def _find_instantclient_dir():
    """Resolve o diretório do Instant Client: settings → ORACLE_HOME → glob."""
    configured = getattr(settings, 'ORACLE_CLIENT_LIB', '')
    if configured:
        return configured
    oracle_home = os.environ.get('ORACLE_HOME', '')
    if oracle_home and os.path.isdir(oracle_home):
        return oracle_home
    candidates = glob.glob('/opt/oracle/instantclient_*')
    return candidates[0] if candidates else None


def _init_client():
    global _client_initialized
    if _client_initialized:
        return
    with _client_lock:
        if _client_initialized:
            return
        lib_dir = _find_instantclient_dir() or None
        try:
            oracledb.init_oracle_client(lib_dir=lib_dir)
        except Exception:
            pass  # já inicializado ou lib não disponível — usa thin mode
        _client_initialized = True


def get_pool():
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:
            return _pool
        _init_client()
        _pool = oracledb.create_pool(
            user=settings.ORACLE_USER,
            password=settings.ORACLE_PASSWORD,
            dsn=f"{settings.ORACLE_HOST}:{settings.ORACLE_PORT}/{settings.ORACLE_DB}",
            min=1,
            max=5,
            increment=1,
        )
    return _pool


def fetch(query, params=None):
    pool = get_pool()
    with pool.acquire() as conn:
        conn.current_schema = settings.ORACLE_SCHEMA
        with conn.cursor() as cursor:
            cursor.execute(query, params or [])
            columns = [col[0].lower() for col in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]


def execute(query, params=None):
    raise NotImplementedError("Oracle do Senior é read-only. Use o SOAP para gravar.")


# Empresa alvo dos pedidos no Senior (escopo atual: separação interna Altomax)
SENIOR_CODEMP = 1

# Busca pedidos abertos (sitPed=1) para importar como Pendente.
# JOIN com E085CLI (clientes) para trazer o nome. Numeração é por filial → codfil
# entra na identidade local. CIFFOB: C = entrega (frete), F = retira (cliente busca), X = sem frete.
# CODTRA + E073TRA (nome da transportadora) — LEFT JOIN porque retira/sem frete não têm.
# :1 = janela em dias (Configuracao 'janela_sync_dias'); TRUNC pega o dia inteiro.
QUERY_PEDIDOS_PENDENTES = f"""
    SELECT
        ped.codfil,
        ped.numped,
        ped.codcli,
        ped.datemi,
        ped.ciffob,
        ped.codtra,
        tra.nomtra,
        cli.nomcli
    FROM E120PED ped
    LEFT JOIN E085CLI cli
        ON cli.codcli = ped.codcli
    LEFT JOIN E073TRA tra
        ON tra.codtra = ped.codtra
    WHERE ped.codemp = {SENIOR_CODEMP}
      AND ped.sitped = 1
      AND ped.datemi >= TRUNC(SYSDATE) - :1
    ORDER BY ped.datemi DESC
"""

# Itens do pedido — JOIN com E075DER (codbar por derivação) e E075PRO (despro)
# CODEMP=1 filtrado em todas as tabelas para evitar contaminação multi-empresa
# Código de barras do item (2026-11-05): derivações como G1/G2/G60 têm CODBAR = 0 e
# entravam sem código. Ordem: CODBAR da derivação → CODGTN → CODBAR do tamanho base
# (derb: G1/G2/G60 → G, GG1 → GG). A escolha é feita em `tasks.codigo_barras`.
# Medidas da derivação (2026-11-23): COMDER/LARDER/ALTDER para a estimativa de caixas da
# conferência (`apps.conferencia.caixas`); derivação sem medida usa a do tamanho base.
# :1 = numped · :2 = codfil
QUERY_ITENS_PEDIDO = f"""
    SELECT
        ipd.numped,
        ipd.codpro,
        ipd.codder,
        ipd.qtdabe,
        der.codbar,
        der.codgtn,
        derb.codbar AS codbar_base,
        der.comder, der.larder, der.altder,
        derb.comder AS comder_base, derb.larder AS larder_base, derb.altder AS altder_base,
        pro.despro
    FROM E120IPD ipd
    LEFT JOIN E075DER der
        ON der.codemp = {SENIOR_CODEMP}
       AND der.codpro = ipd.codpro
       AND der.codder = ipd.codder
    LEFT JOIN E075DER derb
        ON derb.codemp = {SENIOR_CODEMP}
       AND derb.codpro = ipd.codpro
       AND derb.codder = REGEXP_REPLACE(ipd.codder, '[0-9]+$', '')
    LEFT JOIN E075PRO pro
        ON pro.codemp = {SENIOR_CODEMP}
       AND pro.codpro = ipd.codpro
    WHERE ipd.codemp = {SENIOR_CODEMP}
      AND ipd.numped = :1
      AND ipd.codfil = :2
"""

# CONGELADO — escopo antigo (Senior faturava após embalagempfa)
# Verifica situação atual de pedidos específicos no Senior (detectar faturamento)
QUERY_SITPED_POR_NUMEROS = f"""
    SELECT NUMPED, SITPED
    FROM E120PED
    WHERE CODEMP = {SENIOR_CODEMP}
      AND NUMPED IN ({{placeholders}})
"""

# Situação atual de documentos já importados — detecção de cancelamento (2026-09-30).
# Pedido cancelado: sitPed=5 · NF cancelada: sitNfv=9 (valores confirmados pelo usuário).
# O IN vai por número; a identidade completa (filial/série) é conferida no Python.
# {placeholders} = :1,:2,... (blocos de até 500 — limite do Oracle é 1000 por lista)
# codtra/nomtra vêm junto para o beat preencher a transportadora dos documentos
# importados antes de 2026-10-05 (ou fora da janela do sync) sem passada extra.
SITPED_CANCELADO = 5
SITNFV_CANCELADO = 9

QUERY_SITUACAO_PEDIDOS = f"""
    SELECT ped.codfil, ped.numped, ped.sitped, ped.codtra, tra.nomtra
    FROM E120PED ped
    LEFT JOIN E073TRA tra
        ON tra.codtra = ped.codtra
    WHERE ped.codemp = {SENIOR_CODEMP}
      AND ped.numped IN ({{placeholders}})
"""

# Também traz `qtdemb` (volumes da NF) e `chvdoe` (chave do DANFE) — o beat mantém
# `Pedido.nf_volumes`/`nf_chave` em dia para a etiqueta de volume (2026-11-09).
# `ciffob` (2026-12-04): o frete segue a nota — FOB libera a etiqueta sem transportadora.
QUERY_SITUACAO_NFS = f"""
    SELECT nfv.codfil, nfv.codsnf, nfv.numnfv, nfv.sitnfv, nfv.codtra, tra.nomtra,
           nfv.qtdemb, ide.chvdoe, nfv.ciffob
    FROM E140NFV nfv
    LEFT JOIN E073TRA tra
        ON tra.codtra = nfv.codtra
    LEFT JOIN E140IDE ide
        ON ide.codemp = nfv.codemp
       AND ide.codfil = nfv.codfil
       AND ide.codsnf = nfv.codsnf
       AND ide.numnfv = nfv.numnfv
    WHERE nfv.codemp = {SENIOR_CODEMP}
      AND nfv.numnfv IN ({{placeholders}})
"""

# Embarque (2026-11-24): E145EBQ = o embarque (placa, motorista, saída, fechamento) e
# E145NFV = as notas dele (uma linha por nota; `filnfv`/`snfnfv`/`numnfv` identificam a nota,
# `codfil` é a filial do embarque). Datas com hora em minutos desde a meia-noite (`horsai`…),
# data vazia = 31/12/1900. `sitebq`: 1 aberto, 2 fechado. Consulta indicada pela TI.
# :1 = janela em dias sobre a geração do embarque.
_SELECT_EMBARQUE = f"""
    SELECT ebq.codfil, ebq.numebq, ebq.sitebq, ebq.plavei, ebq.nommot,
           ebq.datsai, ebq.horsai, ebq.datger, ebq.horger, ebq.datfec, ebq.horfec,
           nfv.filnfv, nfv.snfnfv, nfv.numnfv
    FROM E145EBQ ebq
    JOIN E145NFV nfv
        ON nfv.codemp = ebq.codemp
       AND nfv.codfil = ebq.codfil
       AND nfv.numebq = ebq.numebq
    WHERE ebq.codemp = {SENIOR_CODEMP}
"""

QUERY_EMBARQUES_RECENTES = _SELECT_EMBARQUE + """
      AND ebq.datger >= TRUNC(SYSDATE) - :1
"""

# As mesmas colunas para notas específicas, sem janela — confirma se a nota saiu mesmo de
# todo embarque antes de desfazer um Embarcado. {placeholders} = números de NF (blocos ≤ 500).
QUERY_EMBARQUES_DAS_NOTAS = _SELECT_EMBARQUE + """
      AND nfv.numnfv IN ({placeholders})
"""

# Vínculo pedido → NF emitida (2026-10-22). A NF que nasce de um pedido não entra como
# documento próprio no Separa (é a mesma venda, conferida como pedido), mas a carta de
# correção precisa dela: só NF autorizada aceita CC-e. O elo está nos itens da nota
# (E140IPV.filped/numped). Só NF fechada; traz transportadora/frete/volumes porque a
# nota é a palavra final sobre eles. {placeholders} = números de pedido (blocos ≤ 500).
QUERY_NFS_DOS_PEDIDOS = f"""
    SELECT DISTINCT ipv.filped, ipv.numped, nfv.codfil, nfv.codsnf, nfv.numnfv,
           nfv.sitnfv, nfv.datemi, nfv.codtra, tra.nomtra, nfv.ciffob, nfv.qtdemb,
           ide.chvdoe
    FROM E140IPV ipv
    JOIN E140NFV nfv
        ON nfv.codemp = ipv.codemp
       AND nfv.codfil = ipv.codfil
       AND nfv.codsnf = ipv.codsnf
       AND nfv.numnfv = ipv.numnfv
    LEFT JOIN E073TRA tra
        ON tra.codtra = nfv.codtra
    LEFT JOIN E140IDE ide
        ON ide.codemp = nfv.codemp
       AND ide.codfil = nfv.codfil
       AND ide.codsnf = nfv.codsnf
       AND ide.numnfv = nfv.numnfv
    WHERE ipv.codemp = {SENIOR_CODEMP}
      AND ipv.numped IN ({{placeholders}})
      AND nfv.sitnfv = '2'
"""

# Caminho inverso: de qual pedido saiu um número de NF (busca por número da nota na tela
# da carta de correção). :1 = numnfv
QUERY_PEDIDOS_DA_NF = f"""
    SELECT DISTINCT ipv.filped, ipv.numped, nfv.codfil, nfv.codsnf, nfv.numnfv, nfv.sitnfv
    FROM E140IPV ipv
    JOIN E140NFV nfv
        ON nfv.codemp = ipv.codemp
       AND nfv.codfil = ipv.codfil
       AND nfv.codsnf = ipv.codsnf
       AND nfv.numnfv = ipv.numnfv
    WHERE ipv.codemp = {SENIOR_CODEMP}
      AND ipv.numnfv = :1
      AND NVL(ipv.numped, 0) > 0
"""

# Notas fiscais de venda fechadas (sitNfv=2). Até 2026-11-05 só entravam as SEM pedido de
# origem; agora entram também as que saíram de pedido, porque o galpão confere pela nota e
# um pedido pode ser faturado em várias notas (faturamento parcial — 168 pedidos com 2+ NFs
# em 30 dias). `pedidos_origem` = "filped:numped,..." (E140IPV); a decisão "é o faturamento
# de um pedido que o Separa já está conferindo → só vincula" fica no Python
# (apps.pedidos.nf_vinculo.nf_e_faturamento_em_conferencia). Numeração é por filial + série
# → ambos entram na identidade local.
_SELECT_NF = f"""
    SELECT
        nfv.codfil,
        nfv.codsnf,
        nfv.numnfv,
        nfv.codcli,
        nfv.datemi,
        nfv.ciffob,
        nfv.codtra,
        tra.nomtra,
        nfv.qtdemb,
        ide.chvdoe,
        cli.nomcli,
        (SELECT LISTAGG(DISTINCT ipv.filped || ':' || ipv.numped, ',')
                WITHIN GROUP (ORDER BY ipv.filped || ':' || ipv.numped)
           FROM E140IPV ipv
          WHERE ipv.codemp = nfv.codemp
            AND ipv.codfil = nfv.codfil
            AND ipv.codsnf = nfv.codsnf
            AND ipv.numnfv = nfv.numnfv
            AND NVL(ipv.numped, 0) > 0) AS pedidos_origem
    FROM E140NFV nfv
    LEFT JOIN E085CLI cli
        ON cli.codcli = nfv.codcli
    LEFT JOIN E073TRA tra
        ON tra.codtra = nfv.codtra
    LEFT JOIN E140IDE ide
        ON ide.codemp = nfv.codemp
       AND ide.codfil = nfv.codfil
       AND ide.codsnf = nfv.codsnf
       AND ide.numnfv = nfv.numnfv
    WHERE nfv.codemp = {SENIOR_CODEMP}
      AND nfv.sitnfv = 2
"""

# :1 = janela em dias.
QUERY_NF_PENDENTES = _SELECT_NF + """
      AND nfv.datemi >= TRUNC(SYSDATE) - :1
    ORDER BY nfv.datemi DESC
"""

# Uma NF pelo número, fora da janela — bipagem da chave do DANFE de nota que o beat ainda
# não trouxe. :1 = numnfv (filial/série conferidas no Python).
QUERY_NF_POR_NUMERO = _SELECT_NF + """
      AND nfv.numnfv = :1
"""

# Itens da NF — mesma estrutura dos itens do pedido; a quantidade é qtdfat.
# :1 = numnfv · :2 = codfil · :3 = codsnf
QUERY_ITENS_NF = f"""
    SELECT
        ipv.numnfv,
        ipv.codpro,
        ipv.codder,
        ipv.qtdfat,
        der.codbar,
        der.codgtn,
        derb.codbar AS codbar_base,
        der.comder, der.larder, der.altder,
        derb.comder AS comder_base, derb.larder AS larder_base, derb.altder AS altder_base,
        pro.despro
    FROM E140IPV ipv
    LEFT JOIN E075DER der
        ON der.codemp = {SENIOR_CODEMP}
       AND der.codpro = ipv.codpro
       AND der.codder = ipv.codder
    LEFT JOIN E075DER derb
        ON derb.codemp = {SENIOR_CODEMP}
       AND derb.codpro = ipv.codpro
       AND derb.codder = REGEXP_REPLACE(ipv.codder, '[0-9]+$', '')
    LEFT JOIN E075PRO pro
        ON pro.codemp = {SENIOR_CODEMP}
       AND pro.codpro = ipv.codpro
    WHERE ipv.codemp = {SENIOR_CODEMP}
      AND ipv.numnfv = :1
      AND ipv.codfil = :2
      AND ipv.codsnf = :3
"""


# Códigos de barras das derivações de um lote de produtos — `preencher_ean_itens`
# (itens importados antes de 2026-11-05 ficaram sem código). Os :n vêm do chamador.
QUERY_DERIVACOES = f"""
    SELECT der.codpro, der.codder, der.codbar, der.codgtn, der.comder, der.larder, der.altder
    FROM E075DER der
    WHERE der.codemp = {SENIOR_CODEMP}
      AND der.codpro IN ({{marcadores}})
"""

# Previsão de conferência (2026-12-04): multiplicador (E075DER.QTDEMB) e peças da caixa/fardo
# fechado da fábrica (USU_VAZURE_CADPRO.QUANT_PY — a view tem linhas repetidas por derivação,
# por isso o MAX/GROUP BY). Espelho em `DerivacaoQuantidade` (apps/pedidos/previsao.py).
QUERY_DERIVACAO_QTDEMB = f"""
    SELECT der.codpro, der.codder, der.qtdemb
    FROM E075DER der
    WHERE der.codemp = {SENIOR_CODEMP}
      AND der.qtdemb > 0
"""

QUERY_DERIVACAO_CAIXA = f"""
    SELECT cad.codpro, cad.codder, MAX(cad.quant_py) AS quant_py
    FROM USU_VAZURE_CADPRO cad
    WHERE cad.codemp = {SENIOR_CODEMP}
      AND cad.quant_py > 0
    GROUP BY cad.codpro, cad.codder
"""

# Embalagens (2026-12-01): cadastro E059EMB (99 = "VOLUMES", genérica, fica de fora) e a
# embalagem de cada derivação (E075DER.CODEMB, sendo preenchido no Senior). Medidas em metros.
# Só as embalagens de 1 a EMBALAGEM_CODIGO_MAX entram no Separa (ordem recebida em 2026-12-08):
# acima de 90 ficam as genéricas pedidas por outros setores (97 CAIXA, 98 FARDO, 99 VOLUMES, sem
# medidas), que não devem aparecer na escolha do conferente. A que sai da leitura fica inativa
# no Separa (o volume que já a usa continua com ela).
EMBALAGEM_CODIGO_MAX = 90

QUERY_EMBALAGENS = f"""
    SELECT emb.codemb, emb.desemb, emb.abremb, emb.comemb, emb.laremb, emb.altemb
    FROM E059EMB emb
    WHERE emb.codemb > 0 AND emb.codemb <= {EMBALAGEM_CODIGO_MAX}
"""

QUERY_EMBALAGEM_DERIVACOES = f"""
    SELECT der.codpro, der.codder, der.codemb
    FROM E075DER der
    WHERE der.codemp = {SENIOR_CODEMP}
      AND der.codemb > 0 AND der.codemb <= {EMBALAGEM_CODIGO_MAX}
"""

# Fardo fechado da fábrica (2026-11-05): a etiqueta do fardo traz a OP do Sisplan
# (só dígitos, sem tamanho fixo, menos de 13) e a view da TI lista o que vai dentro. Uma OP = um fardo.
# Fica no schema REPORTS (o pool troca o current_schema para o do Senior).
QUERY_OP_PRODUTOS = """
    SELECT op, codpro, codbar, tam, qtd
    FROM REPORTS.USU_OP_PRODUTOS
    WHERE op = :1
"""
