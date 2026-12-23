"""Envio da nota do e-commerce pelo marketplace (2026-12-23).

A nota do e-commerce só pode ser conferida depois que a etiqueta do marketplace foi
baixada. Até lá ela fica na sequência com `Pedido.aguardando_etiqueta` marcado, e uma
linha daqui (`EnvioMarketplace`, 1:1 com o documento) guarda o andamento: de qual
marketplace é, o número do pedido lá, a etapa, a etiqueta guardada e o último erro.

O modelo é neutro (serve a Shopee, Mercado Livre, TikTok…); as chamadas de cada
plataforma ficam no app dela (`apps/shopee`).
"""
from django.db import models


class EnvioMarketplace(models.Model):
    class Canal(models.TextChoices):
        NAO_IDENTIFICADO = '', 'Não identificado'
        SHOPEE = 'shopee', 'Shopee'
        MERCADO_LIVRE = 'mercado_livre', 'Mercado Livre'
        TIKTOK = 'tiktok', 'TikTok Shop'
        SITE = 'site', 'Site'

    class Etapa(models.TextChoices):
        # a ordem é a do caminho; cada passada da tarefa olha o marketplace e anda o que der
        IDENTIFICAR = 'identificar', 'Achar o pedido no marketplace'
        NOTA = 'nota', 'Informar a nota'
        ENVIO = 'envio', 'Organizar o envio'
        RASTREIO = 'rastreio', 'Esperar o código de rastreio'
        ETIQUETA = 'etiqueta', 'Baixar a etiqueta'
        PRONTA = 'pronta', 'Etiqueta baixada'

    class Parada(models.TextChoices):
        """Motivo que impede a nota de seguir sozinha — alguém precisa ver."""
        NENHUMA = '', '—'
        NAO_E_VENDA = 'nao_e_venda', 'Não é nota de venda (devolução ou outra): não espera etiqueta'
        SEM_NUMERO = 'sem_numero', 'A nota não traz o número do pedido do marketplace'
        CANAL_DESCONHECIDO = 'canal_desconhecido', 'Não reconheci de qual marketplace é o pedido'
        SEM_INTEGRACAO = 'sem_integracao', 'O Separa ainda não fala com este marketplace'
        NAO_ENCONTRADO = 'nao_encontrado', 'Pedido não encontrado no marketplace'
        CANCELADO = 'cancelado', 'Pedido cancelado no marketplace'
        ENVIADO_FORA = 'enviado_fora', 'O pedido já foi enviado sem passar pelo Separa'
        OUTRA_NOTA = 'outra_nota', 'O pedido no marketplace está com outra nota fiscal'
        SEM_XML = 'sem_xml', 'Não consegui o XML desta nota'
        RECUSADO = 'recusado', 'Um passo não pôde ser feito — alguém precisa olhar'

    pedido = models.OneToOneField('pedidos.Pedido', on_delete=models.CASCADE, related_name='envio_marketplace')
    canal = models.CharField(max_length=20, choices=Canal.choices, blank=True, default='')
    # o canal vem primeiro do FORMATO do número (palpite); só vira certeza quando o pedido é
    # achado no marketplace
    canal_confirmado = models.BooleanField(default=False)
    numero_pedido = models.CharField('pedido no marketplace', max_length=60, blank=True, db_index=True)

    etapa = models.CharField(max_length=20, choices=Etapa.choices, default=Etapa.IDENTIFICAR)
    parada = models.CharField(max_length=30, choices=Parada.choices, blank=True, default='')
    detalhe = models.CharField(
        max_length=255, blank=True,
        help_text='O que está acontecendo agora, em uma frase (para a tela).')

    # o que o marketplace disse na última consulta
    situacao_la = models.CharField('situação no marketplace', max_length=40, blank=True)
    consultado_em = models.DateTimeField(null=True, blank=True)
    pago_em = models.DateTimeField(null=True, blank=True)

    # cada passo: quando ficou pronto e quem fez — 'separa' ou 'fora' (alguém no painel)
    nota_informada_em = models.DateTimeField(null=True, blank=True)
    nota_por = models.CharField(max_length=10, blank=True)
    envio_organizado_em = models.DateTimeField(null=True, blank=True)
    envio_por = models.CharField(max_length=10, blank=True)
    rastreio = models.CharField('código de rastreio', max_length=60, blank=True)

    # o marketplace gera a etiqueta aos poucos: este é o número do pedido de geração lá
    etiqueta_tarefa = models.CharField(max_length=80, blank=True, default='')
    etiqueta = models.BinaryField(null=True, blank=True, editable=False)
    etiqueta_formato = models.CharField(max_length=10, blank=True)   # zip | pdf | zpl | html | outro (o arquivo como veio)
    etiqueta_baixada_em = models.DateTimeField(null=True, blank=True)
    liberada_em = models.DateTimeField('liberada para conferência em', null=True, blank=True)

    tentativas = models.PositiveIntegerField(default=0)
    ultimo_erro = models.TextField(blank=True, default='')
    ultimo_erro_em = models.DateTimeField(null=True, blank=True)
    proxima_tentativa_em = models.DateTimeField(null=True, blank=True, db_index=True)

    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Envio pelo marketplace'
        verbose_name_plural = 'Envios pelo marketplace'

    def __str__(self):
        return f'{self.get_canal_display()} {self.numero_pedido or "s/ número"} · {self.get_etapa_display()}'
