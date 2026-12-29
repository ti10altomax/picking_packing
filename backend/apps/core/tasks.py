"""Tarefas do Celery do app core."""
from celery import shared_task
from django.conf import settings

from . import backup
from .tarefas import registrar_execucao


@shared_task
@registrar_execucao()
def backup_diario():
    """Backup diário do banco para o Google Drive (2026-12-17) e, se configurado, para o
    Backblaze B2 (2026-12-29) — ver apps/core/backup.py.

    Erro no dump ou no envio a qualquer um dos destinos levanta exceção: aparece em
    Admin → Saúde na hora (a cópia local é feita antes dos envios e fica mesmo com os
    destinos fora; os dois envios são tentados, um não depende do outro)."""
    if not settings.BACKUP_ATIVO:
        return {'pulado': 'BACKUP_ATIVO desligado'}
    return backup.executar(origem='diario', drive=True, envio_obrigatorio=True)
