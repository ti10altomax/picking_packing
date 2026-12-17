"""manage.py backup_drive — backup do banco para o Google Drive (ver apps/core/backup.py).

    python manage.py backup_drive                      # manual: dump + Drive (erro no Drive = falha)
    python manage.py backup_drive --origem deploy --drive-opcional   # o que o Ansible roda
    python manage.py backup_drive --sem-drive          # só a cópia local
"""
import json

from django.core.management.base import BaseCommand, CommandError

from apps.core import backup


class Command(BaseCommand):
    help = 'Backup do banco do Separa: cópia local + envio ao Google Drive (30 dias).'

    def add_arguments(self, parser):
        parser.add_argument('--origem', choices=backup.ORIGENS, default='manual',
                            help='entra no nome do arquivo (separa_<origem>_<data>.dump)')
        parser.add_argument('--drive-opcional', action='store_true',
                            help='falha no Drive só avisa (a cópia local fica); usado no deploy')
        parser.add_argument('--sem-drive', action='store_true', help='só a cópia local')

    def handle(self, *args, **opts):
        try:
            res = backup.executar(
                origem=opts['origem'],
                drive=not opts['sem_drive'],
                drive_obrigatorio=not opts['drive_opcional'],
            )
        except backup.BackupErro as exc:
            raise CommandError(f'BACKUP FALHOU: {exc}') from exc
        if res.get('drive_erro'):
            self.stderr.write(self.style.WARNING(
                f'ATENÇÃO: cópia local feita ({res["arquivo"]}), mas NÃO foi para o Drive: '
                f'{res["drive_erro"]}'))
        else:
            destino = 'Drive + local' if 'drive_id' in res else 'só local'
            self.stdout.write(self.style.SUCCESS(
                f'Backup OK ({destino}): {res["arquivo"]} · {res["tamanho_mb"]} MB · {res["segundos"]} s'))
        self.stdout.write(json.dumps(res, ensure_ascii=False))
