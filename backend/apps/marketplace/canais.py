"""De qual marketplace é a nota e qual é o pedido lá (2026-12-23). Módulo puro, sem Django.

A nota do e-commerce nasce de um pedido lançado no Senior pela Clicvenda, e a observação
da nota (`E140NFV.OBSNFV`) traz "Pedido Nº X integrado pelo Clicvenda" — X é o número do
pedido NO MARKETPLACE. O XML da nota não diz o marketplace (conferido em 21/12).

O formato do número dá só um PALPITE do canal; quem confirma é a consulta ao marketplace
(o pedido existe lá). Conferido em produção em 23/12, só leitura: 192 notas com número no
formato da Shopee, 192 pedidos achados na Shopee, nenhum repetido. Os outros formatos
(Mercado Livre, TikTok, site) são dedução ainda não conferida com a plataforma.
"""
import re

SHOPEE = 'shopee'
MERCADO_LIVRE = 'mercado_livre'
TIKTOK = 'tiktok'
SITE = 'site'

_RE_OBSERVACAO = re.compile(r'Pedido\s+N\S{0,2}\s*([A-Za-z0-9][A-Za-z0-9\-]{5,40})\s+integrado', re.I)

# (canal, formato) — o primeiro que casa. Só o da Shopee foi conferido com a plataforma.
_FORMATOS = (
    (SHOPEE, re.compile(r'^\d{6}[0-9A-Z]{8}$')),          # AAMMDD + 8 letras/dígitos (14)
    (TIKTOK, re.compile(r'^\d{18}$')),                    # dedução (10/12)
    (MERCADO_LIVRE, re.compile(r'^2000\d{12}$')),         # dedução (08/12)
    (SITE, re.compile(r'^\d{13}-\d{2}$')),                # VTEX — dedução (08/12)
)


def numero_do_pedido(observacao) -> str:
    """O número do pedido do marketplace escrito na observação da nota, ou ''."""
    m = _RE_OBSERVACAO.search(str(observacao or ''))
    return m.group(1).strip().upper() if m else ''


def palpite(numero: str) -> str:
    """Canal sugerido pelo formato do número, ou '' se não parece com nenhum."""
    numero = (numero or '').strip().upper()
    for canal, formato in _FORMATOS:
        if formato.match(numero):
            return canal
    return ''
