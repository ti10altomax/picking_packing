"""Mostra a situação dos tokens da Shopee e roda uma passada da renovação agora
(o beat roda a cada 10 min).

    python manage.py renovar_tokens_shopee             # renova só se estiver na hora
    python manage.py renovar_tokens_shopee --forcar    # renova agora mesmo
    python manage.py renovar_tokens_shopee --situacao  # só mostra, não chama a Shopee

Respeita o interruptor SHOPEE_RENOVAR_TOKENS: desligado (dev), não chama a Shopee.
Nunca mostra os tokens.
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.shopee import cliente, servicos
from apps.shopee.models import LojaShopee


class Command(BaseCommand):
    help = 'Situação e renovação dos tokens da loja na Shopee'

    def add_arguments(self, parser):
        parser.add_argument('--forcar', action='store_true', help='renova mesmo que o token de acesso ainda esteja em dia')
        parser.add_argument('--situacao', action='store_true', help='só mostra a situação; não chama a Shopee')

    def handle(self, *args, **opts):
        def quando(dt):
            return timezone.localtime(dt).strftime('%d/%m/%Y %H:%M') if dt else '—'

        self.stdout.write(f'Aplicativo configurado: {"sim" if cliente.configurada() else "NÃO"} · '
                          f'renovação automática: {"ligada" if servicos.renovacao_ligada() else "DESLIGADA"}')
        lojas = list(LojaShopee.objects.order_by('pk'))
        if not lojas:
            self.stdout.write('Nenhuma loja autorizada ainda.')
        for l in lojas:
            self.stdout.write(
                f'Loja {l.shop_id}: autorizada em {quando(l.autorizada_em)} · renovada em {quando(l.renovada_em)} · '
                f'acesso vale até {quando(l.access_expira_em)} · renovação vale até {quando(l.refresh_expira_em)}'
                + (f' · ÚLTIMO ERRO ({quando(l.ultimo_erro_em)}): {l.ultimo_erro}' if l.ultimo_erro else ''))
        if opts['situacao'] or not lojas:
            return
        if not servicos.renovacao_ligada():
            self.stdout.write('Renovação desligada neste ambiente (SHOPEE_RENOVAR_TOKENS) — nada foi chamado.')
            return
        self.stdout.write(str(servicos.renovar_todas(forcar=opts['forcar'])))
