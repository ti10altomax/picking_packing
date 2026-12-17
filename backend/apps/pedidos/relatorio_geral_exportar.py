"""Exportar o Relatório geral em Excel (.xlsx) e PDF (2026-12-11, pedido do usuário).

Exporta a situação escolhida inteira (todas as páginas), na ordem da tela. As mesmas colunas
da tela, em texto pronto (`COLUNAS`).

- **Excel**: .xlsx escrito à mão com `zipfile` (o formato é um zip de XML) — sem dependência
  nova. Datas como data de verdade (dá para filtrar/ordenar no Excel), volumes como número,
  cabeçalho em negrito, primeira linha congelada e filtro ligado.
- **PDF**: `reportlab` (já estava nas dependências), A4 deitado, cabeçalho das colunas repetido
  em cada página, "página N" no rodapé.
"""
import datetime as dt
import io
import zipfile
from xml.sax.saxutils import escape

from django.utils import timezone

from . import relatorio_geral

# (título, largura no Excel, largura no PDF em mm)
COLUNAS = [
    ('Sequência', 22, 26),
    ('Documento', 11, 16),
    ('Pedido', 14, 18),
    ('Cliente', 40, 52),
    ('Conferido em', 16, 21),
    ('Conferente', 14, 18),
    ('Separador', 16, 18),
    ('Volumes', 9, 11),
    ('Tipos de volume', 26, 28),
    ('Embarcado em', 16, 21),
    ('Situação', 16, 22),
    ('Tempo de conferência', 12, 16),
]
COL_DATAS = (4, 9)      # Conferido em, Embarcado em
COL_NUMERO = 7          # Volumes
BLOCO_PDF = 500


def duracao(s):
    if s is None:
        return ''
    if s < 60:
        return f'{s}s'
    minutos = s // 60
    if minutos < 60:
        return f'{minutos}min'
    h = minutos // 60
    if h < 24:
        return f'{h}h{minutos % 60:02d}'
    return f'{h // 24}d {h % 24}h'


def _local(d):
    return timezone.localtime(d) if d else None


def _valores(linha):
    seq = linha['sequencia']
    rotulo_seq = ''
    if seq:
        rotulo_seq = f"Sequência {seq['numero']}" + (f" · {seq['descricao']}" if seq['descricao'] else '')
    return [
        rotulo_seq,
        linha['documento'] or '',
        ', '.join(linha['pedidos']),
        linha['cliente'] or '',
        _local(linha['conferido_em']),
        linha['conferente'] or '',
        linha['separador'] or '',
        linha['volumes'] or None,
        ' · '.join(f"{t['qtd']} {t['tipo']}" for t in linha['tipos_volumes']),
        _local(linha['embarcado_em']),
        linha['status_label'],
        duracao(linha['tempo_conferencia_s']),
    ]


def periodo(de, ate):
    """' · emitidos de 01/12/2026 a 11/12/2026' (vazio sem filtro de data)."""
    if de and ate:
        return f' · emitidos de {de:%d/%m/%Y} a {ate:%d/%m/%Y}'
    if de:
        return f' · emitidos a partir de {de:%d/%m/%Y}'
    if ate:
        return f' · emitidos até {ate:%d/%m/%Y}'
    return ''


def nome_arquivo(situacao, extensao):
    rotulo = relatorio_geral.rotulo_situacao(situacao).lower().replace(' ', '-')
    for a, b in (('ç', 'c'), ('ã', 'a'), ('í', 'i'), ('ú', 'u'), ('á', 'a'), ('é', 'e'), ('õ', 'o')):
        rotulo = rotulo.replace(a, b)
    return f"relatorio-geral-{rotulo}-{timezone.localtime():%Y-%m-%d-%H%M}.{extensao}"


# --------------------------------------------------------------------------- Excel

def _ref(col, linha):
    letras = ''
    col += 1
    while col:
        col, resto = divmod(col - 1, 26)
        letras = chr(65 + resto) + letras
    return f'{letras}{linha}'


def _serial_excel(d: dt.datetime) -> float:
    d = d.replace(tzinfo=None)
    return (d - dt.datetime(1899, 12, 30)).total_seconds() / 86400


def _celula(col, linha, valor, estilo=0):
    ref = _ref(col, linha)
    s = f' s="{estilo}"' if estilo else ''
    if valor is None or valor == '':
        return ''
    if isinstance(valor, dt.datetime):
        return f'<c r="{ref}" s="1"><v>{_serial_excel(valor):.6f}</v></c>'
    if isinstance(valor, (int, float)):
        return f'<c r="{ref}"{s}><v>{valor}</v></c>'
    return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{escape(str(valor))}</t></is></c>'


def excel(situacao='', de=None, ate=None, empresas=None) -> bytes:
    linhas_xml = []
    cab = ''.join(_celula(i, 1, c[0], 2) for i, c in enumerate(COLUNAS))
    linhas_xml.append(f'<row r="1">{cab}</row>')
    n = 1
    for linha in relatorio_geral.todas_as_linhas(situacao, de, ate, empresas):
        n += 1
        celulas = ''.join(_celula(i, n, v) for i, v in enumerate(_valores(linha)))
        linhas_xml.append(f'<row r="{n}">{celulas}</row>')

    ultima = _ref(len(COLUNAS) - 1, max(n, 1))
    larguras = ''.join(
        f'<col min="{i + 1}" max="{i + 1}" width="{c[1]}" customWidth="1"/>' for i, c in enumerate(COLUNAS))
    planilha = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{larguras}</cols>'
        f'<sheetData>{"".join(linhas_xml)}</sheetData>'
        f'<autoFilter ref="A1:{ultima}"/>'
        '</worksheet>'
    )
    estilos = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy hh:mm"/></numFmts>'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>'
    )
    arquivos = {
        '[Content_Types].xml': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>'),
        '_rels/.rels': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'),
        'xl/workbook.xml': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Relatório geral" sheetId="1" r:id="rId1"/></sheets>'
            '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
            f"'Relatório geral'!$A$1:${_ref(len(COLUNAS) - 1, 1)[:-1]}${max(n, 1)}</definedName></definedNames>"
            '</workbook>'),
        'xl/_rels/workbook.xml.rels': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>'),
        'xl/styles.xml': estilos,
        'xl/worksheets/sheet1.xml': planilha,
    }
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, 'w', zipfile.ZIP_DEFLATED) as z:
        for nome, conteudo in arquivos.items():
            z.writestr(nome, conteudo)
    return saida.getvalue()


# --------------------------------------------------------------------------- PDF

def pdf(situacao='', de=None, ate=None, empresas=None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    gerado = timezone.localtime()
    rotulo = relatorio_geral.rotulo_situacao(situacao) + periodo(de, ate)
    celula = ParagraphStyle('celula', fontName='Helvetica', fontSize=6.5, leading=8)
    cabeca = ParagraphStyle('cabeca', parent=celula, fontName='Helvetica-Bold')
    titulo = ParagraphStyle('titulo', fontName='Helvetica-Bold', fontSize=12, leading=15)
    sub = ParagraphStyle('sub', fontName='Helvetica', fontSize=8, leading=10, textColor=colors.HexColor('#57534e'))

    def texto(v):
        if v is None or v == '':
            return '—'
        if isinstance(v, dt.datetime):
            return f'{v:%d/%m/%y %H:%M}'
        return escape(str(v))

    # Paragraph (quebra de linha) só nas colunas de texto longo; o resto vai como texto simples,
    # que é muito mais rápido — 27 mil linhas com Paragraph em tudo passavam de 3 minutos.
    # Tabelas em blocos de BLOCO_PDF linhas (repetindo o cabeçalho) em vez de uma só gigante.
    longas = {0, 3, 8}
    estilo = TableStyle([
        ('FONT', (0, 0), (-1, -1), 'Helvetica', 6.5, 8),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e7e5e4')),
        ('LINEBELOW', (0, 0), (-1, -1), 0.25, colors.HexColor('#d6d3d1')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (COL_NUMERO, 0), (COL_NUMERO, -1), 'RIGHT'),
        ('RIGHTPADDING', (COL_NUMERO, 0), (COL_NUMERO, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 1.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
    ])
    cabecalho = [Paragraph(escape(c[0]), cabeca) for c in COLUNAS]
    larguras = [c[2] * mm for c in COLUNAS]

    def bloco_tabela(linhas):
        t = LongTable([cabecalho] + linhas, colWidths=larguras, repeatRows=1)
        t.setStyle(estilo)
        return t

    def celula_pdf(i, v):
        if i in longas and v:
            return Paragraph(texto(v), celula)
        if isinstance(v, dt.datetime):
            return f'{v:%d/%m/%y %H:%M}'
        return '—' if v is None or v == '' else str(v)

    tabelas, atual, total = [], [], 0
    for linha in relatorio_geral.todas_as_linhas(situacao, de, ate, empresas):
        total += 1
        atual.append([celula_pdf(i, v) for i, v in enumerate(_valores(linha))])
        if len(atual) == BLOCO_PDF:
            tabelas.append(bloco_tabela(atual))
            atual = []
    if atual or not tabelas:
        tabelas.append(bloco_tabela(atual))

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(colors.HexColor('#57534e'))
        canvas.drawString(10 * mm, 6 * mm, f'Separa — Relatório geral · {rotulo} · gerado em {gerado:%d/%m/%Y %H:%M}')
        canvas.drawRightString(landscape(A4)[0] - 10 * mm, 6 * mm, f'página {doc.page}')
        canvas.restoreState()

    saida = io.BytesIO()
    doc = SimpleDocTemplate(
        saida, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm, topMargin=10 * mm, bottomMargin=12 * mm,
        title='Separa — Relatório geral',
    )
    doc.build([
        Paragraph('Separa — Relatório geral', titulo),
        Paragraph(f'Situação: {escape(rotulo)} · {total:,} documento(s) · gerado em {gerado:%d/%m/%Y %H:%M} · emissão mais recente primeiro'
                  .replace(',', '.'), sub),
        Spacer(1, 3 * mm),
        *tabelas,
    ], onFirstPage=rodape, onLaterPages=rodape)
    return saida.getvalue()
