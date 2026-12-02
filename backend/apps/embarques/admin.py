from django.contrib import admin

from .models import DocaLeitura, EmbarqueLeitura, EmbarqueNota, EmbarqueSepara, Veiculo


class NotaInline(admin.TabularInline):
    model = EmbarqueNota
    extra = 0
    raw_id_fields = ('pedido', 'incluida_por')


@admin.register(EmbarqueSepara)
class EmbarqueSeparaAdmin(admin.ModelAdmin):
    list_display = ('numero', 'transportadora', 'placa', 'status', 'criado_em', 'fechado_em')
    list_filter = ('status',)
    search_fields = ('numero', 'transportadora', 'placa', 'motorista')
    inlines = [NotaInline]


@admin.register(EmbarqueLeitura)
class EmbarqueLeituraAdmin(admin.ModelAdmin):
    list_display = ('embarque', 'nota', 'origem', 'volume', 'lido_em', 'lido_por')
    list_filter = ('origem',)
    raw_id_fields = ('embarque', 'nota', 'volume', 'lido_por')


@admin.register(DocaLeitura)
class DocaLeituraAdmin(admin.ModelAdmin):
    list_display = ('pedido', 'volume', 'origem', 'lido_em', 'lido_por')
    list_filter = ('origem',)
    raw_id_fields = ('pedido', 'volume', 'lido_por')


@admin.register(Veiculo)
class VeiculoAdmin(admin.ModelAdmin):
    list_display = ('placa', 'descricao', 'comprimento_cm', 'largura_cm', 'altura_cm', 'peso_max_kg', 'atualizado_em')
    search_fields = ('placa', 'descricao')
