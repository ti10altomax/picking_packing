from django.contrib import admin, messages
from django.db import transaction
from unfold.admin import ModelAdmin

from apps.pedidos.models import PedidoLog

from .models import EnvioMarketplace


@admin.register(EnvioMarketplace)
class EnvioMarketplaceAdmin(ModelAdmin):
    """Só consulta: uma linha por nota do e-commerce, com o andamento no marketplace (de qual
    é, o pedido lá, a etapa, o motivo quando está parada e o último erro). A linha nasce na
    importação da nota e anda pela tarefa `avancar_envios`. A etiqueta guardada não aparece
    aqui."""
    list_display = ('pedido', 'canal', 'numero_pedido', 'etapa', 'parada', 'situacao_la',
                    'rastreio', 'tem_etiqueta', 'liberada_em', 'ultimo_erro_em')
    list_filter = ('canal', 'etapa', 'parada')
    search_fields = ('numero_pedido', 'pedido__numero_externo', 'rastreio')
    fields = ('pedido', 'canal', 'canal_confirmado', 'numero_pedido', 'etapa', 'parada', 'detalhe',
              'situacao_la', 'consultado_em', 'pago_em',
              'nota_informada_em', 'nota_por', 'envio_organizado_em', 'envio_por', 'rastreio',
              'tem_etiqueta', 'etiqueta_formato', 'etiqueta_baixada_em', 'liberada_em',
              'tentativas', 'ultimo_erro', 'ultimo_erro_em', 'proxima_tentativa_em',
              'criado_em', 'atualizado_em')
    readonly_fields = fields
    list_select_related = ('pedido',)
    actions = ['tentar_de_novo']

    @admin.action(description='Tentar de novo (tira a parada; a tarefa volta a olhar o pedido)')
    def tentar_de_novo(self, request, queryset):
        """Para nota parada por recusa, XML ou outra nota: zera a parada e as tentativas. A
        tarefa olha o pedido no marketplace de novo e decide o passo — nada é reenviado daqui.
        Não solta a nota: ela continua aguardando a etiqueta."""
        P = EnvioMarketplace.Parada
        retomaveis = (P.RECUSADO, P.SEM_XML, P.OUTRA_NOTA, P.NAO_ENCONTRADO, P.CANCELADO, P.ENVIADO_FORA)
        feitas = 0
        with transaction.atomic():
            for envio in queryset.select_for_update().filter(parada__in=retomaveis, liberada_em__isnull=True):
                PedidoLog.objects.create(
                    pedido_id=envio.pedido_id, usuario=request.user, acao='marketplace_retomada',
                    payload={'canal': envio.canal, 'pedido_marketplace': envio.numero_pedido,
                             'parada': envio.parada, 'detalhe': envio.detalhe})
                envio.parada = ''
                envio.detalhe = 'Vai ser olhado de novo na próxima passada'
                envio.tentativas = 0
                envio.proxima_tentativa_em = None
                envio.etiqueta_tarefa = ''
                # o que o Separa "já fez" deixa de valer como espera: vale o que o marketplace mostrar
                if envio.nota_por == 'separa' and not envio.envio_organizado_em:
                    envio.nota_informada_em, envio.nota_por = None, ''
                if envio.envio_por == 'separa' and not envio.rastreio:
                    envio.envio_organizado_em, envio.envio_por = None, ''
                envio.save()
                feitas += 1
        self.message_user(request, f'{feitas} envio(s) voltam a ser olhados na próxima passada.',
                          messages.SUCCESS if feitas else messages.WARNING)

    @admin.display(description='etiqueta guardada', boolean=True)
    def tem_etiqueta(self, obj):
        return bool(obj.etiqueta_baixada_em)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
