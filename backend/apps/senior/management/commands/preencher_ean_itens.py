"""Preenche o código de barras dos itens que estão sem ele.

Até 2026-11-05 o sync gravava só o CODBAR da derivação, e derivações como G1/G2/G60 têm
CODBAR = 0 — o item ficava sem EAN e bipar o produto não achava. Desde 2026-12-04 o beat
`preencher_eans_vazios` faz o mesmo sozinho para documentos em andamento (produto que ganha
barra no Senior depois de importado); este comando continua para rodar na mão:

    python manage.py preencher_ean_itens            # documentos em andamento
    python manage.py preencher_ean_itens --todos    # inclusive Conferidos/antigos
"""
from django.core.management.base import BaseCommand

from apps.senior import ean


class Command(BaseCommand):
    help = 'Preenche PedidoItem.ean vazio com CODBAR → CODGTN → CODBAR do tamanho base (E075DER)'

    def add_arguments(self, parser):
        parser.add_argument('--todos', action='store_true', help='inclui documentos concluídos')

    def handle(self, *args, todos=False, **opts):
        itens = ean.itens_sem_codigo()
        if not todos:
            itens = itens.filter(pedido__status__in=ean.em_andamento())
        r = ean.preencher_vazios(itens)
        self.stdout.write(f"{r['itens']} itens sem código em {r['produtos']} produtos")
        if r.get('falha_oracle'):
            self.stdout.write(self.style.ERROR('Oracle não respondeu — nada foi alterado'))
            return
        self.stdout.write(self.style.SUCCESS(f"{r['atualizados']} itens atualizados"))
