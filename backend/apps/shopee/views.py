"""Rotas da autorização da loja na Shopee: a ida (`autorizar`, 2026-12-22) e a volta
(`retorno`, 2026-12-21).

Depois que a loja confirma a autorização na Shopee, o NAVEGADOR de quem
autorizou é mandado para o endereço cadastrado no aplicativo com `code` (vale
uma vez, 10 minutos) e `shop_id` (ou `main_account_id`, quando a autorização foi
feita pela conta principal). A Shopee não chama este endereço — quem chega aqui
é uma pessoa, sem login no Separa; por isso a resposta é uma página, não JSON.

O que a rota faz: confere que é a loja configurada, troca o código pelos tokens
e guarda. Sem `code` no endereço ela só mostra uma página dizendo para que
serve (dá para abrir e ver que o endereço responde, sem chamar a Shopee).
"""
import logging
import re

from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from . import cliente, servicos

logger = logging.getLogger(__name__)

_CODIGO = re.compile(r'^[A-Za-z0-9_\-]{8,200}$')
_NUMERO = re.compile(r'^\d{1,18}$')

# O endereço é público: no máximo N trocas por minuto (por processo) vão à Shopee.
LIMITE_POR_MINUTO = 6
_CHAVE_LIMITE = 'shopee:retorno:tentativas'


def _pagina(titulo: str, corpo: str, *, status: int = 200, tom: str = 'neutro') -> HttpResponse:
    cor = {'ok': '#15803d', 'erro': '#b91c1c', 'neutro': '#78716c'}[tom]
    html = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><meta name="referrer" content="no-referrer">
<title>Separa · Shopee</title>
<style>
  body{{margin:0;font-family:system-ui,Roboto,sans-serif;background:#faf9f5;color:#1c1917;padding:32px 20px;max-width:640px}}
  .marca{{color:#78716c;margin:0 0 20px;font-size:15px}}
  h1{{font-size:26px;margin:0 0 12px;color:{cor}}}
  p{{font-size:17px;line-height:1.5;margin:0 0 12px}} .fraco{{color:#78716c;font-size:15px}}
  code{{background:#e7e5e4;padding:1px 5px;border-radius:5px}}
  .botao{{display:inline-block;background:#1c1917;color:#fafaf9;text-decoration:none;font-weight:600;
          padding:14px 22px;border-radius:10px;margin:8px 0}}
  @media (prefers-color-scheme:dark){{body{{background:#0c0a09;color:#fafaf9}} code{{background:#292524}}
          .botao{{background:#fafaf9;color:#1c1917}}}}
</style></head><body>
<p class="marca">Separa · Shopee</p>
<h1>{escape(titulo)}</h1>
{corpo}
</body></html>"""
    resp = HttpResponse(html, status=status)
    # o endereço traz o código da autorização: nada de cache nem de Referer
    resp['Cache-Control'] = 'no-store'
    resp['Referrer-Policy'] = 'no-referrer'
    # Resposta 4xx/5xx: o `django.request` logaria o objeto da requisição, e o log em JSON
    # de produção o escreve por extenso — endereço completo, com o código da autorização.
    # Esta marca é a que o próprio Django usa para não logar duas vezes; a linha de acesso
    # do Separa (LogRequisicaoMiddleware, só o caminho) e os avisos daqui continuam saindo.
    resp._has_been_logged = True
    return resp


def _passou_do_limite() -> bool:
    cache.add(_CHAVE_LIMITE, 0, timeout=60)
    try:
        return cache.incr(_CHAVE_LIMITE) > LIMITE_POR_MINUTO
    except ValueError:      # a chave venceu entre o add e o incr
        cache.set(_CHAVE_LIMITE, 1, timeout=60)
        return False


def _quando(dt) -> str:
    return timezone.localtime(dt).strftime('%d/%m/%Y %H:%M')


def _pronto_para_autorizar() -> bool:
    # Sem a renovação ligada a autorização deixaria de servir em 4 horas: não oferecer.
    return cliente.pode_autorizar() and servicos.renovacao_ligada()


def autorizar(request):
    """Manda o navegador para a página da Shopee onde a loja autoriza o Separa (2026-12-22).

    Depois de confirmar lá, a Shopee devolve o navegador para a rota de retorno. Não chama
    a Shopee daqui e o link não leva segredo (só o partner id e o endereço de retorno).
    """
    if request.method != 'GET':
        return _pagina('Autorizar a loja na Shopee', '<p>Esta página só é aberta pelo navegador.</p>',
                       status=405, tom='erro')
    link = cliente.link_autorizacao() if _pronto_para_autorizar() else None
    if not link:
        return _pagina(
            'O Separa não está pronto para a autorização',
            '<p>Faltam dados da Shopee neste servidor (aplicativo, endereço de retorno ou a renovação '
            f'dos tokens). Veja o que falta em <a href="{reverse("shopee_retorno")}">'
            'endereço de retorno</a> e avise a TI.</p>',
            # 409 e não 503: não é falha do servidor (no dev é o estado normal) — um 5xx
            # contaria como erro em Admin → Desempenho e na sonda de empresas.
            status=409, tom='erro')
    logger.info('Shopee: link de autorização aberto')
    resp = HttpResponseRedirect(link)
    resp['Cache-Control'] = 'no-store'
    return resp


def retorno(request):
    if request.method != 'GET':     # sem @require_GET: o 405 dele iria para o log com o endereço completo
        return _pagina('Endereço de retorno da Shopee', '<p>Esta página só é aberta pelo navegador.</p>',
                       status=405, tom='erro')
    try:
        return _retorno(request)
    except Exception:
        # Erro inesperado (o 500 do Django logaria o endereço completo). O traceback não traz
        # o código nem os tokens — só nomes de arquivo e linha.
        logger.exception('Shopee: erro inesperado na rota de retorno')
        return _pagina(
            'Algo deu errado no Separa',
            '<p>A autorização pode não ter sido guardada. Avise a TI antes de tentar de novo.</p>',
            status=500, tom='erro')


def _retorno(request):
    codigo = (request.GET.get('code') or '').strip()
    shop = (request.GET.get('shop_id') or '').strip()
    conta = (request.GET.get('main_account_id') or '').strip()

    if not codigo:
        # Aberta direto: serve para conferir, antes de a loja autorizar, que o endereço responde
        # e que o servidor tem os dados do aplicativo (sim/não — nenhum valor aparece).
        pronto = cliente.configurada()
        if _pronto_para_autorizar():
            botao = (
                f'<p><a class="botao" href="{reverse("shopee_autorizar")}">Autorizar a loja na Shopee</a></p>'
                '<p class="fraco">Abre a página da Shopee: entre com a conta da loja, confirme a autorização e, '
                'na validade, escolha 365 dias. A Shopee devolve o navegador para esta página.</p>')
        elif pronto and not cliente.pode_autorizar():
            botao = ('<p><strong>Link de autorização: não disponível neste servidor</strong> — falta o endereço '
                     'de retorno no ambiente.</p>')
        else:
            botao = ''
        return _pagina(
            'Endereço de retorno da Shopee',
            '<p>Esta página é para onde a Shopee manda o navegador depois que a loja autoriza o Separa.</p>'
            '<p class="fraco">Aberta assim, direto, ela não guarda nada.</p>'
            + ('<p><strong>Servidor configurado para a Shopee: sim.</strong></p>' if pronto else
               '<p><strong>Servidor configurado para a Shopee: NÃO</strong> — faltam os dados do aplicativo '
               'no ambiente. Uma autorização feita agora seria perdida.</p>')
            + ('<p><strong>Renovação automática dos tokens: ligada.</strong></p>' if servicos.renovacao_ligada() else
               '<p><strong>Renovação automática dos tokens: DESLIGADA</strong> — a autorização deixaria de '
               'servir em 4 horas.</p>')
            + botao,
            tom='neutro' if (pronto and servicos.renovacao_ligada()) else 'erro')

    if not cliente.configurada():
        logger.warning('Shopee: retorno recebido sem a Shopee configurada no ambiente')
        return _pagina(
            'O Separa ainda não está configurado para a Shopee',
            '<p>A autorização chegou, mas faltam os dados do aplicativo no servidor. Avise a TI.</p>'
            '<p class="fraco">O código da autorização vale 10 minutos; depois disso a loja precisa autorizar de novo.</p>',
            status=503, tom='erro')

    if not _CODIGO.match(codigo) or (shop and not _NUMERO.match(shop)) or (conta and not _NUMERO.match(conta)) \
            or not (shop or conta):
        return _pagina(
            'Endereço incompleto',
            '<p>O endereço não trouxe o código e a loja como a Shopee manda. '
            'Faça a autorização de novo pelo link da Shopee.</p>',
            status=400, tom='erro')

    if _passou_do_limite():
        return _pagina(
            'Muitas tentativas',
            '<p>Espere um minuto e recarregue esta página.</p>', status=429, tom='erro')

    try:
        loja = servicos.registrar_autorizacao(
            codigo,
            shop_id=int(shop) if shop else None,
            main_account_id=int(conta) if (conta and not shop) else None)
    except servicos.OutraLoja:
        logger.warning('Shopee: retorno de uma loja que não é a configurada', extra={'shop_id': shop or None})
        return _pagina(
            'Esta não é a loja do Separa',
            '<p>A autorização foi feita com uma loja diferente da que está configurada no Separa. '
            'Nada foi guardado.</p><p class="fraco">Avise a TI.</p>',
            status=400, tom='erro')
    except cliente.ShopeeNaoConfigurada:
        return _pagina('O Separa ainda não está configurado para a Shopee', '<p>Avise a TI.</p>',
                       status=503, tom='erro')
    except cliente.ShopeeForaDoAr as e:
        logger.error('Shopee: falha ao trocar o código da autorização', extra={'motivo': str(e)})
        return _pagina(
            'Não consegui falar com a Shopee',
            '<p><strong>Recarregue esta página</strong> para tentar de novo — o código da autorização vale 10 minutos.</p>'
            '<p class="fraco">Se continuar, avise a TI.</p>',
            status=502, tom='erro')
    except cliente.ErroShopee as e:
        # Página recarregada depois de dar certo: o código já foi usado, mas a loja está autorizada.
        recente = servicos.autorizada_ha_pouco()
        if recente:
            return _pagina(
                'Loja já autorizada',
                f'<p>A loja <code>{recente.shop_id}</code> foi autorizada às {_quando(recente.autorizada_em)}. '
                'Pode fechar esta página.</p>', tom='ok')
        logger.warning('Shopee: a troca do código foi recusada',
                       extra={'erro_shopee': e.codigo, 'mensagem_shopee': e.mensagem[:300]})
        return _pagina(
            'A Shopee recusou a autorização',
            f'<p>Resposta da Shopee: <code>{escape(e.codigo)}</code> {escape(e.mensagem[:300])}</p>'
            '<p>O código vale uma vez e por 10 minutos. Faça a autorização de novo pelo link da Shopee.</p>'
            '<p class="fraco">Se repetir, avise a TI com a mensagem acima.</p>',
            status=400, tom='erro')

    return _pagina(
        'Loja autorizada',
        f'<p>A loja <code>{loja.shop_id}</code> autorizou o Separa em {_quando(loja.autorizada_em)}.</p>'
        '<p>Pode fechar esta página.</p>', tom='ok')
