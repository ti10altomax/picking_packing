"""Arquivo .xlsx com várias abas, escrito à mão com `zipfile` (sem dependência nova) — o mesmo
formato do Relatório geral (`relatorio_geral_exportar`, que continua com o escritor dele):
cabeçalho em negrito e congelado, filtro ligado, data como data e número como número.

`xlsx([(nome da aba, [(título da coluna, largura), …], linhas), …])` → bytes.
"""
import io
import zipfile
from xml.sax.saxutils import escape, quoteattr

from .relatorio_geral_exportar import _celula, _ref

_ESTILOS = (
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


def _aba(colunas, linhas) -> tuple[str, int]:
    xml = [f'<row r="1">{"".join(_celula(i, 1, c[0], 2) for i, c in enumerate(colunas))}</row>']
    n = 1
    for linha in linhas:
        n += 1
        xml.append(f'<row r="{n}">{"".join(_celula(i, n, v) for i, v in enumerate(linha))}</row>')
    larguras = ''.join(
        f'<col min="{i + 1}" max="{i + 1}" width="{c[1]}" customWidth="1"/>' for i, c in enumerate(colunas))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{larguras}</cols>'
        f'<sheetData>{"".join(xml)}</sheetData>'
        f'<autoFilter ref="A1:{_ref(len(colunas) - 1, n)}"/>'
        '</worksheet>'
    ), n


def xlsx(abas) -> bytes:
    planilhas, nomes_definidos, folhas, tipos, relacoes = {}, [], [], [], []
    for i, (nome, colunas, linhas) in enumerate(abas, start=1):
        xml, n = _aba(colunas, linhas)
        planilhas[f'xl/worksheets/sheet{i}.xml'] = xml
        folhas.append(f'<sheet name={quoteattr(nome)} sheetId="{i}" r:id="rId{i}"/>')
        ultima = _ref(len(colunas) - 1, 1)[:-1]
        nomes_definidos.append(
            f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i - 1}" hidden="1">'
            f"{escape(chr(39) + nome + chr(39))}!$A$1:${ultima}${n}</definedName>")
        tipos.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                     'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        relacoes.append(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                        f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>')
    arquivos = {
        '[Content_Types].xml': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            f'{"".join(tipos)}'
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
            f'<sheets>{"".join(folhas)}</sheets>'
            f'<definedNames>{"".join(nomes_definidos)}</definedNames>'
            '</workbook>'),
        'xl/_rels/workbook.xml.rels': (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(relacoes)}'
            f'<Relationship Id="rId{len(relacoes) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>'),
        'xl/styles.xml': _ESTILOS,
        **planilhas,
    }
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, 'w', zipfile.ZIP_DEFLATED) as z:
        for nome, conteudo in arquivos.items():
            z.writestr(nome, conteudo)
    return saida.getvalue()
