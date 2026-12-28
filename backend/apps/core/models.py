from django.contrib.auth.models import AbstractUser
from django.db import models


class Configuracao(models.Model):
    """Configurações operacionais do sistema (DESIGN.md — "Configurações do sistema").

    Editável pelo admin no Django admin. `obter()` devolve o default quando a
    chave ainda não foi cadastrada.
    """

    class Chave(models.TextChoices):
        LIBERACAO_PROXIMA_SEQUENCIA = 'liberacao_proxima_sequencia', 'Liberação da próxima sequência'
        FECHAMENTO_SOBRA = 'fechamento_sobra', 'Fechamento de pedido com sobra'
        JANELA_SYNC_DIAS = 'janela_sync_dias', 'Janela do sync Senior (dias)'
        IMPRESSORA_PADRAO = 'impressora_padrao', 'Impressora padrão das etiquetas de volume'
        ETIQUETA_AUTOMATICA = 'etiqueta_automatica', 'Imprimir etiqueta de volume ao concluir'
        ETIQUETA_MODELO = 'etiqueta_modelo', 'Modelo da etiqueta de volume'
        ETIQUETA_EXIGE_NF = 'etiqueta_exige_nf', 'Etiqueta de volume só com NF emitida'
        ETIQUETA_EXIGE_VOLUMES = 'etiqueta_exige_volumes', 'Etiqueta de volume só com volumes iguais aos da NF'
        CCE_MODO = 'cce_modo', 'Carta de correção: modo'
        CCE_TIPGER = 'cce_tipger', 'Carta de correção: tipo de geração (tipGer)'
        CCE_TEXTO = 'cce_texto', 'Carta de correção: texto (montado | livre)'
        CCE_PERFIS = 'cce_perfis', 'Carta de correção: perfis que podem corrigir'
        CCE_VOLUMES_AUTOMATICA = 'cce_volumes_automatica', 'Carta de correção: gerar sozinha a dos volumes'
        CCE_VOLUMES_AUTOMATICA_DESDE = 'cce_volumes_automatica_desde', 'Carta de correção automática: ligada desde'
        VOLUME_CAIXA = 'volume_caixa', 'Volume da caixa padrão (cm³) — aviso de caixa cheia'
        DOIS_FATORES = 'dois_fatores', 'Login com código de verificação (2 fatores) para admin e supervisores'
        MARKETPLACE_ENVIAR_NOTA = 'marketplace_enviar_nota', 'Marketplace: o Separa informa a nota no pedido'
        MARKETPLACE_ORGANIZAR_ENVIO = 'marketplace_organizar_envio', 'Marketplace: o Separa organiza o envio (coleta ou postagem)'
        MARKETPLACE_BAIXAR_ETIQUETA = 'marketplace_baixar_etiqueta', 'Marketplace: o Separa baixa a etiqueta'
        MARKETPLACE_ENVIO_HORAS = 'marketplace_envio_horas', 'Marketplace: horário em que o envio pode ser organizado'
        MARKETPLACE_ENVIO_ESPERA_MIN = 'marketplace_envio_espera_min', 'Marketplace: minutos de espera depois do pagamento'

    # valores válidos por chave (documentação viva; o admin não valida à força)
    DEFAULTS = {
        'liberacao_proxima_sequencia': 'ao_terminar_meus_pedidos',  # | ao_concluir_sequencia_inteira
        'fechamento_sobra': 'supervisor_patio',                     # | conferente
        # Só importa pedidos/NFs com datemi dentro dos últimos N dias.
        # 5 = valor definido para produção (2026-09-09); ajustável no admin sem redeploy.
        'janela_sync_dias': '5',
        # Etiqueta de volume (2026-10-07): id da Impressora que recebe a impressão
        # automática ao virar Conferido ('' = ninguém; fica em "Etiquetas pendentes").
        'impressora_padrao': '',
        'etiqueta_automatica': 'sim',                              # | nao
        # Modelo da etiqueta (2026-10-23): 'padrao' (descrição + SKU, 8 itens por
        # etiqueta) | 'compacta' (só SKU em 2 colunas, 28 itens). Ver apps/impressao/etiqueta.py.
        'etiqueta_modelo': 'padrao',
        # Etiqueta só com NF (2026-10-27): 'sim' = pedido só imprime depois de faturado
        # (NF vinculada pela E140IPV); 'nao' = volta à regra antiga (só transportadora).
        # Documento do tipo nota_fiscal já é a NF, não é afetado.
        'etiqueta_exige_nf': 'sim',                                # | nao
        # Etiqueta só com volumes batendo (2026-11-09): 'sim' = a quantidade de volumes com
        # itens no Separa tem que ser igual ao `qtdemb` da NF (Pedido.nf_volumes); diferente,
        # o botão fica desabilitado e a automática não sai até a carta de correção ajustar a
        # nota (a própria CC-e dispara a impressão quando iguala). NF sem `qtdemb` lido ainda
        # não bloqueia. 'nao' = ignora a comparação.
        'etiqueta_exige_volumes': 'sim',                           # | nao
        # Carta de correção (2026-10-22): desligado | gravar | gravar_e_transmitir.
        # 'gravar' cria a carta 'Não enviada' no Senior (o faturamento transmite lá);
        # 'gravar_e_transmitir' também chama EmitirCartaCorrecao (evento na SEFAZ, sem volta).
        'cce_modo': 'desligado',
        'cce_tipger': '2',                                         # 1 gera XML | 2 WS eDocs
        # Texto da carta (2026-10-27, enquanto a diretoria discute): 'montado' = o sistema
        # escreve "ALTERA-SE X PARA: Y" + complemento opcional | 'livre' = o usuário
        # digita o texto inteiro (obrigatório). As cartas anteriores são repetidas nos dois.
        'cce_texto': 'montado',                                    # | livre
        # Quem pode corrigir NF (2026-10-28): perfis separados por vírgula, entre
        # supervisor_vendas e supervisor_patio. Admin sempre pode (não precisa listar).
        # De propósito só editável aqui (Django Admin), nunca em Gestão → Cartas de
        # correção: um supervisor não pode dar a permissão a si mesmo.
        'cce_perfis': 'supervisor_vendas,supervisor_patio',
        # Carta automática dos volumes (2026-11-26): 'sim' = documento Conferido com volumes
        # diferentes dos da nota, com transportadora e fora de cotação, ganha a carta sozinho
        # (apps/carta_correcao/automatica.py). Só vale no modo gravar_e_transmitir e só para o
        # que for concluído depois de ligada — `_desde` (ISO) é gravado ao ligar pelo painel.
        'cce_volumes_automatica': 'nao',                           # | sim
        'cce_volumes_automatica_desde': '',
        # Caixa cheia na conferência (2026-11-23): volume interno da caixa padrão, na unidade
        # das medidas da E075DER (cm → cm³). soma(qtd × COMDER × LARDER × ALTDER) / este valor
        # > 1 = não cabe. Ver apps/conferencia/caixas.py.
        'volume_caixa': '102396',
        # Dois fatores no login (2026-12-23): 'sim' = admin e supervisores entram com a senha E
        # o código de 6 dígitos do aplicativo autenticador do celular (apps/core/dois_fatores.py).
        # 'nao' = só a senha, como sempre. Conferente e embarcador nunca pedem código.
        'dois_fatores': 'nao',                                     # | sim
        # Marketplace (2026-12-23, apps/marketplace): cada passo que MEXE no pedido lá tem a sua
        # chave, todas desligadas — o deploy não liga nada. Só valem em ambiente com
        # MARKETPLACE_ACOES ligado (produção). Com um passo desligado o Separa só olha: se alguém
        # fizer o passo à mão no painel, ele percebe e segue para o próximo.
        'marketplace_enviar_nota': 'nao',                          # | sim
        'marketplace_organizar_envio': 'nao',                      # | sim  (não tem volta: o prazo de envio começa)
        'marketplace_baixar_etiqueta': 'nao',                      # | sim
        # O envio só é organizado de segunda a sexta dentro deste horário (HH:MM-HH:MM) e depois
        # de N minutos do pagamento (a Shopee recomenda 1 hora: o comprador ainda pode cancelar).
        'marketplace_envio_horas': '07:00-15:00',
        'marketplace_envio_espera_min': '60',
    }

    chave = models.CharField(max_length=50, choices=Chave.choices, unique=True)
    valor = models.CharField(max_length=50)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuração'
        verbose_name_plural = 'Configurações'

    def __str__(self):
        return f'{self.get_chave_display()}: {self.valor}'

    @classmethod
    def obter(cls, chave: str) -> str:
        try:
            return cls.objects.get(chave=chave).valor
        except cls.DoesNotExist:
            return cls.DEFAULTS.get(chave, '')


class ExecucaoTarefa(models.Model):
    """Heartbeat das tarefas Celery (observabilidade, 2026-10-08).

    Uma linha por execução, gravada pelo decorator `apps.core.tarefas.registrar_execucao`:
    começa como `rodando` e termina `ok` ou `erro`. É o que responde "o sync
    rodou? quando? demorou quanto? deu erro?" sem abrir `docker logs`. O
    `/api/saude/` lê daqui a última execução de cada tarefa e marca `atrasada`
    quando passou de 3× o intervalo do beat. Retenção: 7 dias (limpeza no
    próprio decorator).
    """

    class Status(models.TextChoices):
        RODANDO = 'rodando', 'Rodando'
        OK = 'ok', 'OK'
        ERRO = 'erro', 'Erro'

    tarefa = models.CharField(max_length=120, db_index=True)       # nome Celery (módulo.função)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RODANDO)
    iniciada_em = models.DateTimeField(db_index=True)
    terminada_em = models.DateTimeField(null=True, blank=True)
    duracao_ms = models.IntegerField(null=True, blank=True)
    worker = models.CharField(max_length=100, blank=True)
    resultado = models.JSONField(null=True, blank=True)             # retorno da task (dict)
    erro = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Execução de tarefa'
        verbose_name_plural = 'Execuções de tarefas'
        ordering = ['-iniciada_em']
        indexes = [models.Index(fields=['tarefa', '-iniciada_em'])]

    def __str__(self):
        return f'{self.tarefa.rsplit(".", 1)[-1]} {self.status} {self.iniciada_em:%d/%m %H:%M:%S}'


class ErroCliente(models.Model):
    """Erro que aconteceu no web ou no coletor (observabilidade, 2026-10-08).

    O frontend (error.tsx + window.onerror) e o mobile (ErrorBoundary +
    ErrorUtils) mandam `POST /api/erros-cliente/` quando algo quebra na mão
    do usuário. Antes disso, um app travado no coletor só era descoberto se
    o conferente contasse. Entra em Admin → Saúde (24 h) e no Django admin.
    Retenção: 30 dias (limpeza no próprio endpoint).
    """

    class Origem(models.TextChoices):
        WEB = 'web', 'Web'
        MOBILE = 'mobile', 'Mobile'

    origem = models.CharField(max_length=10, choices=Origem.choices)
    tela = models.CharField(max_length=200, blank=True)        # rota / pathname
    mensagem = models.CharField(max_length=500)
    stack = models.TextField(blank=True)
    versao = models.CharField(max_length=40, blank=True)       # APK 0.7.0 / build do web
    dispositivo = models.CharField(max_length=200, blank=True) # modelo / user agent resumido
    usuario = models.ForeignKey('core.User', null=True, blank=True, on_delete=models.SET_NULL)
    extra = models.JSONField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Erro de cliente'
        verbose_name_plural = 'Erros de cliente'
        ordering = ['-criado_em']

    def __str__(self):
        return f'[{self.origem}] {self.mensagem[:60]}'


class Empresa(models.Model):
    """Empresa do Senior atendida pelo Separa (2026-12-17 — etapa 1 do multiempresa).

    Todo documento (`Pedido`) é de uma empresa e cada usuário tem as empresas liberadas
    (`User.empresas`): o que ele lista, procura ou abre fica dentro delas. A regra do
    filtro mora em `apps/core/empresas.py`.

    Leitura do Senior (2026-12-18 — etapa 2, fatia A): `senior_ler` liga a importação dos
    documentos e dos embarques desta empresa e `senior_filiais` diz de quais filiais (a
    empresa 8 tem a filial 2, o Full, que não passa pelo Separa). Empresa nova nasce com a
    leitura desligada; a Altomax ficou ligada com todas as filiais pela migration `core.0021`.

    Regras por empresa (2026-12-18 — etapa 2, fatia B): `etiqueta_volume` e `carta_correcao`
    dizem se os documentos desta empresa usam a etiqueta de volume 10x15 e a carta de correção
    (à mão e a automática dos volumes) do Separa. Empresa nova nasce com as duas desligadas; as
    que já existiam ficaram ligadas pela migration `core.0022`. Quem lê é
    `apps/core/empresas.py` (`imprime_etiqueta` / `faz_carta`). O resto das regras (modelo da
    etiqueta, exigir NF, volumes = nota, modo da carta) continua único, em `Configuracao`.

    Marketplace (2026-12-23): `entrada_marketplace` liga o caminho do e-commerce — a nota entra
    sozinha na sequência do dia e fica "aguardando etiqueta" (`Pedido.aguardando_etiqueta`) até
    a etiqueta do marketplace ser baixada. Regra em `apps/marketplace`.
    `entrada_marketplace_desde`: só entram notas emitidas desse dia em diante (preenchido com o
    dia em que a entrada foi ligada, se ficar em branco) — sem isso, ligar a empresa traria a
    janela inteira do sync (30 dias em produção) de notas já despachadas.
    """

    TODAS_FILIAIS = 'todas'

    codigo = models.PositiveIntegerField('código no Senior', unique=True)   # CODEMP
    nome = models.CharField(max_length=80)
    ativa = models.BooleanField(default=True)
    senior_ler = models.BooleanField(
        'ler do Senior', default=False,
        help_text='Ligado: o Separa importa os pedidos, as notas e os embarques desta empresa. '
                  'Desligado: nada novo entra (o que já está no Separa continua sendo acompanhado: '
                  'cancelamento, transportadora, nota).',
    )
    senior_filiais = models.CharField(
        'filiais lidas', max_length=60, blank=True,
        help_text='Códigos das filiais no Senior separados por vírgula (ex.: 1), ou a palavra '
                  '"todas". Obrigatório para ligar a leitura — em branco nada é lido.',
    )
    etiqueta_volume = models.BooleanField(
        'etiqueta de volume', default=False,
        help_text='Ligado: os documentos desta empresa imprimem a etiqueta de volume 10x15 do Separa '
                  '(com a marca ALTOMAX e as regras de Admin → Impressoras). Desligado: nenhuma '
                  'etiqueta de volume sai para ela — nem automática, nem pelo botão.',
    )
    carta_correcao = models.BooleanField(
        'carta de correção', default=False,
        help_text='Ligado: as notas desta empresa podem receber carta de correção pelo Separa '
                  '(Corrigir NF e a carta automática dos volumes). Desligado: o Separa não faz '
                  'carta de correção para ela.',
    )
    entrada_marketplace = models.BooleanField(
        'entrada automática do marketplace', default=False,
        help_text='Ligado (e-commerce): a nota importada desta empresa entra sozinha na sequência do '
                  'dia, sem Vendas nem Pátio, e fica "aguardando etiqueta" — o conferente só consegue '
                  'pegá-la depois que a etiqueta do marketplace foi baixada. Os pedidos em aberto '
                  'desta empresa deixam de ser importados (só as notas). Desligado: o caminho de sempre.',
    )
    entrada_marketplace_desde = models.DateField(
        'entram notas emitidas a partir de', null=True, blank=True,
        help_text='Com a entrada automática ligada, só entram no Separa as notas desta empresa emitidas '
                  'deste dia em diante — as anteriores não são importadas (já foram despachadas à mão). '
                  'Em branco ao ligar = hoje. Para começar só com as notas de amanhã, escreva a data de amanhã.',
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['codigo']
        verbose_name = 'Empresa'
        verbose_name_plural = 'Empresas'

    def __str__(self):
        return f'{self.codigo} · {self.nome}'

    def save(self, *args, **kwargs):
        # entrada do marketplace ligada sem data = vale de hoje em diante (nunca a janela inteira)
        if self.entrada_marketplace and not self.entrada_marketplace_desde:
            from django.utils import timezone
            self.entrada_marketplace_desde = timezone.localdate()
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = list(kwargs['update_fields']) + ['entrada_marketplace_desde']
        super().save(*args, **kwargs)

    def clean(self):
        from django.core.exceptions import ValidationError
        bruto = (self.senior_filiais or '').strip().lower()
        if bruto == self.TODAS_FILIAIS:
            self.senior_filiais = self.TODAS_FILIAIS
        elif bruto:
            partes = [x.strip() for x in bruto.replace(';', ',').split(',') if x.strip()]
            if not partes or not all(x.isdigit() and int(x) > 0 for x in partes):
                raise ValidationError({'senior_filiais': 'Use os códigos das filiais separados por vírgula (ex.: 1 ou 1,3) ou a palavra "todas".'})
            self.senior_filiais = ','.join(str(n) for n in sorted({int(x) for x in partes}))
        else:
            self.senior_filiais = ''
        if self.senior_ler and not self.senior_filiais:
            raise ValidationError({'senior_filiais': 'Para ligar a leitura, diga quais filiais ler (ex.: 1) ou escreva "todas".'})

    @property
    def filiais_lidas(self):
        """Filiais que a leitura do Senior traz: `None` = todas; tupla de códigos; `()` = nenhuma
        (campo em branco ou ilegível — a empresa não é lida, ver `empresas.empresas_lidas`)."""
        bruto = (self.senior_filiais or '').strip().lower()
        if bruto == self.TODAS_FILIAIS:
            return None
        return tuple(sorted({int(x) for x in bruto.replace(';', ',').split(',') if x.strip().isdigit() and int(x) > 0}))


class User(AbstractUser):
    class Perfil(models.TextChoices):
        CONFERENTE = 'conferente', 'Conferente'
        SUPERVISOR_VENDAS = 'supervisor_vendas', 'Supervisor de Vendas'
        SUPERVISOR_PATIO = 'supervisor_patio', 'Supervisor de Pátio'
        ADMIN = 'admin', 'Admin'
        # Confere os volumes no embarque (2026-11-28 — apps/embarques)
        EMBARCADOR = 'embarcador', 'Embarcador'
        ETIQUETADOR = 'etiquetador', 'Etiquetador'  # CONGELADO — escopo antigo

    class Genero(models.TextChoices):
        FEMININO = 'f', 'Feminino'
        MASCULINO = 'm', 'Masculino'

    perfil = models.CharField(max_length=20, choices=Perfil.choices, default=Perfil.CONFERENTE)
    # Só escolhe a figura do cartão em Gestão → Agora (2026-12-16): feminino = figura feminina;
    # masculino ou vazio = a figura de sempre. Preenchido à mão no Django Admin — não se deduz do nome.
    genero = models.CharField('gênero', max_length=1, choices=Genero.choices, blank=True, default='')
    # Empresas liberadas (2026-12-17): o usuário só vê documentos, sequências, embarques e
    # painéis delas. Preenchido no Django Admin; vazio = não vê nada quando há mais de uma
    # empresa cadastrada. Ver apps/core/empresas.py.
    empresas = models.ManyToManyField(
        'core.Empresa', blank=True, related_name='usuarios', verbose_name='empresas liberadas',
    )

    def __str__(self):
        return f'{self.username} ({self.get_perfil_display()})'


class DoisFatores(models.Model):
    """Aplicativo autenticador de um usuário (2026-12-23 — ver apps/core/dois_fatores.py).

    Nasce no primeiro login com os dois fatores ligados (sem `confirmado_em`: a pessoa ainda
    não leu o QR Code) e passa a valer quando ela digita o primeiro código certo. `segredo` é
    a chave que o aplicativo do celular guarda — nunca aparece no Django Admin nem em log.
    `ultimo_passo` impede o mesmo código de valer duas vezes; `falhas` / `bloqueado_ate` são
    o limite de tentativas. Apagar a linha (ação "Zerar os 2 fatores" nos usuários) faz a
    pessoa cadastrar o aplicativo de novo no próximo login.
    """

    user = models.OneToOneField('core.User', on_delete=models.CASCADE, related_name='dois_fatores')
    segredo = models.CharField(max_length=64)
    confirmado_em = models.DateTimeField(null=True, blank=True)
    ultimo_uso_em = models.DateTimeField(null=True, blank=True)
    ultimo_passo = models.BigIntegerField(default=0)
    falhas = models.PositiveSmallIntegerField(default=0)
    bloqueado_ate = models.DateTimeField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Aplicativo autenticador (2 fatores)'
        verbose_name_plural = 'Aplicativos autenticadores (2 fatores)'

    def __str__(self):
        return f'{self.user.username}: {"cadastrado" if self.confirmado_em else "aguardando o primeiro código"}'


class MedidaRequisicao(models.Model):
    """Tempos de resposta da API resumidos por janela de 5 minutos, ação e perfil (Admin →
    Desempenho, 2026-11-26 — ver apps/core/desempenho.py). `f0`…`f14` são o histograma: quantas
    requisições caíram em cada faixa de `desempenho.LIMITES_MS` (a última é "acima do maior
    limite"); com ele a tela estima mediana e 95% sem guardar uma linha por requisição."""

    inicio = models.DateTimeField(db_index=True)   # começo da janela
    acao = models.CharField(max_length=40)         # desempenho.classificar()
    perfil = models.CharField(max_length=20, blank=True)
    n = models.IntegerField(default=0)
    soma_ms = models.BigIntegerField(default=0)
    max_ms = models.IntegerField(default=0)
    erros = models.IntegerField(default=0)         # respostas 5xx
    f0 = models.IntegerField(default=0)
    f1 = models.IntegerField(default=0)
    f2 = models.IntegerField(default=0)
    f3 = models.IntegerField(default=0)
    f4 = models.IntegerField(default=0)
    f5 = models.IntegerField(default=0)
    f6 = models.IntegerField(default=0)
    f7 = models.IntegerField(default=0)
    f8 = models.IntegerField(default=0)
    f9 = models.IntegerField(default=0)
    f10 = models.IntegerField(default=0)
    f11 = models.IntegerField(default=0)
    f12 = models.IntegerField(default=0)
    f13 = models.IntegerField(default=0)
    f14 = models.IntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['inicio', 'acao', 'perfil'], name='medida_requisicao_unica')]
        verbose_name = 'Medida de requisições'
        verbose_name_plural = 'Medidas de requisições'

    def __str__(self):
        return f'{self.inicio:%d/%m %H:%M} {self.acao} [{self.perfil or "-"}] n={self.n}'


class RequisicaoLenta(models.Model):
    """Requisição demorada, guardada uma a uma (2026-11-26): acima de 1 s para o conferente,
    de 2 s para os demais. É o "que tela, de quem, a que horas" de Admin → Desempenho."""

    quando = models.DateTimeField(db_index=True)
    metodo = models.CharField(max_length=8)
    caminho = models.CharField(max_length=200)
    acao = models.CharField(max_length=40)
    status_http = models.IntegerField()
    duracao_ms = models.IntegerField()
    usuario = models.CharField(max_length=150, blank=True)
    perfil = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ['-quando']
        verbose_name = 'Requisição lenta'
        verbose_name_plural = 'Requisições lentas'

    def __str__(self):
        return f'{self.quando:%d/%m %H:%M:%S} {self.metodo} {self.caminho} {self.duracao_ms} ms'
