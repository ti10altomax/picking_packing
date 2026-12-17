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
    # Empresa das notas do embarque (2026-12-17). Vem de quem abre (quando tem uma empresa só)
    # ou da primeira nota; nota de outra empresa não entra. Vazio = ainda sem nota.
    empresa = models.ForeignKey('core.Empresa', null=True, blank=True, on_delete=models.PROTECT,
                                related_name='embarques_separa')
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


class DocaLeitura(models.Model):
    """Volume que chegou na doca (2026-12-02, pedido do usuário). Quem leva a mercadoria da
    separação para a frente bipa o QR da etiqueta; a tela da doca diz, por transportadora, o que
    já está na frente e o que ainda está lá atrás, e quanto ocupa do caminhão.

    A marca é do VOLUME (uma nota pode ter caixa na doca e caixa na separação), não uma situação
    da nota. "Na doca" = tem leitura E o documento continua Conferido — embarcado/devolvido sai
    da tela sem limpeza. CASCADE no volume: Mover itens / Devolver para Vendas apagam o volume e
    a marca vai junto. No embarque bipa-se de novo (decisão do usuário)."""

    class Origem(models.TextChoices):
        QR = 'qr', 'Etiqueta (QR do volume)'
        NOTA_INTEIRA = 'nota_inteira', 'Nota inteira (etiqueta sem QR do volume)'

    # documento na hora da leitura (histórico/admin). As consultas usam `volume__pedido`: a
    # transferência de cancelado (pedidos/cancelamento.py) muda o volume de documento.
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='doca_leituras')
    volume = models.OneToOneField(Volume, on_delete=models.CASCADE, related_name='doca')
    origem = models.CharField(max_length=20, choices=Origem.choices, default=Origem.QR)
    lido_em = models.DateTimeField(auto_now_add=True)
    lido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-lido_em']
        verbose_name = 'Volume na doca'
        verbose_name_plural = 'Volumes na doca'


class Veiculo(models.Model):
    """Medidas internas do baú, informadas na hora pela placa na tela da doca e lembradas para a
    próxima vez (o cadastro se forma sozinho — não existem em lugar nenhum, 2026-12-02). Peso
    máximo opcional: o peso dos volumes ainda não existe no Separa."""

    placa = models.CharField(max_length=20, unique=True)
    descricao = models.CharField(max_length=80, blank=True)
    comprimento_cm = models.PositiveIntegerField()
    largura_cm = models.PositiveIntegerField()
    altura_cm = models.PositiveIntegerField()
    peso_max_kg = models.PositiveIntegerField(null=True, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    atualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['placa']
        verbose_name = 'Veículo (baú)'
        verbose_name_plural = 'Veículos (baú)'

    def __str__(self):
        return f'{self.placa} · {self.comprimento_cm}×{self.largura_cm}×{self.altura_cm} cm'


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
