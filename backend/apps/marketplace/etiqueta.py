"""A etiqueta do marketplace guardada em `EnvioMarketplace` → bytes para a impressora (2026-12-23).

O arquivo é guardado como veio do marketplace (`fluxo._passo_etiqueta`). Aqui ele é aberto só na
hora de imprimir: zip (no Brasil a térmica da Shopee vem assim: o ZPL num .txt + um PDF), ZPL
solto ou PDF. Só ZPL vai para a Zebra; o resto vira `SemZpl` com o motivo, e nada é enviado.

A etiqueta traz nome e endereço do comprador: o conteúdo nunca entra em log, em `PedidoLog` nem
em mensagem de erro — só o tipo dos arquivos e o tamanho.

Nenhum arquivo de verdade foi visto até 23/12/2026: o formato vem da documentação da Shopee.
`manage.py marketplace_passo <nota>` mostra o que veio dentro do arquivo (`descrever`).
"""
import io
import re
import zipfile

MEMBRO_MAX = 2 * 1024 * 1024      # maior arquivo lido de dentro do zip (etiqueta em ZPL tem alguns KB)
MEMBROS_MAX = 30                  # arquivos olhados dentro do zip
_BOM = b'\xef\xbb\xbf'


class SemZpl(Exception):
    """O arquivo guardado não tem etiqueta que a impressora térmica entenda."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


def _tem_zpl(dados: bytes) -> bool:
    maiusculas = dados.upper()
    inicio = maiusculas.find(b'^XA')
    return inicio >= 0 and maiusculas.find(b'^XZ', inicio) > inicio


def _tipo(nome: str, dados: bytes | None = None) -> str:
    if dados is not None:
        if _tem_zpl(dados):
            return 'zpl'
        if dados.lstrip()[:4] == b'%PDF':
            return 'pdf'
    ext = nome.rsplit('.', 1)[-1].lower() if '.' in nome else ''
    return ext[:8] or 'sem extensão'


def _membros(arquivo: bytes) -> list[dict]:
    """Os arquivos de dentro do zip: `{nome, bytes, tipo, dados}` (`dados` = None quando é grande
    demais para ler). Levanta `SemZpl` se o zip não abre."""
    try:
        with zipfile.ZipFile(io.BytesIO(arquivo)) as zf:
            saida = []
            for info in zf.infolist()[:MEMBROS_MAX]:
                if info.is_dir():
                    continue
                dados = None
                if info.file_size <= MEMBRO_MAX:
                    with zf.open(info) as f:
                        lido = f.read(MEMBRO_MAX + 1)      # o tamanho declarado pode mentir
                    if len(lido) <= MEMBRO_MAX:
                        dados = lido
                saida.append({'nome': info.filename, 'bytes': info.file_size,
                              'tipo': _tipo(info.filename, dados), 'dados': dados})
            return saida
    except SemZpl:
        raise
    except Exception:      # zip quebrado, com senha, método desconhecido…
        raise SemZpl('o arquivo da etiqueta que veio do marketplace não abre (zip com defeito)')


def _e_zip(arquivo: bytes) -> bool:
    return arquivo[:2] == b'PK'


def descrever(arquivo: bytes) -> list[dict]:
    """O que veio no arquivo, sem o conteúdo: `[{nome, bytes, tipo}]` — para o comando de uma nota."""
    arquivo = bytes(arquivo or b'')
    if not arquivo:
        return []
    if _e_zip(arquivo):
        try:
            return [{'nome': m['nome'], 'bytes': m['bytes'], 'tipo': m['tipo']} for m in _membros(arquivo)]
        except SemZpl:
            return [{'nome': '(zip que não abre)', 'bytes': len(arquivo), 'tipo': 'zip com defeito'}]
    return [{'nome': '(arquivo solto)', 'bytes': len(arquivo), 'tipo': _tipo('', arquivo)}]


def extrair_zpl(arquivo: bytes) -> tuple[bytes, int]:
    """Os bytes a mandar para a impressora e quantas etiquetas (`^XA`) há neles.
    Os bytes saem como vieram — o ZPL do marketplace pode estar em UTF-8 —, só sem o BOM e com a
    origem zerada no começo de cada etiqueta (`_com_origem`). Levanta `SemZpl` quando não há ZPL."""
    arquivo = bytes(arquivo or b'')
    if not arquivo:
        raise SemZpl('a etiqueta do marketplace não está guardada')
    if _e_zip(arquivo):
        membros = _membros(arquivo)
        partes = [m['dados'] for m in sorted(membros, key=lambda m: m['nome']) if m['tipo'] == 'zpl']
        if not partes:
            tipos = sorted({m['tipo'] for m in membros})
            dentro = ', '.join(tipos) if tipos else 'nada'
            raise SemZpl('o arquivo que veio do marketplace não traz a etiqueta para impressora térmica '
                         f'(dentro dele: {dentro})')
        zpl = b'\r\n'.join(p[len(_BOM):] if p.startswith(_BOM) else p for p in partes)
    elif _tem_zpl(arquivo):
        zpl = arquivo[len(_BOM):] if arquivo.startswith(_BOM) else arquivo
    elif arquivo.lstrip()[:4] == b'%PDF':
        raise SemZpl('a etiqueta do marketplace veio em PDF — não dá para mandar para a impressora de etiquetas')
    else:
        raise SemZpl('a etiqueta do marketplace veio num formato que a impressora de etiquetas não entende')
    return _com_origem(zpl), max(zpl.upper().count(b'^XA'), 1)


_XA = re.compile(rb'\^XA', re.IGNORECASE)


def _com_origem(zpl: bytes) -> bytes:
    """Põe `^LH0,0` logo depois de cada `^XA`. A origem (`^LH`) fica guardada na impressora até
    alguém mudar, e a etiqueta de volume do Separa deixa a dela em 3 mm: sem isto, a etiqueta do
    marketplace sairia deslocada (ou não) conforme o que a impressora imprimiu antes. Se a etiqueta
    do marketplace define a própria origem, a dela vem depois e vale. O resto não é tocado."""
    return _XA.sub(lambda m: m.group(0) + b'^LH0,0', zpl)


# Comandos ZPL cujo efeito FICA na impressora depois da etiqueta (até mudar ou desligar). A
# etiqueta de volume do Separa redefine largura, comprimento e origem (^PW, ^LL, ^LH) a cada
# impressão; os outros, se a etiqueta do marketplace mexer, podem aparecer na etiqueta seguinte.
_FICAM = re.compile(rb'(\^(?:CI|PO|LS|LT|FW|CF|MD|PR|MM|MN|MT|PW|LL|LH|JU)|~SD)([0-9A-Za-z,.\-]{0,12})', re.IGNORECASE)


def comandos_que_ficam(arquivo: bytes) -> list[str]:
    """Os comandos da etiqueta que mudam o estado da impressora ("^CI28", "^POI"…), sem repetir —
    para conferir a primeira etiqueta de verdade. Não é conteúdo da etiqueta (nada do comprador)."""
    try:
        zpl, _ = extrair_zpl(arquivo)
    except SemZpl:
        return []
    achados = {(m.group(1) + m.group(2)).decode('ascii', 'replace').upper() for m in _FICAM.finditer(zpl)}
    achados.discard('^LH0,0')      # a que o próprio Separa põe
    return sorted(achados)


# Formatos (`EnvioMarketplace.etiqueta_formato`) que já se sabe, sem abrir o arquivo, que não imprimem
FORMATOS_SEM_ZPL = {
    'pdf': 'a etiqueta do marketplace veio em PDF — não dá para mandar para a impressora de etiquetas',
    'html': 'a etiqueta do marketplace veio como página, não como etiqueta para a impressora',
}


def guardada(pedido) -> dict | None:
    """`{canal, canal_label, formato}` da etiqueta do marketplace guardada para o documento, ou
    None. Uma consulta leve (sem o arquivo), lembrada no próprio objeto — as listas perguntam
    mais de uma vez por linha."""
    if hasattr(pedido, '_etiqueta_marketplace'):
        return pedido._etiqueta_marketplace
    from .models import EnvioMarketplace
    linha = (EnvioMarketplace.objects
             .filter(pedido_id=pedido.pk, etiqueta_baixada_em__isnull=False, etiqueta__isnull=False)
             .values('canal', 'etiqueta_formato').first())
    resultado = None
    if linha:
        canal = linha['canal'] or ''
        resultado = {'canal': canal,
                     'canal_label': dict(EnvioMarketplace.Canal.choices).get(canal, canal or 'marketplace'),
                     'formato': linha['etiqueta_formato'] or ''}
    pedido._etiqueta_marketplace = resultado
    return resultado


def arquivo_guardado(pedido) -> bytes:
    from .models import EnvioMarketplace
    bruto = (EnvioMarketplace.objects.filter(pedido_id=pedido.pk)
             .values_list('etiqueta', flat=True).first())
    return bytes(bruto) if bruto else b''
