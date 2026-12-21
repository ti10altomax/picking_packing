"""Beat da Shopee (2026-12-21): mantém vivos os tokens da loja autorizada.

O token de acesso vale 4 horas. A cada 10 minutos a tarefa olha a loja e, quando falta
1 hora ou menos, troca o token de renovação por um par novo (`servicos.renovar`). Sem
loja autorizada não há o que fazer (o deploy vem antes da primeira autorização).

Só roda com `SHOPEE_RENOVAR_TOKENS` ligado — desligado por padrão, só a produção liga
(ver o comentário no settings). Recusa da Shopee, falta de rede ou token de renovação
vencido fazem a execução aparecer com erro em Admin → Saúde; o motivo fica na loja
(Django Admin → Shopee).
"""
from celery import shared_task

from apps.core.tarefas import registrar_execucao


@shared_task
@registrar_execucao(erro_se=lambda r: isinstance(r, dict) and bool(r.get('falhas')))
def renovar_tokens_shopee():
    from . import servicos
    return servicos.renovar_todas()
