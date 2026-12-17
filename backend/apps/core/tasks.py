"""Tarefas do Celery do app core."""
from celery import shared_task
from django.conf import settings

from . import backup
from .tarefas import registrar_execucao


@shared_task
@registrar_execucao()
def backup_diario():
    """Backup diário do banco para o Google Drive (2026-12-17) — ver apps/core/backup.py.

    Erro no dump ou no envio ao Drive levanta exceção: aparece em Admin → Saúde na hora
    (a cópia local é feita antes do envio e fica mesmo com o Drive fora)."""
    if not settings.BACKUP_ATIVO:
        return {'pulado': 'BACKUP_ATIVO desligado'}
    return backup.executar(origem='diario', drive=True, drive_obrigatorio=True)
