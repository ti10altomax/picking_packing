"""XML da NF-e pelo web service do SDE do Senior (2026-12-23). Só leitura.

O SDE (serviço de documentos eletrônicos) devolve o XML autorizado da nota (`nfeProc`) pela
operação `BaixarXml` — `usuario`, `senha`, `tipoDocumento` 1, `chave` (44 dígitos) e
`cnpjFilial`. O XML vem em base64. É dele que saem os dados da nota informados aos
marketplaces (e, nos que pedem o arquivo, o próprio XML).

O usuário do SDE é liberado por filial: o que está configurado hoje lê a Ameizin (empresa 8,
filial 1) e NÃO lê a Altomax (resposta 999). Nunca logar usuário, senha nem o XML (tem dados
do cliente).
"""
import base64
import re
import threading
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings

from . import oracle

TIPO_NFE = 1
_cliente = None
_trava = threading.Lock()

# CNPJ da filial (E070FIL) — o web service pede junto com a chave. :1 = codfil
QUERY_CNPJ_FILIAL = """
    SELECT fil.numcgc
      FROM E070FIL fil
     WHERE fil.codemp = {codemp}
       AND fil.codfil = :1
"""


class SdeNaoConfigurado(Exception):
    """Falta o endereço, o usuário ou a senha do web service no ambiente."""


class SdeForaDoAr(Exception):
    """Não deu para falar com o SDE (rede, tempo esgotado)."""


class ErroSde(Exception):
    """O SDE respondeu que não (nota inexistente, usuário sem acesso à filial…)."""

    def __init__(self, codigo, mensagem=''):
        self.codigo = str(codigo or 'erro')
        self.mensagem = str(mensagem or '')
        super().__init__(f'{self.codigo}: {self.mensagem}')


def configurado() -> bool:
    return bool(settings.SENIOR_WSDL_XML and settings.SENIOR_WSDL_XML_USER and settings.SENIOR_WSDL_XML_PASSWORD)


def _servico():
    global _cliente
    if _cliente is None:
        with _trava:
            if _cliente is None:
                from zeep import Client
                from zeep.transports import Transport
                wsdl = settings.SENIOR_WSDL_XML
                if 'wsdl' not in wsdl.lower():
                    wsdl += '?wsdl'
                _cliente = Client(wsdl, transport=Transport(timeout=20, operation_timeout=40))
    return _cliente.service


def cnpj_da_filial(codemp, codfil) -> int:
    linhas = oracle.fetch(oracle.sql(QUERY_CNPJ_FILIAL, codemp), [int(codfil)])
    if not linhas or not linhas[0].get('numcgc'):
        raise ErroSde('sem_cnpj', f'filial {codfil} da empresa {codemp} sem CNPJ no Senior')
    return int(linhas[0]['numcgc'])


def baixar_xml(chave: str, cnpj_filial: int) -> bytes:
    """O XML autorizado (`nfeProc`) da nota, em bytes, exatamente como o SDE devolve (é o
    arquivo enviado ao marketplace). Levanta SdeNaoConfigurado / SdeForaDoAr / ErroSde."""
    if not configurado():
        raise SdeNaoConfigurado()
    chave = re.sub(r'\D', '', str(chave or ''))
    if len(chave) != 44:
        raise ErroSde('chave_invalida', 'a chave da nota precisa ter 44 dígitos')
    try:
        r = _servico().BaixarXml(usuario=settings.SENIOR_WSDL_XML_USER, senha=settings.SENIOR_WSDL_XML_PASSWORD,
                                 tipoDocumento=TIPO_NFE, chave=chave, cnpjFilial=int(cnpj_filial))
    except Exception as e:
        # a mensagem do zeep pode trazer o envelope com usuário e senha: fica só o tipo do erro
        raise SdeForaDoAr(type(e).__name__) from None
    if not getattr(r, 'Sucesso', False):
        raise ErroSde(getattr(r, 'Codigo', ''), getattr(r, 'Mensagem', ''))
    from zeep.helpers import serialize_object
    bruto = serialize_object(getattr(r, 'Xmls', None))
    if isinstance(bruto, dict):                    # o zeep embrulha a lista: {'string': [...]}
        bruto = next(iter(bruto.values()), None)
    if isinstance(bruto, str):
        bruto = [bruto]
    if isinstance(bruto, bytes):
        bruto = [bruto]
    xml = next((x for x in (bruto or []) if isinstance(x, (str, bytes)) and x.strip()), b'')
    if isinstance(xml, str):
        xml = xml.strip()
        if xml.startswith('<'):
            xml = xml.encode('utf-8')
        else:                                      # vem em base64
            try:
                xml = base64.b64decode(xml, validate=False)
            except ValueError:
                raise ErroSde('xml_ilegivel', 'o SDE devolveu um XML que não consegui ler') from None
    if b'<infNFe' not in xml:
        raise ErroSde('sem_xml', 'o SDE não devolveu o XML da nota')
    return xml


def xml_do_documento(pedido) -> bytes:
    """O XML da nota de um documento do Separa (nota fiscal com a chave já conhecida)."""
    from apps.core.empresas import codemp_de
    chave = (pedido.nf_chave or '').strip()
    if len(chave) != 44:
        raise ErroSde('sem_chave', 'a nota ainda não tem a chave de acesso no Separa')
    codfil = pedido.nf_codfil or pedido.codfil
    return baixar_xml(chave, cnpj_da_filial(codemp_de(pedido), codfil))


def _tag(xml: str, nome: str, dentro: str = '') -> str:
    """Texto da primeira tag `nome` (dentro do bloco `dentro`, se informado)."""
    if dentro:
        m = re.search(r'<%s[\s>].*?</%s>' % (dentro, dentro), xml, re.S)
        xml = m.group(0) if m else ''
    m = re.search(r'<%s>([^<]*)</%s>' % (nome, nome), xml)
    return m.group(1).strip() if m else ''


def _valor(texto: str):
    try:
        return Decimal(texto)
    except (InvalidOperation, TypeError):
        return None


def dados_da_nota(xml) -> dict:
    """Os campos da NF-e que os marketplaces pedem, lidos do XML autorizado (bytes ou texto).

    `chave` (44), `numero`, `serie`, `emissao` (datetime com fuso, como está no XML),
    `valor_total` (vNF), `valor_produtos` (vProd do total), `cfop` (do primeiro item),
    `protocolo`, `modelo` (55 = NF-e) e `presenca` (indPres). Campo ausente vem vazio / None — quem usa decide se dá para seguir."""
    if isinstance(xml, bytes):
        xml = xml.decode('utf-8', 'replace')
    chave = _tag(xml, 'chNFe', 'infProt')
    if not chave:
        m = re.search(r'<infNFe[^>]*\bId="NFe(\d{44})"', xml)
        chave = m.group(1) if m else ''
    emissao = None
    bruto = _tag(xml, 'dhEmi', 'ide')
    if bruto:
        try:
            emissao = datetime.fromisoformat(bruto)
        except ValueError:
            emissao = None
    return {
        'chave': chave,
        'numero': _tag(xml, 'nNF', 'ide'),
        'serie': _tag(xml, 'serie', 'ide'),
        'emissao': emissao,
        'valor_total': _valor(_tag(xml, 'vNF', 'ICMSTot')),
        'valor_produtos': _valor(_tag(xml, 'vProd', 'ICMSTot')),
        'cfop': _tag(xml, 'CFOP', 'det'),
        'protocolo': _tag(xml, 'nProt', 'infProt'),
        'modelo': _tag(xml, 'mod', 'ide'),
        'presenca': _tag(xml, 'indPres', 'ide'),
    }
