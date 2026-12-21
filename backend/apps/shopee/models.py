"""Autorização da loja na Shopee (2026-12-21).

Guarda os tokens que nascem quando a loja autoriza o aplicativo (rota de retorno) e
que a tarefa `renovar_tokens_shopee` mantém vivos. Pedidos e etiqueta NÃO estão aqui.
"""
from datetime import timedelta

from django.db import models

# Validade do token de renovação, pelo guia oficial ("Authorization and
# Authentication"): 30 dias a partir de quando foi emitido.
REFRESH_VALIDADE_DIAS = 30


class LojaShopee(models.Model):
    """Os tokens de uma loja. Uma linha por loja (`shop_id`).

    Ficam no banco, e não no `.env`, porque mudam sozinhos: o token de acesso vale
    4 horas e cada renovação devolve um token de renovação NOVO (o anterior ainda
    serve por 4 horas, pela FAQ da Shopee; o guia diz "uso único"). Nunca mostrar
    nem logar os dois tokens.
    """
    shop_id = models.BigIntegerField('loja (shop_id)', unique=True)
    # TextField: a Shopee não promete o tamanho dos tokens, e um erro ao guardar aconteceria
    # depois de o código (uso único) já ter sido gasto.
    access_token = models.TextField('token de acesso')
    refresh_token = models.TextField('token de renovação')
    access_expira_em = models.DateTimeField('token de acesso vale até')
    autorizada_em = models.DateTimeField(
        'autorizada em', help_text='Última vez que a loja autorizou o aplicativo (rota de retorno).')
    renovada_em = models.DateTimeField(
        'tokens renovados em', null=True, blank=True,
        help_text='Última renovação pelo token de renovação. Vazio = ainda são os da autorização.')
    # Renovação automática (servicos.renovar): o que deu errado na última tentativa.
    # Renovação ou autorização que dá certo limpa os três.
    ultimo_erro = models.TextField('último erro da renovação', blank=True, default='')
    ultimo_erro_em = models.DateTimeField('erro em', null=True, blank=True)
    tentar_de_novo_em = models.DateTimeField(
        'próxima tentativa a partir de', null=True, blank=True,
        help_text='Depois de uma recusa da Shopee a renovação espera um pouco antes de insistir.')
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Loja da Shopee'
        verbose_name_plural = 'Lojas da Shopee'

    def __str__(self):
        return f'Loja {self.shop_id}'

    @property
    def refresh_expira_em(self):
        """Até quando o token de renovação guardado ainda serve."""
        return (self.renovada_em or self.autorizada_em) + timedelta(days=REFRESH_VALIDADE_DIAS)
