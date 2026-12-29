"""manage.py backup_drive — backup do banco: cópia local + Google Drive + Backblaze B2, este
só quando configurado (ver apps/core/backup.py). O nome do comando ficou o de quando só
existia o Drive: é ele que o playbook do deploy chama.

    python manage.py backup_drive                      # manual: dump + envios (erro em um envio = falha)
    python manage.py backup_drive --origem deploy --drive-opcional   # o que o Ansible roda
    python manage.py backup_drive --sem-drive          # não envia ao Drive
    python manage.py backup_drive --sem-b2             # não envia ao Backblaze
    python manage.py backup_drive --sem-drive --sem-b2 # só a cópia local
"""
import json

from django.core.management.base import BaseCommand, CommandError

from apps.core import backup


class Command(BaseCommand):
    help = ('Backup do banco do Separa: cópia local + envio ao Google Drive (30 dias) e, '
            'se configurado, ao Backblaze B2.')

    def add_arguments(self, parser):
        parser.add_argument('--origem', choices=backup.ORIGENS, default='manual',
                            help='entra no nome do arquivo (separa_<origem>_<data>.dump)')
        parser.add_argument('--drive-opcional', '--envio-opcional', action='store_true',
                            dest='envio_opcional',
                            help='falha num envio (Drive ou Backblaze) só avisa — a cópia local '
                                 'fica; usado no deploy')
        parser.add_argument('--sem-drive', action='store_true', help='não envia ao Google Drive')
        parser.add_argument('--sem-b2', action='store_true', help='não envia ao Backblaze B2')

    def handle(self, *args, **opts):
        try:
            res = backup.executar(
                origem=opts['origem'],
                drive=not opts['sem_drive'],
                b2=not opts['sem_b2'],
                envio_obrigatorio=not opts['envio_opcional'],
            )
        except backup.BackupErro as exc:
            raise CommandError(f'BACKUP FALHOU: {exc}') from exc
        for chave, destino in (('drive_erro', 'o Drive'), ('b2_erro', 'o Backblaze')):
            if res.get(chave):
                self.stderr.write(self.style.WARNING(
                    f'ATENÇÃO: cópia local feita ({res["arquivo"]}), mas NÃO foi para {destino}: '
                    f'{res[chave]}'))
        destinos = [nome for chave, nome in (('drive_id', 'Drive'), ('b2_id', 'Backblaze'))
                    if chave in res]
        onde = ' + '.join(destinos + ['local']) if destinos else 'só local'
        self.stdout.write(self.style.SUCCESS(
            f'Backup OK ({onde}): {res["arquivo"]} · {res["tamanho_mb"]} MB · {res["segundos"]} s'))
        if 'deleteFiles' in (res.get('b2_capacidades') or []):
            self.stderr.write(self.style.WARNING(
                'ATENÇÃO: a chave do Backblaze também pode APAGAR arquivos do bucket '
                '(deleteFiles). Para o backup basta uma chave que só grava.'))
        self.stdout.write(json.dumps(res, ensure_ascii=False))
