from django.contrib import admin

from .models import EmbarqueLeitura, EmbarqueNota, EmbarqueSepara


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
