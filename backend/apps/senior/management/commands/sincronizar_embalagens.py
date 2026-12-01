"""Copia as embalagens do Senior agora (o beat roda a cada 30 min).

    python manage.py sincronizar_embalagens
"""
from django.core.management.base import BaseCommand

from apps.pedidos import embalagens


class Command(BaseCommand):
    help = 'Copia a E059EMB e a embalagem das derivações (E075DER.CODEMB) do Senior'

    def handle(self, *args, **opts):
        self.stdout.write(str(embalagens.sincronizar()))
