"""Anda UMA nota do e-commerce no marketplace, um passo de cada vez (2026-12-23).

É o caminho da primeira vez de cada passo num pedido de verdade — e de qualquer teste numa
nota só. As chaves de Django Admin → Configurações valem para TODAS as notas que esperam;
este comando ignora essas chaves e liga só o passo pedido, só para a nota informada.

    manage.py marketplace_passo 10608                    # só olha e mostra (não mexe em nada)
    manage.py marketplace_passo 10608 --passo nota       # informa a nota (envia o XML)
    manage.py marketplace_passo 10608 --passo envio      # organiza o envio (coleta ou postagem) — NÃO TEM VOLTA
    manage.py marketplace_passo 10608 --passo etiqueta   # rastreio + etiqueta; libera a nota

Cada execução faz no máximo um passo que mexe no pedido. Só roda em ambiente com
MARKETPLACE_ACOES ligado. Nunca mostra token, XML nem o conteúdo da etiqueta.
"""
from datetime import time, timedelta
from importlib import import_module
from types import SimpleNamespace

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.marketplace import fluxo, servicos
from apps.marketplace.erros import CanalForaDoAr, CanalNaoConfigurado, CanalRecusou
from apps.marketplace.models import EnvioMarketplace

PASSOS = ('nota', 'envio', 'etiqueta')


class Command(BaseCommand):
    help = 'Anda uma nota do e-commerce no marketplace, um passo por vez (sem --passo, só olha).'

    def add_arguments(self, parser):
        parser.add_argument('nota', help='Número da nota fiscal no Separa')
        parser.add_argument('--passo', choices=PASSOS, help='O único passo que pode ser feito nesta execução')
        parser.add_argument('--empresa', type=int, help='Código da empresa no Senior (se o número existir em mais de uma)')

    def handle(self, *args, **opcoes):
        if not settings.MARKETPLACE_ACOES:
            raise CommandError('MARKETPLACE_ACOES está desligado neste ambiente: nada aqui fala com marketplace.')
        envios = EnvioMarketplace.objects.select_related('pedido', 'pedido__empresa').filter(
            pedido__numero_externo=str(opcoes['nota']), pedido__tipo='nota_fiscal')
        if opcoes.get('empresa'):
            envios = envios.filter(pedido__empresa__codigo=opcoes['empresa'])
        envios = list(envios)
        if not envios:
            raise CommandError('Nenhuma nota do e-commerce com esse número no Separa.')
        if len(envios) > 1:
            raise CommandError('Esse número existe em mais de uma empresa ou série: informe --empresa.')
        envio = envios[0]
        pedido = envio.pedido
        self._mostrar('Antes', envio, pedido)
        if envio.canal not in servicos.INTEGRACOES or not envio.numero_pedido:
            raise CommandError('O Separa não fala com o marketplace desta nota (ou ela não tem o número do pedido).')
        modulo = import_module(servicos.INTEGRACOES[envio.canal])
        try:
            sit = modulo.consultar([envio.numero_pedido]).get(envio.numero_pedido)
        except CanalNaoConfigurado:
            raise CommandError('Marketplace não configurado ou loja sem autorização.')
        except (CanalForaDoAr, CanalRecusou) as exc:
            raise CommandError(f'A consulta do pedido falhou: {exc}')
        if sit is None:
            self.stdout.write('  no marketplace: pedido NÃO ENCONTRADO')
        else:
            self.stdout.write(f"  no marketplace: {sit.get('situacao')} → fase {sit.get('fase')}"
                              f" · nota no pedido: {'sim' if sit.get('nota_informada') else 'não'}"
                              f" · {sit.get('detalhe') or ''}")
        # pedido que ainda espera o envio: o que o marketplace pede e o que o Separa mandaria (só leitura)
        previa = getattr(modulo, 'previa_envio', None)
        if previa and sit is not None and sit.get('fase') == fluxo.PRONTO_PARA_ENVIO:
            try:
                self.stdout.write(f'  para organizar o envio: {previa(envio.numero_pedido)}')
            except (CanalForaDoAr, CanalRecusou) as exc:
                self.stdout.write(f'  para organizar o envio: a consulta falhou ({exc})')
        passo = opcoes.get('passo')
        if not passo:
            self.stdout.write('Sem --passo: só olhei, nada foi alterado.')
            return
        if not pedido.aguardando_etiqueta:
            raise CommandError('Esta nota não está aguardando etiqueta: não há passo a fazer.')
        cfg = SimpleNamespace(enviar_nota=passo == 'nota', organizar_envio=passo == 'envio',
                              baixar_etiqueta=passo == 'etiqueta',
                              faixa=(time(0, 0), time(23, 59, 59)), espera=timedelta(0))
        try:
            resultado = fluxo.avancar_um(envio.id, sit, modulo, cfg, mesmo_parada=True)
        except CanalNaoConfigurado:
            raise CommandError('Marketplace não configurado ou loja sem autorização.')
        envio.refresh_from_db()
        pedido.refresh_from_db()
        self.stdout.write(self.style.SUCCESS(f'Resultado: {resultado}'))
        self._mostrar('Depois', envio, pedido)

    def _mostrar(self, titulo, envio, pedido):
        self.stdout.write(
            f'{titulo}: NF {pedido.numero_externo} ({pedido.get_status_display()}'
            f"{', aguardando etiqueta' if pedido.aguardando_etiqueta else ''})"
            f' · {envio.get_canal_display()} pedido {envio.numero_pedido or "—"}'
            f' · etapa: {envio.get_etapa_display()}'
            f"{' · PARADA: ' + envio.get_parada_display() if envio.parada else ''}"
            f"{' · ' + envio.detalhe if envio.detalhe else ''}"
            f"{' · rastreio ' + envio.rastreio if envio.rastreio else ''}"
            f"{' · etiqueta guardada (' + envio.etiqueta_formato + ')' if envio.etiqueta_baixada_em else ''}")
        if envio.etiqueta_baixada_em and envio.etiqueta:
            # o que veio no arquivo (nunca o conteúdo: a etiqueta tem os dados do comprador)
            from apps.marketplace import etiqueta as etiqueta_mkt
            arquivo = bytes(envio.etiqueta)
            for m in etiqueta_mkt.descrever(arquivo):
                self.stdout.write(f"    no arquivo da etiqueta: {m['nome']} · {m['bytes']} bytes · {m['tipo']}")
            try:
                _, qtd = etiqueta_mkt.extrair_zpl(arquivo)
                self.stdout.write(f'    para a impressora: ZPL encontrado, {qtd} etiqueta(s)')
                ficam = etiqueta_mkt.comandos_que_ficam(arquivo)
                self.stdout.write('    comandos que mudam a impressora: ' + (', '.join(ficam) if ficam else 'nenhum'))
            except etiqueta_mkt.SemZpl as exc:
                self.stdout.write(self.style.WARNING(f'    para a impressora: NÃO IMPRIME — {exc.motivo}'))
