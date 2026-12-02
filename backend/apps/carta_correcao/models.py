from django.conf import settings
from django.db import models

from apps.pedidos.models import Pedido


class CartaCorrecao(models.Model):
    """Carta de correção eletrônica (CC-e) feita pelo Separa — ponto 6 da diretoria (2026-10-22).

    Uma linha por tentativa de corrigir a transportadora, o frete e/ou a quantidade de
    volumes de uma NF autorizada (a própria, ou a NF emitida a partir do pedido — ver
    `Pedido.nf_*`). Guarda o payload enviado e a resposta de cada WS do Senior, para
    auditoria e para explicar ao fiscal o que foi gravado. O ciclo é:

      simulada          dry-run (SENIOR_WS_DRY_RUN): montou tudo, não chamou o Senior
      gravada           modo `gravar`: cartadecorrecao.Gravar ok (carta "Não enviada" + NF atualizada)
      transmitida       documentofiscal.EmitirCartaCorrecao autorizado, com protocolo
      erro_gravar       modo `gravar`: o Gravar recusou (tipoRetorno -1) ou falhou (rede/SOAP)
      erro_transmitir   a transmissão falhou
      aguardando_sde    transmissão pedida, sem autorização ainda (10011 do SDE, resposta sem
                        protocolo ou sem resposta). O beat `verificar_cartas_pendentes` confere
                        no eDocs/E140CCE e fecha o status (2026-11-19, caso da NF 152139).

    Desde 2026-11-24 o modo `gravar_e_transmitir` TRANSMITE PRIMEIRO e só com a autorização faz o
    Gravar, já como Autorizada (sitCce 3 + protocolo), que é o que atualiza a nota. Nesse fluxo
    `payload_gravar['sitCce']` = '3' e `retorno_gravar` só fica com `tipoRetorno` 0 quando a nota
    foi atualizada; `transmitida` com o Gravar pendente = `services.gravacao_pendente` (o beat
    repete). Erro na transmissão não altera a nota. Cartas antigas (sitCce '1') gravaram antes.
    """

    class Modo(models.TextChoices):
        DRY_RUN = 'dry_run', 'Simulação (dry-run)'
        GRAVAR = 'gravar', 'Só gravar'
        GRAVAR_E_TRANSMITIR = 'gravar_e_transmitir', 'Gravar e transmitir'

    class Status(models.TextChoices):
        SIMULADA = 'simulada', 'Simulada'
        GRAVADA = 'gravada', 'Gravada (não enviada)'
        AGUARDANDO_SDE = 'aguardando_sde', 'Aguardando transmissão (SDE)'
        TRANSMITIDA = 'transmitida', 'Transmitida'
        ERRO_GRAVAR = 'erro_gravar', 'Erro ao gravar'
        ERRO_TRANSMITIR = 'erro_transmitir', 'Erro ao transmitir'

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='cartas_correcao')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='cartas_correcao',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    modo = models.CharField(max_length=30, choices=Modo.choices)
    status = models.CharField(max_length=20, choices=Status.choices)
    # Carta gerada sozinha pelo sistema (volumes, 2026-11-26 — automatica.py); `usuario` fica vazio.
    automatica = models.BooleanField(default=False)
    # Etiqueta de volume que a carta libera (2026-12-02): na carta feita à mão o supervisor escolhe
    # a impressora (ou "não imprimir") no Corrigir NF — antes saía na do conferente, longe de quem
    # fez a carta. Vale também quando a autorização chega depois pelo beat. Os dois vazios = regra
    # de sempre (impressora do conferente; carta automática e chamada sem a escolha).
    etiqueta_impressora = models.ForeignKey(
        'pedidos.Impressora', null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
    )
    etiqueta_nao_imprimir = models.BooleanField(default=False)

    # NF alvo: a própria, se o documento é NF; a vinculada (Pedido.nf_*), se é pedido faturado.
    # Fica na carta porque é o que foi mandado ao Senior (2026-10-22).
    nf_codfil = models.CharField(max_length=10, blank=True)
    nf_codsnf = models.CharField(max_length=10, blank=True)
    nf_numero = models.CharField(max_length=20, blank=True)

    # o que mudou
    codtra_anterior = models.CharField(max_length=20, blank=True)
    transportadora_anterior = models.CharField(max_length=255, blank=True)
    codtra_novo = models.CharField(max_length=20, blank=True)
    transportadora_nova = models.CharField(max_length=255, blank=True)
    frete_anterior = models.CharField(max_length=1, blank=True)
    frete_novo = models.CharField(max_length=1, blank=True)
    # quantidade de volumes da NF (`qtdEmb` do Gravar → E140NFV.qtdemb): antes, lido do Senior;
    # depois, informado na tela (padrão = volumes montados no Separa). None = não corrigiu.
    volumes_anterior = models.IntegerField(null=True, blank=True)
    volumes_novo = models.IntegerField(null=True, blank=True)

    # texto da carta: o que foi enviado em desCor (com as cartas anteriores) e o complemento livre
    texto = models.TextField()
    complemento = models.TextField(blank=True)
    cartas_anteriores = models.JSONField(default=list, blank=True)   # lidas do Oracle antes de gravar

    # rastro dos dois WS
    payload_gravar = models.JSONField(default=dict, blank=True)
    retorno_gravar = models.JSONField(default=dict, blank=True)
    payload_transmitir = models.JSONField(default=dict, blank=True)
    retorno_transmitir = models.JSONField(default=dict, blank=True)
    erro = models.TextField(blank=True)

    # retorno da SEFAZ via EmitirCartaCorrecao (quando transmitida)
    sitdoe = models.IntegerField(null=True, blank=True)
    protocolo = models.CharField(max_length=30, blank=True)
    autorizada_em = models.CharField(max_length=20, blank=True)   # "DD/MM/AAAA hh:mm" como o Senior devolve

    # O que a E140CCE diz desta carta na última verificação (2026-11-19): sequência do evento
    # no Senior, situação (1 não enviada · 2 enviada · 3 autorizada · 4 rejeitada · 5 denegada)
    # e quando o Separa olhou. None = nunca achada lá.
    seqeve = models.IntegerField(null=True, blank=True)
    sitcce_senior = models.IntegerField(null=True, blank=True)
    verificada_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Carta de correção'
        verbose_name_plural = 'Cartas de correção'
        ordering = ['-criado_em']

    def __str__(self):
        return f'CC-e {self.pedido.numero_externo} · {self.get_status_display()} · {self.criado_em:%d/%m %H:%M}'

    @property
    def efetiva(self) -> bool:
        """Chegou a gravar no Senior (com ou sem transmissão)."""
        return self.status in (self.Status.GRAVADA, self.Status.AGUARDANDO_SDE,
                               self.Status.TRANSMITIDA, self.Status.ERRO_TRANSMITIR)

    @property
    def transmissao_tentada(self) -> bool:
        """O Separa chamou o EmitirCartaCorrecao para esta carta — a SEFAZ pode tê-la recebido
        mesmo com retorno de erro (10011). Apagá-la no Senior não desfaz nada lá."""
        return bool(self.payload_transmitir) or self.status in (self.Status.TRANSMITIDA, self.Status.AGUARDANDO_SDE)
