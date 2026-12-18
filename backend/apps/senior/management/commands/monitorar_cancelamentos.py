from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        'Roda a checagem de cancelamento no Senior (sitPed=5 / nota com sitNfv=3 e sitDoe=9) uma vez, '
        'síncrona. Com --completa inclui os Pendentes fora da janela do sync — '
        'usar após o deploy para limpar o acumulado. Com --tardios roda a passada das notas '
        'já embarcadas (últimos --dias dias); --simular só mostra quem seria cancelado.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--completa', action='store_true', help='inclui Pendentes fora da janela')
        parser.add_argument('--tardios', action='store_true', help='notas já embarcadas canceladas no Senior')
        parser.add_argument('--dias', type=int, default=None, help='com --tardios: quantos dias para trás (padrão 30)')
        parser.add_argument('--simular', action='store_true', help='com --tardios: não grava nada')

    def handle(self, *args, **options):
        from apps.senior.tasks import (
            cancelamentos_tardios, monitorar_cancelamentos, monitorar_cancelamentos_tardios,
        )

        if not options['tardios']:
            resultado = monitorar_cancelamentos(passada_completa=options['completa'])
        elif options['simular']:
            achado = cancelamentos_tardios(options['dias'])
            if achado is None:
                resultado = {'erro': 'falha_oracle'}
            else:
                verificados, lista = achado
                for pedido, payload in lista:
                    self.stdout.write(f'  {pedido.tipo} {pedido.numero_externo} ({pedido.status}) {payload}')
                resultado = {'verificados': verificados, 'seriam_cancelados': len(lista)}
        else:
            resultado = monitorar_cancelamentos_tardios(dias=options['dias'])
        self.stdout.write(self.style.SUCCESS(str(resultado)))
