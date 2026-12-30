import secrets

from django.db import models
from django.conf import settings
from django.utils import timezone


class Marketplace(models.Model):
    slug = models.SlugField(unique=True)
    nome = models.CharField(max_length=100)
    ativo = models.BooleanField(default=True)

    def __str__(self):
        return self.nome


class Pedido(models.Model):
    class Status(models.TextChoices):
        # Escopo atual (conferência interna)
        PENDENTE = 'pendente', 'Pendente'
        SELECIONADO = 'selecionado', 'Selecionado'
        ATRIBUIDO = 'atribuido', 'Atribuído'
        CONFERINDO = 'conferindo', 'Em conferência'
        # Sobra registrada na conclusão e config fechamento_sobra = supervisor_patio:
        # o pedido espera o Sup. Pátio fechar (só então chama o WS Senior). DESIGN.md §4.2
        AGUARDANDO_FECHAMENTO = 'aguardando_fechamento', 'Aguardando fechamento'
        CONFERIDO = 'conferido', 'Conferido'
        NAO_CONFORME = 'nao_conforme', 'Não conforme'
        CANCELADO = 'cancelado', 'Cancelado'
        # A nota entrou num embarque no Senior (E145EBQ/E145NFV) — saiu do galpão (2026-11-24).
        # Vem de Conferido e também de Pendente/Selecionado (embarcou sem conferência);
        # `status_anterior` guarda de onde veio. Ver apps/pedidos/embarque.py.
        EMBARCADO = 'embarcado', 'Embarcado'
        # Nota que vai ser devolvida (2026-12-01) — só no Separa; a conferência para.
        DEVOLUCAO = 'devolucao', 'Devolução'
        # Conferido fora do Separa (2026-12-03) — só no Separa; sai de Vendas/Pátio e conta como
        # final na sequência. Ver apps/pedidos/conferido_fora.py.
        CONFERIDO_FORA = 'conferido_fora', 'Conferido fora do Separa'
        # Escopo antigo (CONGELADO — fluxo de etiquetagem marketplace/VTEX)
        FATURADO = 'faturado', 'Faturado'
        AGUARDANDO_ETIQUETAR = 'aguardando_etiquetar', 'Aguardando etiquetar'
        CONCLUIDO = 'concluido', 'Concluído'

    class MotivoNaoConforme(models.TextChoices):
        DIVERGENCIA_QTD = 'divergencia_qtd', 'Divergência de quantidade'
        PRODUTO_ERRADO = 'produto_errado', 'Produto errado'
        ITEM_AUSENTE = 'item_ausente', 'Item ausente'

    class Tipo(models.TextChoices):
        PEDIDO = 'pedido', 'Pedido'
        NOTA_FISCAL = 'nota_fiscal', 'Nota fiscal'

    class OrigemCancelamento(models.TextChoices):
        SENIOR = 'senior', 'Cancelado no Senior'       # detectado pelo monitorar_cancelamentos
        SUPERVISOR = 'supervisor', 'Cancelado pelo supervisor'  # ação na lista de Não Conformes

    class Frete(models.TextChoices):
        # CIFFOB do Senior (E120PED / E140NFV)
        CIF = 'C', 'Entrega'      # frete por conta do emitente — sai com transportadora
        FOB = 'F', 'Retira'       # por conta do cliente — ele vem buscar
        SEM = 'X', 'Sem frete'    # sem frete (confirmado pelo usuário em 2026-09-09)

    # Documento de origem no Senior. Pedido (E120PED) e nota fiscal de venda sem
    # pedido de origem (E140NFV) passam pelo mesmo fluxo de conferência. A identidade
    # do documento é (empresa, tipo, codfil, codsnf, numero_externo) — a numeração do Senior
    # é por filial e, no caso da NF, por série; ver constraint em Meta.
    # Empresa do Senior a que o documento pertence (2026-12-17). Entra na identidade e é por
    # ela que o usuário enxerga ou não o documento (apps/core/empresas.py). Sem padrão de
    # propósito: quem cria documento tem que dizer de qual empresa ele é.
    empresa = models.ForeignKey('core.Empresa', on_delete=models.PROTECT, related_name='pedidos')
    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.PEDIDO)
    numero_externo = models.CharField(max_length=100)
    codfil = models.CharField(max_length=10, blank=True)   # filial no Senior
    codsnf = models.CharField(max_length=10, blank=True)   # série da NF ('' para pedido)
    frete = models.CharField(max_length=1, choices=Frete.choices, blank=True)  # CIFFOB do Senior
    # Transportadora do documento no Senior (E120PED.codtra / E140NFV.codtra → E073TRA.nomtra).
    # Vazia em retira/sem frete. Pré-requisito dos pontos 3, 6 e 7 da diretoria (2026-10-05).
    codtra = models.CharField(max_length=20, blank=True)
    transportadora = models.CharField(max_length=255, blank=True)
    # NF emitida a partir do pedido (E140IPV.filped/numped → E140NFV), descoberta pelo beat
    # `vincular_nfs_pedidos` ou na hora de abrir a carta de correção (2026-10-22). Vazios
    # enquanto o pedido não foi faturado. É o que permite CC-e em nota que nasceu de pedido —
    # a maioria das notas da Altomax. Ver apps/pedidos/nf_vinculo.py.
    nf_codfil = models.CharField(max_length=10, blank=True)
    nf_codsnf = models.CharField(max_length=10, blank=True)
    nf_numero = models.CharField(max_length=20, blank=True)
    nf_vinculada_em = models.DateTimeField(null=True, blank=True)
    # Dados da nota que a etiqueta de volume precisa (2026-11-09). Valem para o documento
    # NF (a própria) e para o pedido faturado (a NF vinculada). `nf_chave` = chave de acesso
    # do DANFE (E140IDE.chvdoe, 44 dígitos) — vai no código de barras da etiqueta no lugar do
    # número; `nf_volumes` = quantidade de volumes da NF (E140NFV.qtdemb) — a etiqueta só sai
    # quando bate com os volumes do Separa (senão, carta de correção antes). Atualizados pelo
    # sync (NF), pelo vínculo (pedido), pelo `monitorar_cancelamentos` e pela própria CC-e.
    nf_chave = models.CharField(max_length=44, blank=True)
    nf_volumes = models.IntegerField(null=True, blank=True)
    # Só tipo=nota_fiscal: números dos pedidos de origem (E140IPV.numped), ex. ['169011'].
    # Vazio = NF sem pedido. Desde 2026-11-05 a NF que sai de pedido também vira documento
    # (faturamento parcial: um pedido em várias notas, o galpão confere pela nota) — é o que
    # deixa achar a nota pelo número do pedido e barrar conferência dupla.
    pedidos_origem = models.JSONField(default=list, blank=True)
    marketplace = models.ForeignKey(Marketplace, on_delete=models.PROTECT, null=True, blank=True)
    cliente = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.PENDENTE)

    criado_em = models.DateTimeField()
    conferido_em = models.DateTimeField(null=True, blank=True)
    faturado_em = models.DateTimeField(null=True, blank=True)

    endereco_fisico = models.CharField(max_length=20, blank=True)
    ordem_pilha = models.IntegerField(null=True, blank=True)

    conferente = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='pedidos_conferidos'
    )
    etiquetador = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='pedidos_etiquetados'
    )

    # Fluxo de seleção / atribuição (escopo atual)
    selecionado_em = models.DateTimeField(null=True, blank=True)
    selecionado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='pedidos_selecionados',
    )
    atribuido_em = models.DateTimeField(null=True, blank=True)
    atribuido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='pedidos_atribuidos',
    )

    # Sequência de separação (Fase 3 — DESIGN.md §3). Nula até o Sup. Pátio montar.
    sequencia = models.ForeignKey(
        'Sequencia', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='pedidos',
    )
    conferencia_iniciada_em = models.DateTimeField(null=True, blank=True)

    # Apontamento de quem separou fisicamente (registrado pelo conferente ao iniciar)
    separado_por = models.ForeignKey(
        'Separador', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='pedidos_separados',
    )
    separador_nao_identificado = models.BooleanField(default=False)

    # Não conforme
    nao_conforme_em = models.DateTimeField(null=True, blank=True)
    nao_conforme_motivo = models.CharField(
        max_length=30, choices=MotivoNaoConforme.choices, blank=True
    )
    nao_conforme_detalhe = models.TextField(blank=True)

    # Cancelamento (2026-09-30). O Senior cancela o documento (sitPed=5 / nota com sitNfv=3 e sitDoe=9) e o
    # beat detecta; ou o supervisor cancela na lista de Não Conformes. Os volumes e o
    # progresso ficam preservados para transferência ao documento reemitido.
    cancelado_em = models.DateTimeField(null=True, blank=True)
    cancelado_origem = models.CharField(
        max_length=20, choices=OrigemCancelamento.choices, blank=True
    )
    # status na hora do cancelamento — ou, no Embarcado, de onde o documento veio
    # ('conferido' = passou pela conferência; 'pendente'/'selecionado' = embarcou sem conferir)
    status_anterior = models.CharField(max_length=30, blank=True)
    transferido_para = models.ForeignKey(
        'self', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='transferido_de_set',
    )

    # Embarque (2026-11-24): a nota do documento entrou num embarque do Senior (E145EBQ +
    # E145NFV). Preenchidos pelo beat `sincronizar_embarques`. Com o documento na mão de um
    # conferente ou Não conforme, ficam só como aviso ("nota já embarcada") e a situação não
    # muda; Pendente, Selecionado e Conferido viram Embarcado.
    embarque_numero = models.CharField(max_length=20, blank=True, db_index=True)
    embarque_placa = models.CharField(max_length=20, blank=True)
    embarque_motorista = models.CharField(max_length=120, blank=True)
    embarcado_em = models.DateTimeField(null=True, blank=True)   # saída do embarque (ou fechamento/geração)

    # Devolução (2026-12-01): nota que vai ser devolvida — a conferência não continua. Só
    # existe no Separa (o Senior não tem essa situação). `status_anterior` guarda de onde veio
    # para o "Desfazer". Regra em apps/pedidos/devolucao.py.
    devolucao_em = models.DateTimeField(null=True, blank=True)
    devolucao_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='devolucoes_marcadas',
    )
    devolucao_motivo = models.CharField(max_length=255, blank=True)

    # Conferido fora do Separa (2026-12-03): o galpão conferiu sem o Separa. `status_anterior`
    # guarda de onde veio para o "Desfazer". Regra em apps/pedidos/conferido_fora.py.
    conferido_fora_em = models.DateTimeField(null=True, blank=True)
    conferido_fora_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='conferidos_fora_marcados',
    )
    conferido_fora_motivo = models.CharField(max_length=255, blank=True)

    # Em cotação de frete (2026-11-26): a nota já tem transportadora, mas ela vai mudar.
    # Enquanto marcado, a etiqueta de volume não sai (bloqueio `em_cotacao`). Termina sozinho
    # quando a transportadora fica diferente de `cotacao_codtra` (a que tinha na marcação) ou
    # pelo botão. Regra em apps/pedidos/cotacao.py.
    em_cotacao = models.BooleanField(default=False, db_index=True)
    cotacao_em = models.DateTimeField(null=True, blank=True)
    cotacao_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='cotacoes_marcadas',
    )
    cotacao_codtra = models.CharField(max_length=20, blank=True)

    # Marketplace (2026-12-23): nota do e-commerce que ainda não tem a etiqueta do marketplace
    # baixada. Enquanto marcado, o conferente NÃO consegue pegar nem iniciar (a situação continua
    # Selecionado, dentro da sequência). Nasce marcado na importação (empresa com
    # `entrada_marketplace`) e só `apps.marketplace.servicos.liberar` desmarca. O andamento
    # (canal, pedido lá, etapa, erro) fica em `marketplace.EnvioMarketplace`.
    aguardando_etiqueta = models.BooleanField(default=False, db_default=False, db_index=True)

    # Senior — atualização pós-conferência (WS a definir)
    senior_atualizado_em = models.DateTimeField(null=True, blank=True)
    senior_tentativas = models.IntegerField(default=0)
    senior_ultimo_erro = models.TextField(blank=True)

    # ----- Campos do escopo antigo (CONGELADO — não usar no fluxo atual) -----
    # Senior SOAP (embalagempfa)
    embalagem_enviada_em = models.DateTimeField(null=True, blank=True)
    embalagem_tentativas = models.IntegerField(default=0)
    embalagem_ultimo_erro = models.TextField(blank=True)

    # VTEX API (etiqueta de envio)
    etiqueta_vtex_recebida_em = models.DateTimeField(null=True, blank=True)
    etiqueta_vtex_tentativas = models.IntegerField(default=0)
    etiqueta_vtex_ultimo_erro = models.TextField(blank=True)

    # Etiquetagem física
    etiqueta_impressa_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['criado_em']
        constraints = [
            models.UniqueConstraint(
                # empresa no FIM de propósito: a unicidade é a mesma e o índice continua servindo
                # às buscas por tipo + filial + série + número que não dizem a empresa (beats)
                fields=['tipo', 'codfil', 'codsnf', 'numero_externo', 'empresa'],
                name='pedido_identidade_senior',
            ),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} {self.numero_externo} [{self.status}]'

    @property
    def frete_label(self) -> str:
        if not self.frete:
            return ''
        return dict(self.Frete.choices).get(self.frete, f'Frete {self.frete}')

    @classmethod
    def from_db(cls, db, field_names, values):
        # Transportadora como veio do banco: o post_save compara para registrar a troca
        # (signals.registrar_troca_transportadora, 2026-12-01) sem consulta a mais.
        inst = super().from_db(db, field_names, values)
        inst._codtra_carregado = inst.__dict__.get('codtra')
        inst._transportadora_carregada = inst.__dict__.get('transportadora')
        return inst

    @property
    def identificacao_nf(self) -> tuple[str, str, str] | None:
        """(codfil, codsnf, numnfv) da nota no Senior: a própria, se o documento é NF; a NF
        vinculada, se é pedido já faturado. None enquanto não há nota (carta de correção)."""
        if self.tipo == self.Tipo.NOTA_FISCAL:
            if self.codfil and self.codsnf and self.numero_externo:
                return (self.codfil, self.codsnf, self.numero_externo)
            return None
        if self.nf_codfil and self.nf_codsnf and self.nf_numero:
            return (self.nf_codfil, self.nf_codsnf, self.nf_numero)
        return None


class PedidoItem(models.Model):
    class Status(models.TextChoices):
        OK = 'ok', 'OK'
        CANCELADO = 'cancelado', 'Cancelado'
        FALTA = 'falta', 'Em falta'

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='itens')
    sku = models.CharField(max_length=100)
    descricao = models.CharField(max_length=255)
    ean = models.CharField(max_length=20, blank=True)
    qtd_pedida = models.IntegerField()
    qtd_separada = models.IntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OK)

    # Chave composta do produto no Senior (codpro/codder/codemp)
    codpro = models.CharField(max_length=20, blank=True)
    codder = models.CharField(max_length=20, blank=True)
    codemp = models.IntegerField(null=True, blank=True)

    # Medidas da derivação no Senior (E075DER.COMDER/LARDER/ALTDER, 2026-11-23) — estimativa
    # de caixas na conferência (`apps.conferencia.caixas`). Vazio = sem medida no cadastro.
    comprimento = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    largura = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    altura = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)

    def __str__(self):
        return f'{self.sku} x{self.qtd_pedida}'


class Embalagem(models.Model):
    """Embalagem do Senior (E059EMB, `codemb` < 99; 2026-12-01). Copiada pelo beat
    `sincronizar_embalagens` (apps/pedidos/embalagens.py). O conferente escolhe uma ao abrir
    o volume e o setor de cotação vê tipo e medidas em Conferidos sem ir ao pátio. Nunca
    apagada: some do Senior → `ativa=False` (volumes antigos continuam apontando para ela)."""
    codigo = models.PositiveSmallIntegerField(unique=True)  # E059EMB.CODEMB
    descricao = models.CharField(max_length=60)              # DESEMB
    abreviacao = models.CharField(max_length=20, blank=True)  # ABREMB
    # Medidas em cm (no Senior estão em metros — LAREMB/COMEMB/ALTEMB × 100)
    comprimento = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    largura = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    altura = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    ativa = models.BooleanField(default=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['codigo']
        verbose_name = 'embalagem'
        verbose_name_plural = 'embalagens'

    def __str__(self):
        return f'{self.codigo} — {self.descricao}'

    @property
    def tipo(self) -> str:
        """A E059EMB não tem categoria: descrição começando por FARDO = fardo, o resto = caixa."""
        return Volume.Tipo.FARDO if self.descricao.strip().upper().startswith('FARDO') else Volume.Tipo.CAIXA


class EmbalagemDerivacao(models.Model):
    """Espelho de E075DER.CODEMB (só as derivações com embalagem). O cadastro ainda está
    sendo preenchido no Senior, então a sugestão é resolvida na hora pela tabela inteira,
    refeita a cada passada do beat — não fica copiada no PedidoItem."""
    codpro = models.CharField(max_length=20)
    codder = models.CharField(max_length=20)
    codemb = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['codpro', 'codder'], name='uniq_embalagem_derivacao')]

    def __str__(self):
        return f'{self.codpro}-{self.codder} → {self.codemb}'


class DerivacaoQuantidade(models.Model):
    """Quantidades da derivação no Senior para a previsão de conferência (2026-12-04).
    `qtdemb` = E075DER.QTDEMB (o multiplicador do botão Qtd; em alguns produtos é o tamanho da
    caixa) e `quant_py` = USU_VAZURE_CADPRO.QUANT_PY (peças na caixa/fardo fechado da fábrica,
    lida como OP = 1 leitura). Espelho refeito pelo beat `sincronizar_quantidades_derivacao`
    (apps/pedidos/previsao.py); só derivações com um dos dois > 0."""
    codpro = models.CharField(max_length=20)
    codder = models.CharField(max_length=20, blank=True)
    qtdemb = models.PositiveIntegerField(default=0)
    quant_py = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['codpro', 'codder'], name='uniq_derivacao_quantidade')]

    def __str__(self):
        return f'{self.codpro}-{self.codder}: qtdemb {self.qtdemb}, caixa {self.quant_py}'


class ProdutoClasse(models.Model):
    """Família e marca de cada produto no Senior (2026-12-30) — o filtro das notas do e-commerce
    na tela do conferente (marketplace → família → marca). Cópia de `E075PRO.CODFAM` / `CODMAR`
    com os nomes da `E012FAM` e da `E076MAR`, lida do cadastro de referência e refeita pelo beat
    `sincronizar_classes_produto` (apps/pedidos/classes_produto.py). A chave é só o produto: a
    derivação (tamanho, cor) não muda a família nem a marca."""
    codpro = models.CharField(max_length=20, unique=True)
    codfam = models.CharField(max_length=10, blank=True)
    familia = models.CharField(max_length=60, blank=True)
    codmar = models.CharField(max_length=10, blank=True)
    marca = models.CharField(max_length=60, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Família e marca do produto'
        verbose_name_plural = 'Famílias e marcas dos produtos'

    def __str__(self):
        return f'{self.codpro}: {self.familia or "—"} · {self.marca or "—"}'


class CalibracaoPrevisao(models.Model):
    """Calibração da previsão de conferência pelo histórico de 30 dias (2026-12-04): leva ~10 s
    em produção, então é calculada pelo beat `calibrar_previsao_conferencia` (1 h) e guardada
    aqui — a tela só lê a mais recente. Ver apps/pedidos/previsao.py."""
    calculado_em = models.DateTimeField(auto_now_add=True)
    dados = models.JSONField()

    class Meta:
        ordering = ['-calculado_em']

    def __str__(self):
        return f'calibração de {self.calculado_em:%d/%m %H:%M}'


class FardoComposicao(models.Model):
    """Fardo fechado com tamanhos misturados (2026-12-04, previsão de conferência). Ex.: o fardo 1
    do 016ALB19001SO leva G1 240 + GG1 240 + M1 180 + P1 60 = 720 peças e é 1 leitura (a OP).
    Cadastro no Django Admin; antes ficava fixo numa consulta SQL. O expositor (000624) entra
    como fardo de 1 peça (cada expositor é uma leitura)."""
    codpro = models.CharField('produto', max_length=20)
    grupo = models.CharField(max_length=20, default='1',
                             help_text='Identifica o fardo quando o produto tem mais de um (ex.: 1 = tamanhos …1, 2 = tamanhos …2).')
    descricao = models.CharField('descrição', max_length=120, blank=True)
    ativo = models.BooleanField(default=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['codpro', 'grupo']
        verbose_name = 'fardo com tamanhos misturados'
        verbose_name_plural = 'fardos com tamanhos misturados'
        constraints = [models.UniqueConstraint(fields=['codpro', 'grupo'], name='uniq_fardo_composicao')]

    def __str__(self):
        return f'{self.codpro} · fardo {self.grupo}'

    @property
    def total(self) -> int:
        return sum(i.quantidade for i in self.itens.all())


class FardoComposicaoItem(models.Model):
    composicao = models.ForeignKey(FardoComposicao, on_delete=models.CASCADE, related_name='itens')
    codder = models.CharField('derivação', max_length=20, blank=True)
    quantidade = models.PositiveIntegerField(help_text='Peças desta derivação dentro de um fardo.')

    class Meta:
        ordering = ['id']
        verbose_name = 'derivação do fardo'
        verbose_name_plural = 'derivações do fardo'
        constraints = [models.UniqueConstraint(fields=['composicao', 'codder'], name='uniq_fardo_composicao_item')]

    def __str__(self):
        return f'{self.codder or "(sem)"} × {self.quantidade}'

    def clean(self):
        from django.core.exceptions import ValidationError
        self.codder = (self.codder or '').strip()
        if self.quantidade is not None and self.quantidade < 1:
            raise ValidationError({'quantidade': 'quantidade tem que ser maior que zero'})
        if self.composicao_id:
            outro = (FardoComposicaoItem.objects
                     .filter(composicao__codpro=self.composicao.codpro, codder=self.codder)
                     .exclude(composicao_id=self.composicao_id).select_related('composicao').first())
            if outro:
                raise ValidationError({'codder': f'esta derivação já está no fardo {outro.composicao.grupo} do mesmo produto'})


class Volume(models.Model):
    class Tipo(models.TextChoices):
        CAIXA = 'caixa', 'Caixa'
        FARDO = 'fardo', 'Fardo'
        OUTRO = 'outro', 'Outro'

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='volumes')
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    identificador = models.CharField(max_length=100, blank=True)
    # Embalagem escolhida pelo conferente ao abrir o volume (2026-12-01). Vazio = volume
    # antigo, de OP ou de APK antigo. `tipo` segue a embalagem; `identificador` fica vazio.
    embalagem = models.ForeignKey(
        Embalagem, null=True, blank=True, on_delete=models.PROTECT, related_name='volumes',
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='volumes_criados',
    )
    fechado_em = models.DateTimeField(null=True, blank=True)
    # Fardo fechado da fábrica lido pela OP do Sisplan (2026-11-05): o volume nasce
    # fechado com os itens da OP. Uma OP só entra uma vez (fora de documento cancelado).
    op = models.CharField(max_length=20, blank=True, db_index=True)

    class Meta:
        ordering = ['criado_em']

    def __str__(self):
        return f'Volume {self.pk} ({self.tipo}) — pedido {self.pedido_id}'


class VolumeItem(models.Model):
    volume = models.ForeignKey(Volume, on_delete=models.CASCADE, related_name='itens')
    pedido_item = models.ForeignKey(PedidoItem, on_delete=models.CASCADE, related_name='alocacoes')
    qtd = models.IntegerField()
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['criado_em']


class Sequencia(models.Model):
    """Onda de separação montada pelo Sup. Pátio (DESIGN.md §3).

    O pátio agrupa pedidos selecionados em sequências e atribui pedido a
    pedido a conferentes dentro delas. Vários conferentes podem participar da
    mesma sequência — a participação é derivada dos pedidos, sem tabela M:N.
    """

    class Status(models.TextChoices):
        ABERTA = 'aberta', 'Aberta'
        EM_ANDAMENTO = 'em_andamento', 'Em andamento'
        CONCLUIDA = 'concluida', 'Concluída'

    numero = models.IntegerField(unique=True)
    # Empresa dos documentos da sequência (2026-12-17): vem dos documentos com que ela é
    # criada e não se mistura — documento de outra empresa não entra.
    empresa = models.ForeignKey('core.Empresa', on_delete=models.PROTECT, related_name='sequencias')
    # Nome livre do Pátio (2026-11-17): enquanto o controle paralelo na planilha existir,
    # eles põem aqui o nome da aba do Excel para achar a sequência pelos dois lados.
    descricao = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ABERTA)
    criado_em = models.DateTimeField(auto_now_add=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='sequencias_criadas',
    )
    concluida_em = models.DateTimeField(null=True, blank=True)
    # Sequência automática do marketplace (2026-12-23): o dia em que as notas entraram. Uma por
    # empresa e por dia, criada pela importação (`apps.marketplace.servicos`); vazio = sequência
    # montada pelo Pátio.
    entrada_automatica = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-criado_em']
        verbose_name = 'Sequência'
        verbose_name_plural = 'Sequências'
        constraints = [
            models.UniqueConstraint(fields=['empresa', 'entrada_automatica'],
                                    name='sequencia_automatica_por_dia'),
        ]

    def __str__(self):
        return f'Sequência {self.numero} [{self.status}]'

    def recalcular_status(self):
        """Concluída quando todos os pedidos estão em estado final (não conforme não trava).

        Aguardando fechamento conta como final: a conferência acabou — o fechamento
        da sobra é ato administrativo do Sup. Pátio e não deve travar a sequência.
        """
        finais = (
            Pedido.Status.CONFERIDO, Pedido.Status.NAO_CONFORME,
            Pedido.Status.CANCELADO, Pedido.Status.AGUARDANDO_FECHAMENTO,
            Pedido.Status.EMBARCADO, Pedido.Status.DEVOLUCAO, Pedido.Status.CONFERIDO_FORA,
        )
        status_pedidos =list(self.pedidos.values_list('status', flat=True))
        if status_pedidos and all(s in finais for s in status_pedidos):
            if self.status != self.Status.CONCLUIDA:
                self.status = self.Status.CONCLUIDA
                self.concluida_em = timezone.now()
                self.save(update_fields=['status', 'concluida_em'])


class Separador(models.Model):
    """Trabalhador físico que separa mercadoria no estoque (em geral extras).

    Não é usuário do sistema — sem login. Se um dia contratado/precisar logar,
    cria-se o User e vincula em `user` (histórico preservado). Ver DESIGN.md §2.
    """

    class Tipo(models.TextChoices):
        EXTRA = 'extra', 'Extra'
        FUNCIONARIO = 'funcionario', 'Funcionário'

    nome = models.CharField(max_length=255)
    apelido = models.CharField(max_length=100, blank=True)
    documento = models.CharField(max_length=30, blank=True)
    tipo = models.CharField(max_length=20, choices=Tipo.choices, default=Tipo.EXTRA)
    ativo = models.BooleanField(default=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='separador_registro',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nome']
        verbose_name = 'Separador'
        verbose_name_plural = 'Separadores'

    def __str__(self):
        return self.apelido or self.nome


class SeparadorLiberacao(models.Model):
    """Escala diária: quem está atuando como separador na data (Sup. Pátio marca)."""

    separador = models.ForeignKey(Separador, on_delete=models.CASCADE, related_name='liberacoes')
    data = models.DateField()
    liberado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='liberacoes_concedidas',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-data']
        constraints = [
            models.UniqueConstraint(fields=['separador', 'data'], name='liberacao_unica_por_dia'),
        ]
        verbose_name = 'Liberação diária'
        verbose_name_plural = 'Liberações diárias'

    def __str__(self):
        return f'{self.separador} liberado em {self.data}'


class EtiquetaVtex(models.Model):
    pedido = models.OneToOneField(Pedido, on_delete=models.CASCADE, related_name='etiqueta_vtex')
    formato = models.CharField(max_length=10)
    conteudo = models.BinaryField()
    recebida_em = models.DateTimeField(auto_now_add=True)
    hash = models.CharField(max_length=64)


class Impressora(models.Model):
    class TipoConexao(models.TextChoices):
        REDE = 'rede', 'Rede (TCP/IP)'
        USB = 'usb', 'USB (via agent)'

    class FormatoPreferido(models.TextChoices):
        ZPL = 'zpl', 'ZPL'
        PDF = 'pdf', 'PDF'

    nome = models.CharField(max_length=100)
    modelo = models.CharField(max_length=100)
    tipo_conexao = models.CharField(max_length=10, choices=TipoConexao.choices)
    formato_preferido = models.CharField(max_length=5, choices=FormatoPreferido.choices, default=FormatoPreferido.ZPL)
    ip = models.GenericIPAddressField(null=True, blank=True)
    porta = models.IntegerField(default=9100)
    agent_id = models.CharField(max_length=100, blank=True)
    dpi = models.IntegerField(default=203)
    largura_mm = models.IntegerField(default=100)
    altura_mm = models.IntegerField(default=150)
    mesa = models.CharField(max_length=50, blank=True)
    ativa = models.BooleanField(default=True)
    ultimo_heartbeat = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.nome} ({self.modelo})'


class PrintAgent(models.Model):
    hostname = models.CharField(max_length=100)
    token = models.CharField(max_length=64, unique=True, default=secrets.token_hex)
    criado_em = models.DateTimeField(auto_now_add=True)
    ultimo_heartbeat = models.DateTimeField(null=True, blank=True)
    versao = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.hostname


class PrintJob(models.Model):
    class Status(models.TextChoices):
        PENDENTE = 'pendente', 'Pendente'
        RETIRADO = 'retirado', 'Retirado'
        ERRO = 'erro', 'Erro'

    impressora = models.ForeignKey(Impressora, on_delete=models.CASCADE, related_name='jobs')
    conteudo = models.BinaryField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDENTE)
    criado_em = models.DateTimeField(auto_now_add=True)
    retirado_em = models.DateTimeField(null=True, blank=True)
    erro = models.TextField(blank=True)

    class Meta:
        ordering = ['criado_em']


class Lote(models.Model):
    etiquetador = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='lotes'
    )
    impressora = models.ForeignKey(Impressora, on_delete=models.PROTECT)
    criado_em = models.DateTimeField(auto_now_add=True)
    finalizado_em = models.DateTimeField(null=True, blank=True)
    mesa = models.CharField(max_length=50, blank=True)
    qtd_pedidos = models.IntegerField(default=0)

    def __str__(self):
        return f'Lote {self.pk} ({self.qtd_pedidos} pedidos)'


class LotePedido(models.Model):
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name='itens')
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE)
    ordem = models.IntegerField()
    confirmado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['ordem']
        unique_together = [('lote', 'pedido')]


class DivergenciaBarra(models.Model):
    """Barra bipada que não bate com o EAN/SKU do item, liberada pelo supervisor (DESIGN.md §4.1).

    Mercadoria certa etiquetada errado na fábrica. O vínculo vale SÓ para esta
    ocorrência — nunca vira alias global da barra. Insumo do relatório de
    etiquetagem errada para cobrança da fábrica.
    """

    pedido_item = models.ForeignKey(
        PedidoItem, on_delete=models.CASCADE, related_name='divergencias',
    )
    codigo_bipado = models.CharField(max_length=100)
    qtd = models.IntegerField()
    vinculado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='divergencias_liberadas',
    )
    observacao = models.TextField(blank=True)
    # Preenchido quando o bip entrou por um código alternativo cadastrado (2026-11-17):
    # ninguém liberou à mão, mas a etiqueta errada continua contando para a cobrança.
    alias = models.ForeignKey(
        'CodigoBarrasAlias', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='divergencias',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em']
        verbose_name = 'Divergência de barra'
        verbose_name_plural = 'Divergências de barra'

    def __str__(self):
        return f'{self.codigo_bipado} → {self.pedido_item.sku} (x{self.qtd})'


class CodigoBarrasAlias(models.Model):
    """Barra impressa errada na fábrica, em série, aceita como se fosse a certa (2026-11-17).

    Diferente da `DivergenciaBarra` (uma ocorrência liberada pelo supervisor), aqui a
    etiqueta errada está em TODAS as peças de um produto há anos (vem errada da China)
    e nunca vai ser corrigida — travar o conferente a cada peça não resolve nada.
    O Senior está certo: `codigo_certo` é o EAN efetivo do item (`PedidoItem.ean`).

    Cada bip que entra por aqui continua virando `DivergenciaBarra` (com `alias`
    preenchido) para a cobrança da fábrica — o registro não some, só não trava.
    Cadastro só no Django Admin de propósito: não é para qualquer um.
    """

    codigo_lido = models.CharField(
        'código lido (errado)', max_length=100, unique=True,
        help_text='O que a etiqueta da peça tem impresso e o coletor lê.',
    )
    codigo_certo = models.CharField(
        'código certo (EAN do Senior)', max_length=100, db_index=True,
        help_text='O código de barras cadastrado no Senior para o produto — o EAN que aparece no item do documento.',
    )
    ativo = models.BooleanField(default=True, help_text='Desligue quando a fábrica corrigir a etiqueta.')
    observacao = models.TextField(blank=True, help_text='Produto, desde quando vem errado, quem informou.')
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='aliases_barra_criados',
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-ativo', 'codigo_certo']
        verbose_name = 'Código de barras alternativo'
        verbose_name_plural = 'Códigos de barras alternativos'

    def __str__(self):
        return f'{self.codigo_lido} → {self.codigo_certo}'

    def clean(self):
        from django.core.exceptions import ValidationError

        self.codigo_lido = (self.codigo_lido or '').strip()
        self.codigo_certo = (self.codigo_certo or '').strip()
        if not self.codigo_lido or not self.codigo_certo:
            return
        if self.codigo_lido == self.codigo_certo:
            raise ValidationError({'codigo_lido': 'O código lido é igual ao certo — não há o que substituir.'})
        # O código "errado" pode ser o EAN verdadeiro de outro produto: aí bipar esse outro
        # produto viraria o item errado em silêncio. Bloqueia e mostra qual item é.
        dono = (
            PedidoItem.objects.filter(ean=self.codigo_lido)
            .order_by('-id').values_list('sku', 'descricao').first()
        )
        if dono:
            raise ValidationError({
                'codigo_lido': f'Este código já é o EAN de um produto importado do Senior '
                               f'({dono[0]} — {dono[1]}). Cadastrá-lo como alternativo faria esse '
                               f'produto ser lido como outro.',
            })

    def produto(self):
        """SKU e descrição do último item importado com o EAN certo — só para conferir no admin."""
        return (
            PedidoItem.objects.filter(ean=self.codigo_certo)
            .order_by('-id').values_list('sku', 'descricao').first()
        )


class ErroSeparacao(models.Model):
    """Sobra/falta física registrada na conclusão da conferência (DESIGN.md §4.2).

    Atribuído ao separador apontado no pedido — fecha o ciclo de qualidade.
    Falta (a_menos) complementa o Não Conforme; sobra (a_mais) deixa concluir,
    com fechamento configurável pelo Sup. Pátio.
    """

    class Tipo(models.TextChoices):
        A_MAIS = 'a_mais', 'Sobra (a mais)'
        A_MENOS = 'a_menos', 'Falta (a menos)'

    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='erros_separacao')
    pedido_item = models.ForeignKey(
        PedidoItem, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='erros_separacao',
    )
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    qtd = models.IntegerField()
    separador = models.ForeignKey(
        Separador, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='erros_separacao',
    )
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='erros_registrados',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-criado_em']
        verbose_name = 'Erro de separação'
        verbose_name_plural = 'Erros de separação'

    def __str__(self):
        return f'{self.get_tipo_display()} x{self.qtd} — pedido {self.pedido_id}'


class PedidoLog(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name='logs')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    acao = models.CharField(max_length=100)
    payload = models.JSONField(default=dict)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['criado_em']
        # Painéis que leem o log por ação e período (Agora, Desempenho dos conferentes) varriam a
        # tabela inteira a cada consulta — 2026-12-03
        indexes = [models.Index(fields=['acao', 'criado_em'], name='pedidolog_acao_criado_idx')]
