"""Beat do marketplace (2026-12-23): anda as notas do e-commerce que esperam a etiqueta.

A cada 2 minutos: completa a entrada das notas que o sync deixou pela metade e, com
`MARKETPLACE_ACOES` ligado (só a produção liga), olha no marketplace o pedido de cada nota
que espera e anda um passo (`apps/marketplace/fluxo.py`). Marketplace fora do ar, loja sem
autorização ou erro inesperado fazem a execução aparecer com erro em Admin → Saúde; nota
parada por motivo dela (pedido cancelado, recusa…) aparece na tela da sequência, não aqui.
"""
from celery import shared_task

from apps.core.tarefas import registrar_execucao


@shared_task
@registrar_execucao(erro_se=lambda r: isinstance(r, dict) and bool(r.get('falhas')))
def avancar_envios():
    from . import fluxo
    return fluxo.avancar_todos()
