from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserCreationForm, UserChangeForm
from unfold.admin import ModelAdmin
from unfold.forms import (
    AdminPasswordChangeForm,
    UserChangeForm as UnfoldUserChangeForm,
    UserCreationForm as UnfoldUserCreationForm,
)
from unfold.contrib.filters.admin import ChoicesDropdownFilter
from unfold.decorators import display

from django import forms
from django.utils import timezone

from . import dois_fatores
from .models import Configuracao, Empresa, ErroCliente, ExecucaoTarefa, User


@admin.register(Empresa)
class EmpresaAdmin(ModelAdmin):
    """Empresas do Separa (2026-12-17). Cada documento é de uma; o usuário só enxerga as que
    estão liberadas para ele (campo "Empresas liberadas" do usuário). Não se apaga empresa
    com documento (PROTECT). Ao cadastrar a SEGUNDA empresa o filtro passa a valer: quem não
    tiver as duas liberadas deixa de ver os documentos da outra.

    Leitura do Senior (2026-12-18): empresa nova nasce com "Ler do Senior" desligado — nada dela
    entra no Separa. Para ligar é obrigatório dizer as filiais (a empresa 8 tem a filial 2, o
    Full, que não deve entrar).

    Regras (2026-12-18): "Etiqueta de volume" e "Carta de correção" dizem se a empresa usa cada
    uma no Separa. Empresa nova nasce com as duas desligadas (as que já existiam ficaram
    ligadas). Desligar vale em até 30 s para todos os processos."""
    list_display = ('codigo', 'nome', 'ativa', 'senior_ler', 'senior_filiais',
                    'etiqueta_volume', 'carta_correcao', 'entrada_marketplace', 'qtd_usuarios', 'criado_em')
    fieldsets = (
        (None, {'fields': ('codigo', 'nome', 'ativa')}),
        ('Leitura do Senior', {'fields': ('senior_ler', 'senior_filiais')}),
        ('Regras desta empresa no Separa', {'fields': ('etiqueta_volume', 'carta_correcao')}),
        ('Marketplace (e-commerce)', {'fields': ('entrada_marketplace', 'entrada_marketplace_desde')}),
        ('Datas', {'fields': ('criado_em',)}),
    )
    search_fields = ('nome',)
    readonly_fields = ('criado_em',)

    @display(description='Usuários liberados')
    def qtd_usuarios(self, obj):
        return obj.usuarios.count()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        from .empresas import esquecer_cache
        esquecer_cache()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        from .empresas import esquecer_cache
        esquecer_cache()


class ConfiguracaoForm(forms.ModelForm):
    """Só as chaves de sim/não que travariam alguém se digitadas errado são conferidas aqui."""

    class Meta:
        model = Configuracao
        fields = '__all__'

    def clean(self):
        dados = super().clean()
        C = Configuracao.Chave
        if dados.get('chave') in (C.DOIS_FATORES, C.MARKETPLACE_ENVIAR_NOTA, C.MARKETPLACE_ORGANIZAR_ENVIO,
                                  C.MARKETPLACE_BAIXAR_ETIQUETA):
            valor = (dados.get('valor') or '').strip().lower().replace('ã', 'a')
            if valor not in ('sim', 'nao'):
                raise forms.ValidationError({'valor': 'Escreva sim (ligado) ou nao (desligado).'})
            dados['valor'] = valor
        if dados.get('chave') == C.MARKETPLACE_ENVIO_HORAS:
            import re
            valor = (dados.get('valor') or '').strip().replace(' ', '')
            m = re.fullmatch(r'([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)', valor)
            if not m or (m.group(1), m.group(2)) >= (m.group(3), m.group(4)):
                raise forms.ValidationError({'valor': 'Use HH:MM-HH:MM, com o começo antes do fim (ex.: 07:00-15:00).'})
            dados['valor'] = valor
        if dados.get('chave') == C.MARKETPLACE_ENVIO_ESPERA_MIN:
            valor = (dados.get('valor') or '').strip()
            if not valor.isdigit() or int(valor) > 1440:
                raise forms.ValidationError({'valor': 'Use os minutos, de 0 a 1440 (ex.: 60).'})
            dados['valor'] = valor
        return dados


@admin.register(Configuracao)
class ConfiguracaoAdmin(ModelAdmin):
    """Valores válidos (DESIGN.md — Configurações do sistema):

    - liberacao_proxima_sequencia: ao_terminar_meus_pedidos | ao_concluir_sequencia_inteira
    - fechamento_sobra: supervisor_patio | conferente
    - cce_modo: desligado | gravar | gravar_e_transmitir (também em Gestão → Cartas de correção)
    - cce_tipger: 1 (gerar XML) | 2 (WS eDocs)
    - cce_texto: montado | livre (também em Gestão → Cartas de correção)
    - cce_perfis: supervisor_vendas,supervisor_patio (separar por vírgula; vazio = só admin;
      admin sempre pode). SÓ aqui, de propósito — não vai para Gestão → Cartas de correção.
    - marketplace_enviar_nota / marketplace_organizar_envio / marketplace_baixar_etiqueta: sim | nao
      (2026-12-23). Cada passo que o Separa faz sozinho no marketplace (hoje só a Shopee). Todos
      nascem desligados. ORGANIZAR O ENVIO (coleta ou postagem) NÃO TEM VOLTA (o prazo começa a correr).
      marketplace_envio_horas: HH:MM-HH:MM (segunda a sexta); marketplace_envio_espera_min: minutos
      depois do pagamento.
    - dois_fatores: sim | nao (2026-12-23). "sim" = admin e supervisores entram com a senha e o
      código de 6 dígitos do aplicativo autenticador do celular. Vale no próximo login de cada
      um (quem já está logado continua até o login vencer). Celular perdido: Usuários → marcar
      a pessoa → ação "Zerar os 2 fatores".
    """
    form = ConfiguracaoForm
    list_display = ('chave', 'valor', 'atualizado_em')
    readonly_fields = ('atualizado_em',)


@admin.register(ExecucaoTarefa)
class ExecucaoTarefaAdmin(ModelAdmin):
    """Heartbeat das tarefas Celery — só leitura (quem grava é o decorator)."""
    list_display = ('nome_curto', 'status_badge', 'iniciada_em', 'duracao_ms', 'worker', 'erro_curto')
    list_filter = (('status', ChoicesDropdownFilter), 'tarefa')
    list_filter_submit = True
    search_fields = ('tarefa', 'erro')
    readonly_fields = ('tarefa', 'status', 'iniciada_em', 'terminada_em', 'duracao_ms', 'worker', 'resultado', 'erro')
    date_hierarchy = 'iniciada_em'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @display(description='Tarefa', ordering='tarefa')
    def nome_curto(self, obj):
        return obj.tarefa.rsplit('.', 1)[-1]

    @display(description='Status', ordering='status', label={'OK': 'success', 'Erro': 'danger', 'Rodando': 'info'})
    def status_badge(self, obj):
        return obj.get_status_display()

    @display(description='Erro')
    def erro_curto(self, obj):
        return (obj.erro or '')[:80]


@admin.register(ErroCliente)
class ErroClienteAdmin(ModelAdmin):
    """Erros do web/coletor — só leitura (quem grava é o POST /api/erros-cliente/)."""
    list_display = ('criado_em', 'origem_badge', 'tela', 'mensagem_curta', 'versao', 'usuario')
    list_filter = (('origem', ChoicesDropdownFilter), 'versao')
    list_filter_submit = True
    search_fields = ('mensagem', 'tela', 'stack', 'usuario__username')
    readonly_fields = ('origem', 'tela', 'mensagem', 'stack', 'versao', 'dispositivo', 'usuario', 'extra', 'criado_em')
    date_hierarchy = 'criado_em'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @display(description='Origem', ordering='origem', label={'Web': 'info', 'Mobile': 'warning'})
    def origem_badge(self, obj):
        return obj.get_origem_display()

    @display(description='Mensagem')
    def mensagem_curta(self, obj):
        return obj.mensagem[:90]


@admin.register(User)
class CustomUserAdmin(BaseUserAdmin, ModelAdmin):
    """Mistura o UserAdmin nativo com o ModelAdmin do unfold pro visual ficar consistente."""

    # Forms estilizadas pelo unfold (inputs, password change, etc.)
    form = UnfoldUserChangeForm
    add_form = UnfoldUserCreationForm
    change_password_form = AdminPasswordChangeForm

    list_display = ('username', 'nome_completo', 'email', 'perfil_badge', 'empresas_lista', 'genero',
                    'dois_fatores_situacao', 'is_active', 'is_staff')
    actions = ['zerar_dois_fatores']
    # gênero direto na lista: é só a figura do cartão em Gestão → Agora, e são poucos conferentes
    list_editable = ('genero',)
    list_filter = (
        ('perfil', ChoicesDropdownFilter),
        ('genero', ChoicesDropdownFilter),
        'empresas', 'is_active', 'is_staff', 'is_superuser',
    )
    list_filter_submit = True
    search_fields = ('username', 'first_name', 'last_name', 'email')
    ordering = ('username',)
    filter_horizontal = ('groups', 'user_permissions', 'empresas')

    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Informações pessoais', {'fields': ('first_name', 'last_name', 'email')}),
        ('Perfil', {'fields': ('perfil', 'genero')}),
        # só enxerga os documentos das empresas liberadas (2026-12-17); vale também para o admin
        ('Empresas liberadas', {'fields': ('empresas',)}),
        ('Permissões', {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
            'classes': ('collapse',),
        }),
        ('Datas', {'fields': ('last_login', 'date_joined'), 'classes': ('collapse',)}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'password1', 'password2', 'first_name', 'last_name', 'email', 'perfil', 'genero'),
        }),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('empresas').select_related('dois_fatores')

    @display(description='2 fatores')
    def dois_fatores_situacao(self, obj):
        """Só a situação do aplicativo autenticador — o segredo nunca aparece aqui."""
        registro = getattr(obj, 'dois_fatores', None)
        if registro is None:
            return '—'
        if registro.bloqueado_ate and registro.bloqueado_ate > timezone.now():
            return f'Bloqueado até {timezone.localtime(registro.bloqueado_ate):%H:%M}'
        if not registro.confirmado_em:
            return 'Aguardando o 1º código'
        return f'Cadastrado em {timezone.localtime(registro.confirmado_em):%d/%m/%Y}'

    @admin.action(description='Zerar os 2 fatores (celular novo ou perdido)')
    def zerar_dois_fatores(self, request, queryset):
        n = dois_fatores.zerar(queryset)
        self.message_user(
            request,
            f'{n} cadastro(s) de aplicativo autenticador apagado(s). No próximo login a pessoa lê um QR Code novo.'
            if n else 'Nenhum dos usuários marcados tinha aplicativo cadastrado.',
        )

    @display(description='Empresas')
    def empresas_lista(self, obj):
        return ', '.join(e.nome for e in obj.empresas.all()) or '—'

    def save_related(self, request, form, formsets, change):
        """Usuário novo nasce liberado para a empresa quando só existe uma — ninguém precisa
        lembrar do campo enquanto o Separa tem uma empresa só. Com mais de uma, escolhe-se."""
        super().save_related(request, form, formsets, change)
        if not change and not form.instance.empresas.exists():
            empresas = list(Empresa.objects.all()[:2])
            if len(empresas) == 1:
                form.instance.empresas.add(empresas[0])

    @display(description="Nome", ordering='first_name')
    def nome_completo(self, obj):
        nome = f"{obj.first_name} {obj.last_name}".strip()
        return nome or "—"

    @display(
        description="Perfil",
        label={
            "Conferente":           "info",
            "Supervisor de Vendas": "warning",
            "Supervisor de Pátio":  "warning",
            "Admin":                "primary",
            "Etiquetador":          "secondary",
        },
    )
    def perfil_badge(self, obj):
        return obj.get_perfil_display()
