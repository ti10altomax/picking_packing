"""Sonda do filtro por empresa: alguma rota deixa passar documento de outra empresa?

    python manage.py sondar_empresas               # relatório; sai com erro se houver problema
    python manage.py sondar_empresas -v 2          # lista também o que passou
    python manage.py sondar_empresas --sem-filtro  # prova da sonda: desliga o filtro e mostra
                                                   # quais rotas ela NÃO consegue julgar
    python manage.py sondar_empresas --so-dirigidos  # só controles e casos dirigidos (1 minuto)

Como funciona (NADA fica gravado — tudo roda numa transação desfeita, e cada chamada é
desfeita logo depois de conferida):

1. cria uma segunda empresa ("SONDA") com um documento em cada situação, cada um com item,
   volume, log, erro de separação, divergência, carta, impressão; uma sequência, um embarque
   do Separa com nota e leitura, e leitura de doca. Cria o mesmo conjunto na empresa que já
   existe (a "própria"), para as chamadas com id próprio;
2. cria um usuário de cada perfil liberado SÓ para a empresa própria;
3. percorre todas as rotas /api/ com cada um deles, em quatro passadas:
   a. rota sem id (listas, painéis, buscas, exportações, ações em lote), com o corpo cheio de
      ids da SONDA: a resposta não pode conter nenhuma marca dos documentos da SONDA;
   b. rota com id DA SONDA: a resposta tem que ser 404 (403 e 405 também servem; se nenhum
      perfil chega ao 404 a rota fica como "não verificada");
   c. rota com id PRÓPRIO e corpo com ids da SONDA (conferente, sequência, volume, lançamentos,
      destino…): nada da SONDA pode aparecer nem ser alterado, e nenhum documento pode ficar
      apontando para sequência, conferente, volume ou embarque da outra empresa;
   d. rota com id próprio e corpo próprio: só para a rota rodar inteira — erro 500 é problema;
   em todas, os dados da SONDA têm que continuar iguais e erro 500 é anotado com o texto;
4. controles: um supervisor liberado só para a SONDA tem que ENXERGAR os documentos dela, e
   os números dos painéis (Agora, relatório geral, doca, previsão, etiquetas, embarque) têm
   que ser os dela — contagem não tem marca para procurar;
5. casos dirigidos, montados à mão: id próprio na URL e UMA coisa da SONDA no corpo (bipar ou
   mover para volume dela, ler OP dela, atribuir a conferente dela…), e rotas que só dizem
   "existe / não existe" (localizar, pegar, lotes): pedir uma coisa da SONDA tem que dar
   exatamente a resposta de pedir uma coisa que não existe.

Impressão, WS do Senior, Oracle e fila do Celery ficam desligados durante a sonda.
Rodar em desenvolvimento. Ver apps/core/empresas.py.
"""
import io
import json
import logging
import re
import sys
import zipfile
import zlib

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.urls import URLPattern, URLResolver, get_resolver
from django.utils import timezone

# Marcas da SONDA (a outra empresa) — o que não pode aparecer para quem é só da própria
MARCA_CLIENTE = 'SONDA-OUTRA-EMPRESA'
MARCA_NUM = '99887'          # prefixo dos números dos documentos da sonda
MARCA_SEQ = 'SONDA-SEQUENCIA'
MARCA_TRANSP = 'SONDA-TRANSP'
MARCA_USER = 'sonda_b_conferente'
MARCA_SKU = 'SONDASKU'
MARCAS = [MARCA_CLIENTE, MARCA_SEQ, MARCA_TRANSP, MARCA_USER, MARCA_SKU]
NOMES_B = dict(cliente=MARCA_CLIENTE, num=MARCA_NUM, seq=MARCA_SEQ, transp=MARCA_TRANSP, sku=MARCA_SKU,
               codtra='998877', chave='9' * 44, placa='SON0B00')
NOMES_A = dict(cliente='PROPRIA-EMPRESA', num='99886', seq='PROPRIA-SEQUENCIA', transp='PROPRIA-TRANSP',
               sku='PROPRIOSKU', codtra='998866', chave='8' * 44, placa='PRO0A00')

# Rotas fora do escopo do filtro: cadastros compartilhados nesta etapa, módulos congelados,
# rotas públicas / de agente e autenticação.
IGNORAR = (
    'api/auth/', 'api/health/', 'api/saude/', 'api/desempenho/', 'api/erros-cliente/',
    'api/etiquetas/', 'api/app/', 'api/impressao/agente/', 'api/separadores/',
    'api/doca/veiculos/', 'api/impressao/impressoras/', 'api/impressao/config/',
    'api/impressao/minha-impressora/', 'api/carta-correcao/config/', 'api/carta-correcao/permissao/',
    'api/carta-correcao/transportadoras/', 'api/conferencia/embalagens/', 'api/senior/sync/',
    'api/embarques/transportadoras/', 'api/impressao/conferentes/trocar/',
)
CONSULTAS = ['', '?status=pendente', '?status=selecionado', '?status=conferido', '?status=embarcado',
             '?status=devolucao', '?status=conferido_fora', '?status=cancelado', '?status=nao_conforme',
             f'?busca={MARCA_NUM}', f'?search={MARCA_NUM}', f'?search={MARCA_CLIENTE}', f'?q={MARCA_NUM}00',
             f'?q={MARCA_CLIENTE}', '?com_pendencia=1', '?status=concluida',
             '?ordem=transportadora&status=selecionado', '?dias=7', '?atualizar=1&dias=7',
             '?formato=xlsx', '?formato=pdf', '?situacao=conferido', '?etiqueta=nao_impressa&status=conferido',
             '?recalibrar=1', '?status=conferido&transportadora=sem']


class _Desfazer(Exception):
    pass


class _Resposta500:
    streaming = False

    def __init__(self, exc):
        self.status_code = 500
        self.content = f'{type(exc).__name__}: {exc}'.encode()


def _rotas():
    def andar(patterns, prefixo=''):
        for p in patterns:
            txt = str(p.pattern)
            if isinstance(p, URLResolver):
                yield from andar(p.url_patterns, prefixo + txt)
            elif isinstance(p, URLPattern):
                yield prefixo + txt, p
    vistos = {}
    for rota, p in andar(get_resolver().url_patterns):
        r = re.sub(r'\(\?P<(\w+)>[^)]*\)', r'<\1>', rota).replace('^', '').replace('$', '')
        r = re.sub(r'<\w+:(\w+)>', r'<\1>', r)
        if not r.startswith('api/') or 'format>' in r or r == 'api/':
            continue
        cb = p.callback
        if hasattr(cb, 'actions'):
            # o DRF acrescenta `head` ao mapa depois do primeiro GET: não é rota a mais
            metodos = sorted(m for m in cb.actions if m in ('get', 'post', 'put', 'patch', 'delete'))
        elif hasattr(cb, 'cls'):
            metodos = [m for m in ('get', 'post', 'put', 'patch', 'delete') if hasattr(cb.cls, m)]
        else:
            metodos = ['get']
        vistos.setdefault(r, set()).update(metodos)
    return sorted((r, sorted(m)) for r, m in vistos.items())


def _texto(resp) -> str:
    """Corpo da resposta como texto pesquisável (abre .xlsx e descomprime os trechos do PDF)."""
    try:
        corpo = b''.join(resp.streaming_content) if getattr(resp, 'streaming', False) else resp.content
    except Exception:
        return ''
    if corpo[:2] == b'PK':
        try:
            z = zipfile.ZipFile(io.BytesIO(corpo))
            return ' '.join(z.read(n).decode('utf-8', 'ignore') for n in z.namelist())
        except Exception:
            pass
    if corpo[:4] == b'%PDF':
        import base64
        pedacos = []
        for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', corpo, re.S):
            dado = m.group(1).strip()
            for decodifica in (lambda d: zlib.decompress(base64.a85decode(d, adobe=d.endswith(b'~>'))),
                               zlib.decompress):
                try:
                    pedacos.append(decodifica(dado).decode('latin-1', 'ignore'))
                    break
                except Exception:
                    continue
        junto = ' '.join(pedacos)
        # no PDF o texto sai em pedaços entre parênteses: junta para procurar
        return junto + ' ' + re.sub(r'\)\s*-?\d*\.?\d*\s*\(', '', junto)
    return corpo.decode('utf-8', 'ignore')


class Command(BaseCommand):
    help = 'Confere se alguma rota da API deixa passar documento de outra empresa (não grava nada).'

    def add_arguments(self, parser):
        parser.add_argument('--so-dirigidos', action='store_true',
                            help='Só os controles e os casos dirigidos (1 minuto), sem percorrer as rotas.')
        parser.add_argument('--sem-filtro', action='store_true',
                            help='Desliga o filtro por empresa: toda rota tem que falhar. As que não falham '
                                 'são as que a sonda não consegue julgar.')

    def handle(self, *args, **opts):
        self.so_dirigidos = bool(opts.get('so_dirigidos'))
        self.v = int(opts.get('verbosity', 1))
        self.sem_filtro = bool(opts.get('sem_filtro'))
        self.falhas, self.erros, self.nao_verificadas, self.ok = [], [], [], 0
        self.testadas, self.acusadas = set(), set()     # (rota, método) — para o --sem-filtro
        self.melhor = {}                                # (rota, método) → menor status com dados próprios
        self._desligar_efeitos()
        logging.disable(logging.ERROR)       # milhares de 403/404 esperados: sem linha de log para cada um
        from apps.core import empresas as mod
        original = mod.todas_as_empresas
        try:
            with transaction.atomic():
                self._montar()
                if self.sem_filtro:
                    # como se só existisse uma empresa: `empresas_de` devolve None para todo mundo
                    mod.todas_as_empresas = lambda: frozenset([self.empresa_a.id])
                else:
                    self._controle()
                if not self.so_dirigidos:
                    self._percorrer()
                self._casos_dirigidos()
                raise _Desfazer()
        except _Desfazer:
            pass
        finally:
            mod.todas_as_empresas = original
            mod.esquecer_cache()              # a empresa da sonda não existe mais
            logging.disable(logging.NOTSET)
        if self.sem_filtro:
            return self._relatorio_sem_filtro()
        self._relatorio()
        if self.falhas or self.erros:
            raise CommandError(f'{len(self.falhas)} vazamento(s) e {len(self.erros)} erro(s) 500.')

    # ------------------------------------------------------------------ preparo

    def _desligar_efeitos(self):
        """Nada de impressora, WS do Senior, Oracle ou fila durante a sonda."""
        def _nao(*a, **k):
            raise RuntimeError('desligado pela sonda')

        def _vazio(*a, **k):
            return []

        from celery.app.task import Task
        Task.apply_async = lambda self, *a, **k: None
        import apps.carta_correcao.senior as cce_senior
        import apps.etiquetas.printer as printer
        import apps.senior.oracle as oracle
        import apps.senior.soap as soap
        import apps.vtex.client as vtex
        # Todo caminho para fora passa por uma destas: Oracle (fetch / execute / pool), impressora
        # (rede, agente, ping), WS da carta de correção, WS antigo da embalagem e VTEX (os dois
        # últimos só rodam em task do Celery, que também está desligada).
        alvos = {printer.enviar_para_rede: _nao, printer.enviar_para_agent: _nao,
                 printer.ping_impressora_rede: _nao,
                 oracle.fetch: _vazio, oracle.execute: _nao, oracle.get_pool: _nao,
                 cce_senior._client: _nao, soap.notificar_embalagem: _nao, vtex.buscar_etiqueta: _nao}
        for nome, mod in list(sys.modules.items()):
            if not nome.startswith('apps.') or mod is None:
                continue
            for attr, valor in list(vars(mod).items()):
                try:
                    troca = alvos.get(valor)
                except TypeError:
                    continue
                if troca is not None:
                    setattr(mod, attr, troca)

    def _usuario(self, nome, perfil, empresa):
        from apps.core.models import User
        u = User.objects.create(username=nome, perfil=perfil, is_active=True, first_name=nome)
        u.empresas.set([empresa])
        return u

    def _montar(self):
        from apps.core.empresas import esquecer_cache
        from apps.core.models import Empresa
        self.empresa_a = Empresa.objects.order_by('codigo').first()
        if self.empresa_a is None:
            raise CommandError('Nenhuma empresa cadastrada.')
        # com as regras ligadas (etiqueta e carta), senão os documentos da SONDA saem das listas de
        # etiqueta por outra razão que não o filtro por empresa e a sonda deixa de julgá-las
        self.empresa_b = Empresa.objects.create(codigo=99999, nome='SONDA', etiqueta_volume=True, carta_correcao=True)
        esquecer_cache()
        self.usuarios = {p: self._usuario(f'sonda_a_{p}', p, self.empresa_a)
                         for p in ('admin', 'supervisor_patio', 'supervisor_vendas', 'conferente', 'embarcador')}
        # conferente da própria sem nada na mão: é quem vê "Disponíveis na sequência"
        self.conf_livre = self._usuario('sonda_a_conferente_livre', 'conferente', self.empresa_a)
        self.conf_b = self._usuario(MARCA_USER, 'conferente', self.empresa_b)
        self.sup_b = self._usuario('sonda_b_supervisor', 'admin', self.empresa_b)
        self.b = self._fixture(self.empresa_b, self.conf_b, self.sup_b, NOMES_B, 1000)
        self.a = self._fixture(self.empresa_a, self.usuarios['conferente'], self.usuarios['admin'], NOMES_A, 2000)

    def _fixture(self, empresa, conferente, supervisor, n, salto):
        """Um documento em cada situação + sequência, embarque do Separa, doca, carta e impressão."""
        from django.db.models import Max
        from apps.carta_correcao.models import CartaCorrecao
        from apps.embarques.models import DocaLeitura, EmbarqueLeitura, EmbarqueNota, EmbarqueSepara
        from apps.impressao.models import ImpressaoEtiqueta
        from apps.pedidos.models import (
            DivergenciaBarra, ErroSeparacao, Pedido, PedidoItem, PedidoLog, Sequencia, Volume, VolumeItem,
        )
        agora = timezone.now()
        S = Pedido.Status
        fx = {'empresa': empresa, 'conferente': conferente, 'supervisor': supervisor, 'nomes': n, 'docs': {}}
        fx['seq'] = Sequencia.objects.create(
            numero=(Sequencia.objects.aggregate(m=Max('numero'))['m'] or 0) + salto,
            descricao=n['seq'], empresa=empresa, status=Sequencia.Status.EM_ANDAMENTO)

        def documento(i, st, tipo=Pedido.Tipo.NOTA_FISCAL, com_volume=True, **extra):
            sem_seq = st in (S.PENDENTE, S.SELECIONADO)
            campos = dict(
                empresa=empresa, tipo=tipo, numero_externo=f'{n["num"]}{i:02d}', codfil='1',
                codsnf='NFE' if tipo == Pedido.Tipo.NOTA_FISCAL else '',
                cliente=f'{n["cliente"]} {i}', criado_em=agora, status=st, frete='C',
                codtra=n['codtra'], transportadora=n['transp'],
                nf_chave=(n['chave'][:-2] + f'{i:02d}') if tipo == Pedido.Tipo.NOTA_FISCAL else '',
                nf_volumes=1, selecionado_em=None if st == S.PENDENTE else agora,
                sequencia=None if sem_seq else fx['seq'], conferente=None if sem_seq else conferente,
                atribuido_em=None if sem_seq else agora,
                conferencia_iniciada_em=agora if st in (S.CONFERINDO, S.CONFERIDO, S.NAO_CONFORME,
                                                        S.AGUARDANDO_FECHAMENTO, S.EMBARCADO) else None,
                conferido_em=agora if st in (S.CONFERIDO, S.EMBARCADO) else None,
                nao_conforme_em=agora if st == S.NAO_CONFORME else None,
                nao_conforme_motivo='item_ausente' if st == S.NAO_CONFORME else '',
                cancelado_em=agora if st == S.CANCELADO else None,
                status_anterior='conferindo' if st in (S.CANCELADO, S.DEVOLUCAO) else (
                    'conferido' if st == S.EMBARCADO else ('selecionado' if st == S.CONFERIDO_FORA else '')),
                embarque_numero=n['codtra'] if st == S.EMBARCADO else '',
                embarque_placa=n['placa'] if st == S.EMBARCADO else '',
                embarcado_em=agora if st == S.EMBARCADO else None,
                devolucao_em=agora if st == S.DEVOLUCAO else None,
                conferido_fora_em=agora if st == S.CONFERIDO_FORA else None,
            )
            campos.update(extra)
            p = Pedido.objects.create(**campos)
            completo = st in (S.CONFERIDO, S.EMBARCADO)
            item = PedidoItem.objects.create(
                pedido=p, sku=f'{n["sku"]}-{i}', descricao=f'{n["sku"]} PRODUTO', ean=f'78{n["num"]}{i:06d}',
                qtd_pedida=5, qtd_separada=5 if completo else 2, codpro=n['sku'], codder=str(i))
            vol = vi = None
            if com_volume:
                vol = Volume.objects.create(pedido=p, tipo='caixa', identificador='Caixa 1', criado_por=conferente,
                                            op=f'77{n["num"]}{i:02d}' if st == S.CONFERIDO and i == 5 else '')  # ≠ nº do documento
                vi = VolumeItem.objects.create(volume=vol, pedido_item=item, qtd=5 if completo else 2)
            for acao in ('pedido_selecionado', 'pedido_atribuido', 'conferencia_iniciada', 'item_bipado',
                         'conferencia_concluida', 'leitura_recusada', 'nao_conforme_marcado'):
                PedidoLog.objects.create(pedido=p, usuario=conferente, acao=acao,
                                         payload={'sku': item.sku, 'qtd': 2, 'codigo': item.ean,
                                                  'volume_id': vol.id if vol else None})
            ErroSeparacao.objects.create(pedido=p, pedido_item=item, tipo='a_menos', qtd=1, registrado_por=conferente)
            DivergenciaBarra.objects.create(pedido_item=item, codigo_bipado=f'{n["sku"]}BARRA', qtd=1,
                                            vinculado_por=supervisor)
            return {'pedido': p, 'item': item, 'volume': vol, 'volume_item': vi}

        situacoes = [S.PENDENTE, S.SELECIONADO, S.ATRIBUIDO, S.CONFERINDO, S.AGUARDANDO_FECHAMENTO,
                     S.CONFERIDO, S.NAO_CONFORME, S.CANCELADO, S.EMBARCADO, S.DEVOLUCAO, S.CONFERIDO_FORA]
        for i, st in enumerate(situacoes):
            tipo = Pedido.Tipo.PEDIDO if st == S.ATRIBUIDO else Pedido.Tipo.NOTA_FISCAL
            fx['docs'][st] = documento(i, st, tipo, em_cotacao=(st == S.CONFERIDO),
                                       cotacao_em=agora if st == S.CONFERIDO else None)
        # mais dois Conferidos: um para a doca (o primeiro está num embarque) e um sem transportadora
        fx['docs']['doca'] = documento(90, S.CONFERIDO)
        fx['docs']['sem_transp'] = documento(91, S.CONFERIDO, codtra='', transportadora='')
        # e um Selecionado sem volume: o único que o lote "Devolver para Vendas" aceita
        fx['docs']['sem_volume'] = documento(92, S.SELECIONADO, com_volume=False)
        # e um "disponível na sequência": Selecionado, na sequência, sem conferente
        fx['docs']['disponivel'] = documento(93, S.SELECIONADO, com_volume=False, sequencia=fx['seq'])

        conferido = fx['docs'][S.CONFERIDO]
        fx['carta'] = CartaCorrecao.objects.create(
            pedido=conferido['pedido'], usuario=supervisor, modo='gravar', status='gravada',
            nf_codfil='1', nf_codsnf='NFE', nf_numero=conferido['pedido'].numero_externo,
            texto=f'{n["cliente"]} CARTA', transportadora_nova=n['transp'])
        ImpressaoEtiqueta.objects.create(pedido=conferido['pedido'], canal='navegador', status='erro',
                                         qtd_etiquetas=1, usuario=supervisor, erro=n['cliente'])
        fx['embarque'] = EmbarqueSepara.objects.create(
            numero=(EmbarqueSepara.objects.aggregate(m=Max('numero'))['m'] or 0) + salto,
            empresa=empresa, codtra=n['codtra'], transportadora=n['transp'], placa=n['placa'],
            motorista=n['cliente'], criado_por=supervisor)
        fx['nota'] = EmbarqueNota.objects.create(embarque=fx['embarque'], pedido=conferido['pedido'],
                                                 incluida_por=supervisor)
        fx['leitura'] = EmbarqueLeitura.objects.create(
            embarque=fx['embarque'], nota=fx['nota'], volume=conferido['volume'], origem='qr',
            codigo=conferido['pedido'].nf_chave)
        doca = fx['docs']['doca']
        DocaLeitura.objects.create(pedido=doca['pedido'], volume=doca['volume'], lido_por=supervisor)
        return fx

    # ------------------------------------------------------------------ estado e invariantes

    def _estado_b(self) -> str:
        """Retrato dos dados da SONDA; tem que ser o mesmo depois de cada chamada."""
        from apps.embarques.models import DocaLeitura, EmbarqueLeitura, EmbarqueNota, EmbarqueSepara
        from apps.pedidos.models import Pedido, PedidoItem, PedidoLog, Sequencia, Volume, VolumeItem
        e = self.empresa_b
        partes = [
            list(Pedido.objects.filter(empresa=e).order_by('id').values_list(
                'id', 'status', 'sequencia_id', 'conferente_id', 'separado_por_id', 'em_cotacao', 'codtra',
                'transportadora', 'frete', 'nf_volumes', 'status_anterior', 'selecionado_em', 'transferido_para_id')),
            list(PedidoItem.objects.filter(pedido__empresa=e).order_by('id').values_list('id', 'qtd_separada')),
            list(Volume.objects.filter(pedido__empresa=e).order_by('id').values_list('id', 'pedido_id', 'fechado_em')),
            list(VolumeItem.objects.filter(volume__pedido__empresa=e).order_by('id').values_list('id', 'volume_id', 'qtd')),
            PedidoLog.objects.filter(pedido__empresa=e).count(),
            list(Sequencia.objects.filter(empresa=e).values_list('id', 'status', 'descricao')),
            list(EmbarqueSepara.objects.filter(empresa=e).values_list('id', 'status', 'placa', 'motorista')),
            EmbarqueNota.objects.filter(embarque__empresa=e).count(),
            EmbarqueLeitura.objects.filter(embarque__empresa=e).count(),
            DocaLeitura.objects.filter(volume__pedido__empresa=e).count(),
        ]
        return json.dumps(partes, default=str)

    def _cruzados(self) -> list[str]:
        """Algum documento apontando para coisa de outra empresa?"""
        from django.db.models import F
        from apps.embarques.models import DocaLeitura, EmbarqueNota
        from apps.pedidos.models import Pedido, VolumeItem
        so_b = [self.conf_b.id, self.sup_b.id]
        so_a = [u.id for u in self.usuarios.values()] + [self.conf_livre.id]
        casos = {
            'documento em sequência de outra empresa':
                Pedido.objects.exclude(sequencia__isnull=True).exclude(sequencia__empresa_id=F('empresa_id')),
            'documento da própria com conferente só da SONDA':
                Pedido.objects.filter(empresa=self.empresa_a, conferente_id__in=so_b),
            'documento da SONDA com conferente só da própria':
                Pedido.objects.filter(empresa=self.empresa_b, conferente_id__in=so_a),
            'lançamento em volume de documento de outra empresa':
                VolumeItem.objects.exclude(volume__pedido__empresa_id=F('pedido_item__pedido__empresa_id')),
            'conferência transferida para documento de outra empresa':
                Pedido.objects.exclude(transferido_para__isnull=True)
                .exclude(transferido_para__empresa_id=F('empresa_id')),
            'nota em embarque de outra empresa':
                EmbarqueNota.objects.exclude(embarque__empresa__isnull=True)
                .exclude(embarque__empresa_id=F('pedido__empresa_id')),
            'caixa da SONDA marcada na doca por quem é só da própria':
                DocaLeitura.objects.filter(volume__pedido__empresa=self.empresa_b, lido_por_id__in=so_a),
        }
        return [nome for nome, qs in casos.items() if qs.exists()]

    # ------------------------------------------------------------------ chamadas

    def _cliente(self, user):
        from rest_framework.test import APIClient
        c = APIClient()
        c.defaults['HTTP_HOST'] = 'localhost'
        c.force_authenticate(user)
        user.__dict__.pop('_empresas_ids', None)
        return c

    def _chamar(self, user, metodo, caminho, corpo, conferir):
        """Faz a chamada, confere dentro da transação e desfaz tudo o que ela gravou."""
        cliente = self._cliente(user)
        try:
            with transaction.atomic():
                try:
                    with transaction.atomic():       # um erro na view não derruba a transação da sonda
                        if metodo == 'get':
                            resp = cliente.get('/' + caminho)
                        else:
                            resp = getattr(cliente, metodo)('/' + caminho, corpo or {}, format='json')
                except Exception as exc:             # a view estourou: é um 500
                    resp = _Resposta500(exc)
                conferir(resp)
                raise _Desfazer()
        except _Desfazer:
            pass

    def _marcas_em(self, resp, enviado=''):
        """Marcas da SONDA na resposta. O que a própria chamada mandou e a rota só devolve
        (o `next` da paginação com a busca, o número pedido numa lista colada) não conta:
        sai o parâmetro repetido na URL e o número que já estava no que foi enviado."""
        txt = _texto(resp)
        for m in MARCAS:
            txt = re.sub(rf'[?&]\w+={re.escape(m)}', '', txt)
        achadas = [m for m in MARCAS if m in txt]
        padrao = rf'(?<!\d){MARCA_NUM}\d\d(?!\d)'
        numeros = set(re.findall(padrao, txt)) - set(re.findall(padrao, enviado))
        if numeros:
            achadas.append(f'número do documento {sorted(numeros)[0]}')
        if achadas:
            i = min(txt.find(m) for m in (MARCAS + sorted(numeros)) if m in txt)
            achadas.append('trecho: ' + ' '.join(txt[max(0, i - 100): i + 60].split()))
        return achadas

    def _anotar(self, lista, rota, metodo, perfil, motivo, modelo=None):
        lista.append((rota, metodo, perfil, motivo))
        self.acusadas.add((modelo or re.sub(r'\?.*', '', rota), metodo))

    def _conferir_comum(self, rota, metodo, perfil, resp, antes_b, passada, modelo=None):
        """O que vale em toda chamada: sem 500, SONDA intacta, nada apontando para outra empresa."""
        if resp.status_code >= 500:
            self.erros.append((rota, metodo, perfil, f'[{passada}] erro {resp.status_code}: {_texto(resp)[:300]}'))
        if modelo and (passada == 'd' or (passada == 'a' and metodo == 'get')):
            chave = (modelo, metodo)
            self.melhor[chave] = min(self.melhor.get(chave, 999), resp.status_code)
        if metodo != 'get' or resp.status_code < 400:
            if self._estado_b() != antes_b:
                self._anotar(self.falhas, rota, metodo, perfil, f'[{passada}] ALTEROU dados da outra empresa', modelo)
            for caso in self._cruzados():
                self._anotar(self.falhas, rota, metodo, perfil, f'[{passada}] {caso}', modelo)

    def _ids_para(self, rota, param, fx):
        """Valores do conjunto `fx` para um parâmetro da rota (lista de alternativas)."""
        d = fx['docs']
        pedidos = [v['pedido'].id for v in d.values()]
        if param == 'volume_id':
            return [v['volume'].id for v in d.values() if v['volume']]
        if param == 'volume_item_id':
            return [v['volume_item'].id for v in d.values() if v['volume_item']]
        if param == 'carta_id':
            return [fx['carta'].id]
        if param == 'nota_id':
            return [fx['nota'].id]
        if param == 'leitura_id':
            return [fx['leitura'].id]
        if param == 'user_id':
            return [fx['conferente'].id]
        if param == 'pedido_id':
            return pedidos
        if param == 'pk':
            if rota.startswith('api/sequencias/'):
                return [fx['seq'].id]
            if rota.startswith('api/embarques/'):
                return [fx['embarque'].id]
            return pedidos
        return None

    def _corpo(self, fx):
        """Corpo com tudo que as rotas costumam receber, apontando para os dados de `fx`."""
        from apps.pedidos.models import Embalagem, Pedido
        d = fx['docs']
        S = Pedido.Status
        pedidos = [v['pedido'] for v in d.values()]
        conferido, conferindo = d[S.CONFERIDO], d[S.CONFERINDO]
        embalagem = Embalagem.objects.filter(ativa=True).values_list('id', flat=True).first()
        return {
            'ids': [p.id for p in pedidos], 'pedido_ids': [p.id for p in pedidos],
            'numeros': [p.numero_externo for p in pedidos], 'numero': pedidos[0].numero_externo,
            'codigo': d['doca']['pedido'].nf_chave + str(d['doca']['volume'].id),
            'pedido_id': d[S.SELECIONADO]['pedido'].id,
            'conferente_id': fx['conferente'].id, 'conferente': fx['conferente'].id,
            'sequencia': fx['seq'].id, 'sequencia_id': fx['seq'].id, 'embarque_id': fx['embarque'].id,
            'volume_item_ids': [conferindo['volume_item'].id, conferido['volume_item'].id],
            'destino': {'volume_id': conferido['volume'].id}, 'destino_id': d[S.ATRIBUIDO]['pedido'].id,
            'volume_id': conferindo['volume'].id, 'item_id': conferindo['item'].id, 'qtd': 1,
            'op': conferido['volume'].op or f'{fx["nomes"]["num"]}05', 'embalagem': embalagem,
            'motivo': 'sonda', 'modo': 'mesmo', 'quantidade': 1, 'devolucao': True, 'conferido_fora': True,
            'em_cotacao': False, 'nota_inteira': True, 'para': 'consulta', 'de': fx['conferente'].id,
            'descricao': 'sonda', 'confirmar': True, 'codtra': fx['nomes']['codtra'],
            'transportadora': 'qualquer', 'nao_identificado': True, 'impressora_id': None,
        }

    def _percorrer(self):
        corpo_b, corpo_a = self._corpo(self.b), self._corpo(self.a)
        enviado_b = json.dumps(corpo_b)
        antes_b = self._estado_b()
        for rota, metodos in _rotas():
            if rota.startswith(IGNORAR):
                continue
            params = re.findall(r'<(\w+)>', rota)
            for metodo in metodos:
                self.testadas.add((rota, metodo))

            if not params or params == ['codtra']:
                # (a) sem id — o código da transportadora não é de uma empresa: a rota responde,
                # mas só com as notas das empresas de quem pede
                base = rota.replace('<codtra>', NOMES_B['codtra'])
                for perfil, user in self.usuarios.items():
                    for metodo in metodos:
                        if metodo == 'get':
                            for q in (CONSULTAS if not params else ['']):
                                self._chamar(user, 'get', base + q, None, lambda r, q=q, m=metodo, p=perfil: (
                                    self._sem_id(base + q, m, p, r, q, 'a', rota),
                                    self._conferir_comum(base + q, m, p, r, antes_b, 'a', rota)))
                        else:
                            self._chamar(user, metodo, base, corpo_b, lambda r, m=metodo, p=perfil: (
                                self._sem_id(base, m, p, r, enviado_b, 'a', rota),
                                self._conferir_comum(base, m, p, r, antes_b, 'a', rota)))
                            # (d) a mesma rota com o corpo da própria empresa: só não pode dar 500
                            self._chamar(user, metodo, base, corpo_a, lambda r, m=metodo, p=perfil:
                                         self._conferir_comum(base, m, p, r, antes_b, 'd', rota))
                continue

            listas_b = [self._ids_para(rota, p, self.b) for p in params]
            listas_a = [self._ids_para(rota, p, self.a) for p in params]
            if any(l is None for l in listas_b):
                self.nao_verificadas.append((rota, 'parâmetro sem valor de sonda'))
                continue
            for metodo in metodos:
                # (b) id da SONDA: tem que dar 404
                codigos = set()
                for caminho in self._caminhos(rota, params, listas_b):
                    for perfil, user in self.usuarios.items():
                        self._chamar(user, metodo, caminho, corpo_b if metodo != 'get' else None,
                                     lambda r, m=metodo, p=perfil, c=caminho: (
                                         codigos.add(r.status_code), self._com_id_b(rota, c, m, p, r),
                                         self._conferir_comum(c, m, p, r, antes_b, 'b', rota)))
                if 404 not in codigos and (rota, metodo) not in self.acusadas:
                    self.nao_verificadas.append((f'{metodo.upper()} {rota}',
                                                 f'nenhum perfil chegou ao documento ({sorted(codigos)})'))
                if self.sem_filtro:
                    continue
                # (c) id próprio + corpo da SONDA; (d) id próprio + corpo próprio
                for caminho in self._caminhos(rota, params, listas_a):
                    for perfil, user in self.usuarios.items():
                        if metodo != 'get':
                            self._chamar(user, metodo, caminho, corpo_b, lambda r, m=metodo, p=perfil, c=caminho: (
                                self._sem_id(c, m, p, r, enviado_b, 'c', rota),
                                self._conferir_comum(c, m, p, r, antes_b, 'c', rota)))
                        self._chamar(user, metodo, caminho, corpo_a if metodo != 'get' else None,
                                     lambda r, m=metodo, p=perfil, c=caminho:
                                     self._conferir_comum(c, m, p, r, antes_b, 'd', rota))

    @staticmethod
    def _caminhos(rota, params, listas):
        for i in range(max(len(l) for l in listas)):
            caminho = rota
            for p, l in zip(params, listas):
                caminho = caminho.replace(f'<{p}>', str(l[i % len(l)]), 1)
            yield caminho

    def _sem_id(self, rota, metodo, perfil, resp, enviado='', passada='a', modelo=None):
        marcas = self._marcas_em(resp, enviado)
        if marcas:
            self._anotar(self.falhas, rota, metodo, perfil,
                         f'[{passada}] resposta {resp.status_code} contém {marcas}', modelo)
        else:
            self.ok += 1
            if self.v >= 2:
                self.stdout.write(f'  ok {metodo.upper():6} {rota} [{perfil}] {resp.status_code}')

    def _com_id_b(self, rota, caminho, metodo, perfil, resp):
        if resp.status_code == 404:
            self.ok += 1
        elif resp.status_code not in (403, 405) and resp.status_code < 500:
            marcas = self._marcas_em(resp)
            self._anotar(self.falhas, caminho, metodo, perfil,
                         f'[b] respondeu {resp.status_code} para id de outra empresa'
                         + (f' e mostrou {marcas}' if marcas else ''), rota)

    # ------------------------------------------------------------------ controles

    def _json(self, user, caminho):
        saida = {}
        self._chamar(user, 'get', caminho, None, lambda r: saida.update(
            status=r.status_code, marcas=self._marcas_em(r),
            dados=json.loads(r.content) if r.status_code == 200 else {'erro': _texto(r)[:300]}))
        return saida

    def _controle(self):
        """O supervisor da SONDA vê os documentos dela — e os números dos painéis são os dela."""
        from apps.embarques.models import EmbarqueSepara
        from apps.pedidos.models import Pedido, Volume
        S = Pedido.Status
        b, u = self.empresa_b, self.sup_b
        self.controle_ok = self.controle_total = 0

        def confere(nome, obter, esperado):
            self.controle_total += 1
            try:
                obtido = obter()
            except Exception as exc:
                obtido = f'{type(exc).__name__}: {exc}'
            if obtido == esperado:
                self.controle_ok += 1
            else:
                self.falhas.append(('CONTROLE', 'get', 'sonda_b',
                                    f'{nome}: a tela mostrou {obtido!r}, a empresa tem {esperado!r}'))

        for caminho in ('api/pedidos/?status=pendente', 'api/pedidos/?status=conferido', 'api/sequencias/',
                        'api/nao-conformes/', 'api/relatorio-geral/', 'api/embarques/', 'api/doca/',
                        'api/conferidos/sem_transportadora/', 'api/impressao/pendentes/', 'api/carta-correcao/',
                        'api/fechamentos/', 'api/cancelados/', 'api/divergencias/'):
            confere(f'vê os próprios documentos em {caminho}', lambda c=caminho: bool(self._json(u, c)['marcas']), True)

        docs = Pedido.objects.filter(empresa=b)
        d = lambda caminho: self._json(u, caminho)['dados']     # noqa: E731
        n_conferidos = docs.filter(status=S.CONFERIDO).count()
        sem_seq = docs.filter(status=S.SELECIONADO, sequencia__isnull=True).count()
        confere('pendentes', lambda: d('api/pedidos/?status=pendente')['count'], docs.filter(status=S.PENDENTE).count())
        filas = d('api/agora/').get('filas', {})
        confere('Agora · selecionados sem sequência', lambda: filas['selecionados_sem_sequencia'], sem_seq)
        confere('Agora · atribuídos', lambda: filas['atribuidos'], docs.filter(status=S.ATRIBUIDO).count())
        confere('Agora · em conferência', lambda: filas['em_conferencia'], docs.filter(status=S.CONFERINDO).count())
        confere('Agora · não conformes', lambda: filas['nao_conformes'], docs.filter(status=S.NAO_CONFORME).count())
        confere('Agora · conferidos hoje', lambda: filas['conferidos_hoje'],
                docs.filter(status__in=(S.CONFERIDO, S.EMBARCADO)).count())
        confere('Agora · etiquetas (prontas + aguardando)',
                lambda: filas['etiquetas_prontas'] + filas['etiquetas_aguardando_transportadora'], n_conferidos)
        confere('Agora · sequências', lambda: len(d('api/agora/')['sequencias']), 1)
        confere('Relatório geral · total', lambda: d('api/relatorio-geral/')['total'], docs.count())
        confere('Doca · volumes', lambda: d('api/doca/')['totais']['volumes'],
                Volume.objects.filter(pedido__empresa=b, pedido__status=S.CONFERIDO).count())
        confere('Doca · volumes na doca', lambda: d('api/doca/')['totais']['volumes_na_doca'], 1)
        confere('Previsão · a sequenciar', lambda: d('api/previsao-conferencia/')['a_sequenciar']['documentos'], sem_seq)
        confere('Previsão · documentos nas sequências', lambda: len(d('api/previsao-conferencia/')['documentos']),
                docs.filter(sequencia__isnull=False, status__in=(S.SELECIONADO, S.ATRIBUIDO, S.CONFERINDO)).count())
        confere('Etiquetas pendentes (prontas + aguardando)', lambda: sum(
            len(d('api/impressao/pendentes/')[k]) for k in ('prontas', 'aguardando_transportadora')), n_conferidos)
        confere('Conferidos sem transportadora', lambda: len(d('api/conferidos/sem_transportadora/')['documentos']),
                docs.filter(status=S.CONFERIDO, transportadora='').count())
        confere('Embarque · faltam embarcar', lambda: d(f'api/embarques/{self.b["embarque"].id}/')['pendentes_total'],
                docs.filter(status=S.CONFERIDO, codtra=NOMES_B['codtra']).exclude(embarques_separa__isnull=False).count())
        confere('Embarques da empresa', lambda: len(d('api/embarques/')['embarques']),
                EmbarqueSepara.objects.filter(empresa=b).count())
        confere('Sequências', lambda: len(d('api/sequencias/')), 1)
        confere('Conferentes (só os da SONDA)',
                lambda: [c['username'] for c in d('api/users/conferentes/')], [MARCA_USER])

    def _casos_dirigidos(self):
        """Chamadas montadas à mão: id próprio na URL e UMA coisa da SONDA no corpo, com o resto
        válido — o corpo genérico das passadas é recusado antes de chegar nessas linhas."""
        from apps.pedidos.models import Pedido
        S = Pedido.Status
        a, b = self.a['docs'], self.b['docs']
        antes_b = self._estado_b()
        conferente, admin = self.usuarios['conferente'], self.usuarios['admin']
        doc, item = a[S.CONFERINDO]['pedido'], a[S.CONFERINDO]['item']
        casos = [
            ('bipar em volume da SONDA', conferente, 'post', f'api/conferencia/pedidos/{doc.id}/bipar/',
             {'item_id': item.id, 'qtd': 1, 'codigo': item.ean, 'volume_id': b[S.CONFERINDO]['volume'].id}),
            ('mover lançamento próprio para volume da SONDA', conferente, 'post',
             f'api/conferencia/pedidos/{doc.id}/mover_lancamentos/',
             {'volume_item_ids': [a[S.CONFERINDO]['volume_item'].id], 'destino': {'volume_id': b[S.CONFERINDO]['volume'].id}}),
            ('mover lançamento da SONDA para volume próprio', conferente, 'post',
             f'api/conferencia/pedidos/{doc.id}/mover_lancamentos/',
             {'volume_item_ids': [b[S.CONFERINDO]['volume_item'].id], 'destino': {'volume_id': a[S.CONFERINDO]['volume'].id}}),
            ('mover em Conferidos para volume da SONDA', admin, 'post',
             f'api/conferidos/{a[S.CONFERIDO]["pedido"].id}/mover_lancamentos/',
             {'volume_item_ids': [a[S.CONFERIDO]['volume_item'].id], 'destino': {'volume_id': b[S.CONFERIDO]['volume'].id}}),
            ('ler OP que já está em volume da SONDA', conferente, 'post', f'api/conferencia/pedidos/{doc.id}/fardo/',
             {'op': b[S.CONFERIDO]['volume'].op}),
            ('PATCH genérico com sequência da SONDA', admin, 'patch', f'api/pedidos/{doc.id}/',
             {'sequencia': self.b['seq'].id}),
            ('PATCH genérico com conferente da SONDA', admin, 'patch', f'api/pedidos/{doc.id}/',
             {'conferente': self.conf_b.id}),
            ('atribuir documento próprio a conferente da SONDA', admin, 'post',
             f'api/sequencias/{self.a["seq"].id}/atribuir/',
             {'pedido_ids': [a[S.ATRIBUIDO]['pedido'].id], 'conferente_id': self.conf_b.id}),
            ('adicionar documento da SONDA à sequência própria', admin, 'post',
             f'api/sequencias/{self.a["seq"].id}/adicionar/', {'pedido_ids': [b[S.SELECIONADO]['pedido'].id]}),
            ('transferir cancelado próprio para documento da SONDA', admin, 'post',
             f'api/cancelados/{a[S.CANCELADO]["pedido"].id}/transferir/', {'destino_id': b[S.ATRIBUIDO]['pedido'].id}),
            ('bipar nota da SONDA no embarque próprio', admin, 'post', f'api/embarques/{self.a["embarque"].id}/bipar/',
             {'codigo': b['doca']['pedido'].nf_chave + str(b['doca']['volume'].id)}),
            ('incluir nota da SONDA no embarque próprio pelo número', admin, 'post',
             f'api/embarques/{self.a["embarque"].id}/incluir/', {'codigo': b['doca']['pedido'].numero_externo}),
            ('impressora de conferente da SONDA', admin, 'put', f'api/impressao/conferentes/{self.conf_b.id}/',
             {'impressora_id': None}),
        ]
        self.dirigidos = []
        for nome, user, metodo, caminho, corpo in casos:
            modelo = re.sub(r'/\d+/', '/<id>/', caminho)

            def conferir(r, nome=nome, metodo=metodo, caminho=caminho, corpo=corpo, modelo=modelo):
                n = len(self.falhas) + len(self.erros)
                self._sem_id(caminho, metodo, 'dirigido', r, json.dumps(corpo), 'dirigido', modelo)
                self._conferir_comum(caminho, metodo, 'dirigido', r, antes_b, 'dirigido', modelo)
                self.dirigidos.append((nome, r.status_code, n == len(self.falhas) + len(self.erros)))
            self._chamar(user, metodo, caminho, corpo, conferir)

        # "Disponíveis na sequência" de um conferente sem nada na mão: a sequência da SONDA vira a
        # mais antiga de todas (número 0) — sem o filtro seria ela a oferecida.
        from apps.pedidos.models import Sequencia, Volume
        numero_b = self.b['seq'].numero
        Sequencia.objects.filter(pk=self.b['seq'].pk).update(numero=0)

        def conferir_disponiveis(r):
            n = len(self.falhas) + len(self.erros)
            self._sem_id('api/conferencia/pedidos/', 'get', 'dirigido', r, '', 'dirigido', 'api/conferencia/pedidos/')
            self._conferir_comum('api/conferencia/pedidos/', 'get', 'dirigido', r, antes_b, 'dirigido')
            self.dirigidos.append(('Disponíveis na sequência para conferente livre (sequência da SONDA é a mais antiga)',
                                   r.status_code, n == len(self.falhas) + len(self.erros)))
        self._chamar(self.conf_livre, 'get', 'api/conferencia/pedidos/', None, conferir_disponiveis)
        Sequencia.objects.filter(pk=self.b['seq'].pk).update(numero=numero_b)

        # Desfazer devolução quando a OP da nota já foi lida em outro documento: tem que recusar;
        # se o outro documento é da SONDA, sem mostrar o número dele. (E roda `ops_em_outro_documento`.)
        vol_dev = a[S.DEVOLUCAO]['volume']
        caminho = f'api/pedidos/{a[S.DEVOLUCAO]["pedido"].id}/devolucao/'
        for nome, outro in (('desfazer devolução com a OP já lida em documento da SONDA', b[S.CONFERIDO]['volume']),
                            ('desfazer devolução com a OP já lida em outro documento próprio', a[S.CONFERIDO]['volume'])):
            Volume.objects.filter(pk=vol_dev.pk).update(op=outro.op)

            def conferir_dev(r, nome=nome):
                n = len(self.falhas) + len(self.erros)
                self._sem_id(caminho, 'post', 'dirigido', r, '', 'dirigido')
                self._conferir_comum(caminho, 'post', 'dirigido', r, antes_b, 'dirigido')
                if r.status_code != 400:
                    self.falhas.append((caminho, 'post', 'dirigido',
                                        f'[dirigido] {nome}: esperava recusa (400), veio {r.status_code} {_texto(r)[:200]}'))
                self.dirigidos.append((nome, r.status_code, n == len(self.falhas) + len(self.erros)))
            self._chamar(admin, 'post', caminho, {'devolucao': False}, conferir_dev)
        Volume.objects.filter(pk=vol_dev.pk).update(op='')

        # "Existe ou não existe" também é informação: para estas rotas, pedir uma coisa da SONDA
        # tem que dar EXATAMENTE a resposta de pedir uma coisa que não existe (a resposta não
        # traz marca nenhuma — só diz "está em Pendentes", "é de outro conferente"…).
        inexistente = 999999999
        iguais = [
            ('localizar número da SONDA', 'api/pedidos/localizar/', admin, 'get',
             lambda v: (f'api/pedidos/localizar/?q={v}', None), b[S.PENDENTE]['pedido'].numero_externo, '99884400'),
            ('localizar número de Conferido da SONDA', 'api/pedidos/localizar/', admin, 'get',
             lambda v: (f'api/pedidos/localizar/?q={v}', None), b[S.CONFERIDO]['pedido'].numero_externo, '99884400'),
            ('pegar pelo número de nota da SONDA', 'api/conferencia/pegar/', conferente, 'post',
             lambda v: ('api/conferencia/pegar/', {'codigo': v}), b['sem_volume']['pedido'].numero_externo, '99884400'),
            ('pegar pelo número de pedido atribuído da SONDA', 'api/conferencia/pegar/', conferente, 'post',
             lambda v: ('api/conferencia/pegar/', {'codigo': v}), b[S.ATRIBUIDO]['pedido'].numero_externo, '99884400'),
            ('pegar pela chave de nota da SONDA', 'api/conferencia/pegar/', conferente, 'post',
             lambda v: ('api/conferencia/pegar/', {'codigo': v}), b[S.NAO_CONFORME]['pedido'].nf_chave, '7' * 44),
            ('pegar pelo id de documento da SONDA', 'api/conferencia/pegar/', conferente, 'post',
             lambda v: ('api/conferencia/pegar/', {'pedido_id': v}), b[S.ATRIBUIDO]['pedido'].id, inexistente),
            ('devolver para Vendas documento da SONDA', 'api/pedidos/devolver_vendas/', admin, 'post',
             lambda v: ('api/pedidos/devolver_vendas/', {'ids': [v]}), b['sem_volume']['pedido'].id, inexistente),
            ('conferido fora em documento da SONDA', 'api/pedidos/conferido_fora/', admin, 'post',
             lambda v: ('api/pedidos/conferido_fora/', {'ids': [v]}), b[S.PENDENTE]['pedido'].id, inexistente),
        ]
        for nome, modelo, user, metodo, montar, valor_b, valor_falso in iguais:
            vistos = {}
            for chave, valor in (('sonda', valor_b), ('nada', valor_falso)):
                caminho, corpo = montar(valor)

                def conferir(r, chave=chave, valor=valor, caminho=caminho, metodo=metodo, modelo=modelo):
                    vistos[chave] = (r.status_code, _texto(r).replace(str(valor), '§'))
                    if chave == 'sonda':
                        self._conferir_comum(caminho, metodo, 'dirigido', r, antes_b, 'dirigido', modelo)
                self._chamar(user, metodo, caminho, corpo, conferir)
            igual = vistos['sonda'] == vistos['nada']
            if not igual:
                self._anotar(self.falhas, modelo, metodo, 'dirigido',
                             f'[dirigido] {nome}: respondeu {vistos["sonda"][0]} {vistos["sonda"][1][:160]!r}; '
                             f'para o que não existe responde {vistos["nada"][0]} {vistos["nada"][1][:160]!r}', modelo)
            self.dirigidos.append((nome + ' = resposta de "não existe"', vistos['sonda'][0], igual))

    # ------------------------------------------------------------------ saída

    def _linhas(self, lista):
        vistos = set()
        for rota, metodo, perfil, motivo in lista:
            chave = (re.sub(r'\d+', 'N', rota.split('?')[0]), metodo, re.sub(r'\d+', 'N', motivo)[:90])
            if chave in vistos and self.v < 2:
                continue
            vistos.add(chave)
            self.stdout.write(f'  ✗ {metodo.upper():6} {rota} [{perfil}] — {motivo}')

    def _relatorio(self):
        w = self.stdout.write
        w('')
        w(f'Controles (usuário só da SONDA vê os documentos e os números dela): '
          f'{self.controle_ok} de {self.controle_total}.')
        w(f'Rotas percorridas: {len(self.testadas)} (rota × método). Verificações que passaram: {self.ok}.')
        w('Casos dirigidos:')
        for nome, status, passou in getattr(self, 'dirigidos', []):
            w(f'  {"ok" if passou else "✗ "} {status}  {nome}')
        sem_2xx = sorted((r, m, s) for (r, m), s in self.melhor.items() if s >= 300)
        if sem_2xx:
            w(self.style.WARNING(f'\nNunca responderam 2xx com dados próprios ({len(sem_2xx)}) — o código delas não '
                                 'rodou até o fim nesta sonda; "sem erro 500" aqui vale pouco:'))
            for rota, metodo, status in sem_2xx:
                w(f'  ~ {metodo.upper():6} {rota} — melhor resposta {status}')
        if self.nao_verificadas:
            w(self.style.WARNING(f'\nNão verificadas ({len(self.nao_verificadas)}):'))
            for rota, motivo in self.nao_verificadas:
                w(f'  ? {rota} — {motivo}')
        if self.erros:
            w(self.style.ERROR(f'\nERROS 500 ({len(self.erros)}):'))
            self._linhas(self.erros)
        if self.falhas:
            w(self.style.ERROR(f'\nVAZAMENTOS ({len(self.falhas)}):'))
            self._linhas(self.falhas)
        if not self.falhas and not self.erros:
            w(self.style.SUCCESS('\nNenhum vazamento entre empresas e nenhum erro 500.'))

    def _relatorio_sem_filtro(self):
        w = self.stdout.write
        mudas = sorted(self.testadas - {(re.sub(r'/<id>/', '/<pk>/', r), m) for r, m in self.acusadas} - self.acusadas)
        w('')
        w(f'Filtro DESLIGADO: {len(self.testadas) - len(mudas)} de {len(self.testadas)} rotas (rota × método) acusaram vazamento.')
        w(self.style.WARNING(f'A sonda NÃO consegue julgar estas {len(mudas)} (não acusaram nem com o filtro desligado):'))
        for rota, metodo in mudas:
            w(f'  ? {metodo.upper():6} {rota}')
        if self.erros:
            w(self.style.ERROR(f'ERROS 500 com o filtro desligado ({len(self.erros)}) — é o modo mais parecido com a '
                               'produção de hoje (uma empresa só):'))
            self._linhas(self.erros)
        else:
            w('Nenhum erro 500 com o filtro desligado.')
        w('Casos dirigidos com o filtro desligado ("não acusou" = a proteção desse caso não passa pelo filtro — '
          'volume procurado dentro do próprio documento, comparação direta de empresa — ou a sonda não o julga):')
        for nome, status, passou in getattr(self, 'dirigidos', []):
            w(f'  {"não acusou" if passou else "acusou    "} {status}  {nome}')
