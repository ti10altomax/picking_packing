from django.contrib import admin
from django.utils import timezone
from unfold.admin import ModelAdmin

from .models import LojaShopee


@admin.register(LojaShopee)
class LojaShopeeAdmin(ModelAdmin):
    """Só consulta: a linha nasce pela rota de retorno, quando a loja autoriza, e a tarefa
    `renovar_tokens_shopee` mantém os tokens. Os tokens nunca aparecem aqui. Apagar a linha
    NÃO cancela a autorização na Shopee — só faz o Separa esquecer os tokens."""
    list_display = ('shop_id', 'situacao', 'autorizada_em', 'renovada_em', 'access_expira_em', 'renovacao_vale_ate')
    fields = ('shop_id', 'situacao', 'autorizada_em', 'renovada_em', 'access_expira_em', 'renovacao_vale_ate',
              'ultimo_erro', 'ultimo_erro_em', 'tentar_de_novo_em', 'atualizado_em')
    readonly_fields = fields

    @admin.display(description='token de renovação vale até')
    def renovacao_vale_ate(self, obj):
        return obj.refresh_expira_em

    @admin.display(description='situação')
    def situacao(self, obj):
        agora = timezone.now()
        if agora >= obj.refresh_expira_em:
            return 'Vencida — a loja precisa autorizar de novo'
        if obj.ultimo_erro:
            return 'Renovação falhando' + (' (token de acesso vencido)' if agora >= obj.access_expira_em else '')
        if agora >= obj.access_expira_em:
            return 'Token de acesso vencido — a renovação não está rodando?'
        return 'Em dia'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
