"""Embarque conferido por volume (2026-11-28, pedido do usuário).

Quem embarca (perfil `embarcador`) abre um embarque para uma transportadora e bipa a etiqueta de
cada volume que sobe no caminhão. O sistema diz, nota a nota, se faltou ou sobrou volume, e
aponta as notas conferidas daquela transportadora que ainda não foram bipadas. Fechado, sai o
romaneio do Separa.

Fase 1 (esta): o embarque continua sendo lançado no Senior como hoje — este é um registro
paralelo do Separa. A situação `Embarcado` do documento continua vindo do Senior
(`apps/pedidos/embarque.py`, beat `sincronizar_embarques`); `EmbarqueSepara.embarques_senior`
mostra em que embarque do Senior as notas apareceram, para comparar. Fase 2 (pendente do WS):
criar o embarque e imprimir o relatório oficial pelo Senior.

Não confundir com `apps/pedidos/embarque.py`, que é a LEITURA dos embarques do Senior.
"""
from django.conf import settings
from django.db import models

from apps.pedidos.models import Pedido, Volume


class EmbarqueSepara(models.Model):
    class Status(models.TextChoices):
        ABERTO = 'aberto', 'Aberto'
        FECHADO = 'fechado', 'Fechado'
        CANCELADO = 'cancelado', 'Cancelado'

    numero = models.PositiveIntegerField(unique=True)          # sequência do Separa (não é o do Senior)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ABERTO)
    codtra = models.CharField(max_length=20, blank=True)
    transportadora = models.CharField(max_length=255, blank=True)
    placa = models.CharField(max_length=20, blank=True)
    motorista = models.CharField(max_length=120, blank=True)
    observacao = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='embarques_separa_criados')
    fechado_em = models.DateTimeField(null=True, blank=True)
    fechado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='embarques_separa_fechados')
    # O que faltava/sobrava no fechamento, para o romaneio e o histórico (fechar com divergência
    # exige confirmação).
    divergencias_no_fechamento = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['-criado_em']
        verbose_name = 'Embarque (Separa)'
        verbose_name_plural = 'Embarques (Separa)'

    def __str__(self):
        return f'Embarque {self.numero} · {self.transportadora or "-"} · {self.get_status_display()}'


class EmbarqueNota(models.Model):
    """Documento (pedido faturado ou NF) que entrou no embarque. Entra na primeira leitura."""

    embarque = models.ForeignKey(EmbarqueSepara, on_delete=models.CASCADE, related_name='notas')
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='embarques_separa')
    incluida_em = models.DateTimeField(auto_now_add=True)
    incluida_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name='+')
    # Não passou pela conferência quando entrou (decisão do usuário: pode embarcar, com aviso)
    sem_conferencia = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['embarque', 'pedido'], name='embarque_nota_unica')]
        ordering = ['incluida_em']

    def __str__(self):
        return f'{self.embarque} · {self.pedido.numero_externo}'


class EmbarqueLeitura(models.Model):
    """Uma bipagem. Pelo QR da etiqueta (`volume` preenchido) identifica a caixa; pela barra da
    chave, pelo número da nota ou por "confirmar à mão" conta 1 volume sem dizer qual."""

    class Origem(models.TextChoices):
        QR = 'qr', 'Etiqueta (QR do volume)'
        CHAVE = 'chave', 'Chave da nota (barra)'
        NUMERO = 'numero', 'Número da nota'
        MANUAL = 'manual', 'Confirmado à mão'

    embarque = models.ForeignKey(EmbarqueSepara, on_delete=models.CASCADE, related_name='leituras')
    nota = models.ForeignKey(EmbarqueNota, on_delete=models.CASCADE, related_name='leituras')
    volume = models.ForeignKey(Volume, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    origem = models.CharField(max_length=10, choices=Origem.choices)
    codigo = models.CharField(max_length=80, blank=True)
    lido_em = models.DateTimeField(auto_now_add=True)
    lido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-lido_em']
        constraints = [
            # a mesma caixa não conta duas vezes no mesmo embarque
            models.UniqueConstraint(fields=['embarque', 'volume'], condition=models.Q(volume__isnull=False),
                                    name='embarque_volume_uma_vez'),
        ]
