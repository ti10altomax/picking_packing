from rest_framework import serializers
from django.utils import timezone
from django.utils.timesince import timesince
from .models import DivergenciaBarra, Pedido, PedidoItem, Volume, VolumeItem


class PedidoItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PedidoItem
        fields = ['id', 'sku', 'descricao', 'ean', 'qtd_pedida', 'qtd_separada', 'status']


class VolumeItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = VolumeItem
        fields = ['id', 'pedido_item_id', 'qtd', 'criado_em']


class VolumeSerializer(serializers.ModelSerializer):
    """Mesmo formato do detalhe da conferência (`conferencia.views._serializar_volume`):
    o supervisor vê, em Conferidos, o que foi em cada volume (2026-11-06)."""
    itens = VolumeItemSerializer(many=True, read_only=True)
    # Embalagem do Senior escolhida ao abrir o volume (2026-12-01) — Conferidos mostra para a cotação
    embalagem = serializers.SerializerMethodField()

    class Meta:
        model = Volume
        fields = ['id', 'tipo', 'identificador', 'op', 'embalagem', 'criado_em', 'fechado_em', 'itens']

    def get_embalagem(self, obj):
        from .embalagens import serializar
        return serializar(obj.embalagem)


def _nome_separado_por(obj):
    """Nome do separador apontado; 'Não identificado' fica destacado nos relatórios."""
    if obj.separado_por:
        return str(obj.separado_por)
    if obj.separador_nao_identificado:
        return 'Não identificado'
    return None


def _formatar_duracao(inicio, fim):
    """Formata o delta entre dois timestamps como '5min', '1h12min', '12s'."""
    if not inicio or not fim:
        return None
    total = int((fim - inicio).total_seconds())
    if total < 0:
        return None
    if total < 60:
        return f'{total}s'
    minutos, _ = divmod(total, 60)
    if minutos < 60:
        return f'{minutos}min'
    horas, minutos = divmod(minutos, 60)
    return f'{horas}h{minutos:02d}min'


class PedidoListSerializer(serializers.ModelSerializer):
    """Serializer slim para listagens (sem itens). Usa qtd_itens anotado no queryset."""
    qtd_itens = serializers.IntegerField(read_only=True)
    qtd_divergencias = serializers.IntegerField(read_only=True)
    # Só existe com ?ordem=transportadora (anotação no queryset); fora disso o campo some.
    qtd_transportadora = serializers.IntegerField(read_only=True, required=False)
    # Última impressão `ok` da etiqueta de volume (anotação no queryset da lista)
    etiqueta_volume_em = serializers.DateTimeField(read_only=True, required=False)
    # Por que o botão Etiqueta está desabilitado ({codigo, mensagem}) ou null = pode imprimir.
    # Regra única no servidor (apps/impressao/services.verificar_elegivel), inclusive a
    # configuração "só com NF" — web e mobile só exibem.
    etiqueta_bloqueio = serializers.SerializerMethodField()
    etiqueta_marketplace = serializers.SerializerMethodField()
    # A transportadora foi trocada no Senior depois da última etiqueta impressa (2026-12-01):
    # a etiqueta na caixa está com a antiga → a tela pede reimpressão. Só na lista (anotação).
    etiqueta_transportadora_antiga = serializers.SerializerMethodField()
    devolucao_por_username = serializers.CharField(source='devolucao_por.username', read_only=True, default=None)
    conferido_fora_por_username = serializers.CharField(source='conferido_fora_por.username', read_only=True, default=None)
    tempo_espera = serializers.SerializerMethodField()
    duracao_conferencia = serializers.SerializerMethodField()
    conferente_username = serializers.CharField(source='conferente.username', read_only=True)
    separado_por_nome = serializers.SerializerMethodField()
    sequencia_numero = serializers.IntegerField(source='sequencia.numero', read_only=True)
    tipo_label = serializers.CharField(source='get_tipo_display', read_only=True)
    frete_label = serializers.CharField(read_only=True)
    # Só tipo=pedido: NFs que saíram dele e viraram documento (faturamento parcial,
    # 2026-11-05) — o Sup. Vendas vê que a venda também está na lista como nota.
    nfs_documento = serializers.SerializerMethodField()

    class Meta:
        model = Pedido
        fields = [
            'id', 'empresa', 'tipo', 'tipo_label', 'numero_externo', 'cliente', 'status', 'criado_em',
            'frete', 'frete_label', 'codtra', 'transportadora', 'qtd_transportadora',
            'nf_codsnf', 'nf_numero', 'pedidos_origem', 'nfs_documento',
            'conferencia_iniciada_em', 'conferido_em', 'selecionado_em', 'atribuido_em',
            'conferente', 'conferente_username',
            'sequencia', 'sequencia_numero',
            'separado_por', 'separado_por_nome', 'separador_nao_identificado',
            'qtd_itens', 'qtd_divergencias', 'tempo_espera', 'duracao_conferencia',
            'etiqueta_volume_em', 'etiqueta_bloqueio', 'etiqueta_marketplace', 'etiqueta_transportadora_antiga',
            'em_cotacao',  # cotação de frete: etiqueta segura até a transportadora mudar (2026-11-26)
            # Embarque do Senior (2026-11-24): preenchidos = a nota já está num embarque
            # (Embarcado, ou aviso "nota já embarcada" nas outras situações)
            'embarque_numero', 'embarque_placa', 'embarque_motorista', 'embarcado_em', 'status_anterior',
            # Devolução (2026-12-01): só no Separa; status_anterior = de onde veio
            'devolucao_em', 'devolucao_motivo', 'devolucao_por_username',
            # Conferido fora do Separa (2026-12-03): só no Separa; status_anterior = de onde veio
            'conferido_fora_em', 'conferido_fora_motivo', 'conferido_fora_por_username',
        ]

    def get_separado_por_nome(self, obj):
        return _nome_separado_por(obj)

    @staticmethod
    def _sem_consulta_antes_de_conferir(obj):
        # A etiqueta do marketplace só importa para a lista depois da conferência (botão Etiqueta).
        # Antes disso, a linha já fica marcada como "sem" e não gasta a consulta — as notas do
        # e-commerce que esperam na fila são muitas.
        if obj.status not in (Pedido.Status.CONFERIDO, Pedido.Status.EMBARCADO) and not hasattr(obj, '_etiqueta_marketplace'):
            obj._etiqueta_marketplace = None

    def get_etiqueta_marketplace(self, obj):
        # a etiqueta que este documento imprime é a do marketplace (sem página do navegador,
        # sem "só alguns volumes") — 2026-12-23
        from apps.impressao.services import etiqueta_marketplace
        self._sem_consulta_antes_de_conferir(obj)
        return etiqueta_marketplace(obj) is not None

    def get_etiqueta_bloqueio(self, obj):
        self._sem_consulta_antes_de_conferir(obj)
        from apps.impressao.services import etiqueta_exige_nf, etiqueta_exige_volumes, motivo_bloqueio
        ctx = self.context  # dict compartilhado pela lista: lê a Configuracao uma vez
        if '_etiqueta_exige_nf' not in ctx:
            ctx['_etiqueta_exige_nf'] = etiqueta_exige_nf()
            ctx['_etiqueta_exige_volumes'] = etiqueta_exige_volumes()
        return motivo_bloqueio(obj, exige_nf=ctx['_etiqueta_exige_nf'], exige_volumes=ctx['_etiqueta_exige_volumes'])

    def get_etiqueta_transportadora_antiga(self, obj):
        alterada = getattr(obj, 'transportadora_alterada_em', None)
        impressa = getattr(obj, 'etiqueta_volume_em', None)
        return bool(alterada and impressa and alterada > impressa)

    def get_nfs_documento(self, obj):
        if obj.tipo != Pedido.Tipo.PEDIDO:
            return []
        ctx = self.context  # uma consulta para a página inteira, não uma por linha
        if '_nfs_documento' not in ctx:
            pagina = getattr(self.parent, 'instance', None) or [obj]
            numeros = [p.numero_externo for p in pagina if p.tipo == Pedido.Tipo.PEDIDO]
            empresas = {p.empresa_id for p in pagina if p.tipo == Pedido.Tipo.PEDIDO}
            mapa: dict[tuple, list[tuple[str, str]]] = {}
            # a numeração é por empresa (2026-12-17): só notas da empresa do próprio pedido
            nfs = (Pedido.objects.filter(tipo=Pedido.Tipo.NOTA_FISCAL, pedidos_origem__has_any_keys=numeros,
                                         empresa_id__in=empresas)
                   .exclude(status=Pedido.Status.CANCELADO)
                   .order_by('numero_externo').values_list('empresa_id', 'codfil', 'numero_externo', 'pedidos_origem'))
            for empresa_id, codfil, numero, origens in nfs:
                for n in origens:
                    mapa.setdefault((empresa_id, n), []).append((codfil, numero))
            ctx['_nfs_documento'] = mapa
        # numeração é por filial; pedido legado (antes de codfil existir) aceita qualquer uma
        return [nf for codfil, nf in ctx['_nfs_documento'].get((obj.empresa_id, obj.numero_externo), [])
                if not obj.codfil or codfil == obj.codfil]

    def get_tempo_espera(self, obj):
        if not obj.criado_em:
            return ''
        delta = timesince(obj.criado_em, now=timezone.now())
        return f'há {delta.split(", ")[0]}'

    def get_duracao_conferencia(self, obj):
        return _formatar_duracao(obj.conferencia_iniciada_em, obj.conferido_em)


class PedidoSerializer(serializers.ModelSerializer):
    itens = PedidoItemSerializer(many=True, read_only=True)
    volumes = VolumeSerializer(many=True, read_only=True)
    marketplace_nome = serializers.CharField(source='marketplace.nome', read_only=True)
    conferente_username = serializers.CharField(source='conferente.username', read_only=True)
    separado_por_nome = serializers.SerializerMethodField()
    sequencia_numero = serializers.IntegerField(source='sequencia.numero', read_only=True)
    qtd_divergencias = serializers.SerializerMethodField()
    percent_conferido = serializers.SerializerMethodField()
    qtd_itens = serializers.SerializerMethodField()
    tempo_espera = serializers.SerializerMethodField()
    duracao_conferencia = serializers.SerializerMethodField()
    tipo_label = serializers.CharField(source='get_tipo_display', read_only=True)
    frete_label = serializers.CharField(read_only=True)
    etiqueta_volume_em = serializers.SerializerMethodField()

    class Meta:
        model = Pedido
        fields = [
            'id', 'empresa', 'tipo', 'tipo_label', 'numero_externo', 'codfil', 'codsnf',
            'marketplace', 'marketplace_nome',
            'cliente', 'status', 'criado_em', 'frete', 'frete_label', 'codtra', 'transportadora',
            'nf_codfil', 'nf_codsnf', 'nf_numero', 'nf_vinculada_em', 'pedidos_origem',
            'conferencia_iniciada_em', 'conferido_em', 'faturado_em',
            'endereco_fisico', 'ordem_pilha',
            'selecionado_em', 'atribuido_em', 'conferente', 'conferente_username',
            'sequencia', 'sequencia_numero',
            'separado_por', 'separado_por_nome', 'separador_nao_identificado',
            'percent_conferido', 'qtd_itens', 'qtd_divergencias',
            'tempo_espera', 'duracao_conferencia', 'etiqueta_volume_em',
            'embarque_numero', 'embarque_placa', 'embarque_motorista', 'embarcado_em', 'status_anterior',
            'itens', 'volumes',
        ]
        # a empresa do documento não se troca pela API (2026-12-17)
        read_only_fields = ['empresa']

    def validate(self, attrs):
        # Rota genérica herdada do fluxo antigo (as telas atuais não gravam por ela): sequência e
        # conferente têm que ser da empresa do documento (2026-12-17).
        from apps.core.empresas import usuario_tem_empresa
        # Nota do e-commerce esperando a etiqueta do marketplace (2026-12-23): por esta rota
        # ninguém troca a situação nem põe conferente — só a liberação solta a nota.
        if getattr(self.instance, 'aguardando_etiqueta', False) and (
                'status' in attrs or attrs.get('conferente') is not None):
            raise serializers.ValidationError(
                {'status': 'aguardando a etiqueta do marketplace — ainda não pode ser conferida'})
        empresa_id = getattr(self.instance, 'empresa_id', None)
        if empresa_id is not None:
            sequencia, conferente = attrs.get('sequencia'), attrs.get('conferente')
            if sequencia is not None and sequencia.empresa_id != empresa_id:
                raise serializers.ValidationError({'sequencia': 'sequência de outra empresa'})
            if conferente is not None and not usuario_tem_empresa(conferente, empresa_id):
                raise serializers.ValidationError({'conferente': 'conferente não liberado para a empresa do documento'})
        return attrs

    def get_separado_por_nome(self, obj):
        return _nome_separado_por(obj)

    def get_etiqueta_volume_em(self, obj):
        return (
            obj.impressoes_etiqueta.filter(status='ok')
            .order_by('-criado_em').values_list('criado_em', flat=True).first()
        )

    def get_qtd_divergencias(self, obj):
        return DivergenciaBarra.objects.filter(pedido_item__pedido=obj).count()

    def get_percent_conferido(self, obj):
        itens = obj.itens.all()
        total = sum(i.qtd_pedida for i in itens)
        if not total:
            return 0
        return round(sum(i.qtd_separada for i in itens) / total * 100, 1)

    def get_qtd_itens(self, obj):
        return obj.itens.count()

    def get_tempo_espera(self, obj):
        if not obj.criado_em:
            return ''
        delta = timesince(obj.criado_em, now=timezone.now())
        return f'há {delta.split(", ")[0]}'

    def get_duracao_conferencia(self, obj):
        return _formatar_duracao(obj.conferencia_iniciada_em, obj.conferido_em)
