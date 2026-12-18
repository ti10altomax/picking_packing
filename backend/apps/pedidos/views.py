import logging
from datetime import datetime, time, timedelta

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.generics import get_object_or_404
from django.db import models
from django.db.models import Case, Count, Exists, IntegerField, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone
from .models import DivergenciaBarra, Pedido, PedidoItem, PedidoLog
from .nf_vinculo import conflito_conferencia_dupla
from .serializers import PedidoSerializer, PedidoListSerializer
from apps.core.empresas import pedidos_de

logger = logging.getLogger(__name__)

# Quantos números o Sup. Vendas pode colar de uma vez em `buscar_lote` (cada número que não
# está no Separa vira uma consulta ao Senior).
LOTE_MAX = 500


def _dia_local(valor):
    """'AAAA-MM-DD' → meia-noite local daquele dia (com fuso); None se vazio ou inválido."""
    try:
        dia = datetime.strptime((valor or '').strip(), '%Y-%m-%d').date()
    except ValueError:
        return None
    return timezone.make_aware(datetime.combine(dia, time.min), timezone.get_current_timezone())


def _localizacao(p: Pedido, numero: str) -> dict:
    """Uma linha do `localizar`: em que etapa o documento está, em palavras, e em que lista
    ele aparece (`lista` — web e mobile traduzem para a rota)."""
    S = Pedido.Status
    conferente = p.conferente.username if p.conferente else ''
    seq = f'sequência {p.sequencia.numero}' if p.sequencia else ''
    quando = timezone.localtime(p.conferido_em).strftime('%d/%m %H:%M') if p.conferido_em else ''
    lista, descricao = {
        S.PENDENTE: ('vendas', 'ainda não foi enviado para conferência'),
        S.SELECIONADO: ('sequencia' if seq else 'patio',
                        f'na {seq}, sem conferente' if seq else 'na fila do Sup. Pátio, sem sequência'),
        S.ATRIBUIDO: ('sequencia', f'atribuído a {conferente or "—"}' + (f' na {seq}' if seq else '')),
        S.CONFERINDO: ('sequencia', f'em conferência com {conferente or "—"}' + (f' ({seq})' if seq else '')),
        S.AGUARDANDO_FECHAMENTO: ('fechamentos', 'conferido com sobra, esperando o Sup. Pátio fechar'),
        S.CONFERIDO: ('conferidos', f'conferido{" em " + quando if quando else ""}{" por " + conferente if conferente else ""}'),
        S.NAO_CONFORME: ('nao_conformes', f'marcado como não conforme{" por " + conferente if conferente else ""}'),
        S.EMBARCADO: ('embarcados', 'embarcado'
                      + (f' em {timezone.localtime(p.embarcado_em).strftime("%d/%m %H:%M")}' if p.embarcado_em else '')
                      + (f' no embarque {p.embarque_numero}' if p.embarque_numero else '')
                      + ('' if p.status_anterior == S.CONFERIDO else ' — saiu sem conferência')),
        S.CANCELADO: ('cancelados', (p.get_cancelado_origem_display() if p.cancelado_origem else 'cancelado').lower()),
        S.CONFERIDO_FORA: ('conferidos_fora', 'conferido fora do Separa'
                           + (f' (marcado em {timezone.localtime(p.conferido_fora_em).strftime("%d/%m %H:%M")})' if p.conferido_fora_em else '')
                           + (f' — {p.conferido_fora_motivo}' if p.conferido_fora_motivo else '')),
        S.DEVOLUCAO: ('devolucoes', 'marcado para devolução'
                      + (f' em {timezone.localtime(p.devolucao_em).strftime("%d/%m %H:%M")}' if p.devolucao_em else '')
                      + (f' — {p.devolucao_motivo}' if p.devolucao_motivo else '')),
    }.get(p.status, ('', p.get_status_display()))
    # como o número bateu: o próprio documento, a NF do pedido faturado ou o pedido de origem da NF
    if p.numero_externo == numero:
        via = ''
    elif p.nf_numero == numero:
        via = f'NF {numero} é do pedido {p.numero_externo}'
    else:
        via = f'NF {p.numero_externo}, que saiu do pedido {numero}'
    return {
        'id': p.id, 'tipo': p.tipo, 'numero_externo': p.numero_externo,
        'status': p.status, 'status_label': p.get_status_display(),
        'descricao': descricao, 'via': via, 'lista': lista,
        'sequencia': p.sequencia_id, 'sequencia_numero': p.sequencia.numero if p.sequencia else None,
        'conferente': conferente or None,
    }


def _documentos_do_numero(numero: str, user):
    """Documentos em andamento que respondem por um número: o próprio (pedido ou NF), o
    pedido faturado nessa NF (`nf_numero`) ou a NF que saiu desse pedido (`pedidos_origem`).
    Mesmo critério do `localizar`; o escopo antigo congelado fica de fora."""
    qtd_itens = (
        PedidoItem.objects.filter(pedido=OuterRef('pk'))
        .order_by().values('pedido').annotate(c=Count('id')).values('c')
    )
    return list(
        pedidos_de(user).filter(
            Q(numero_externo=numero) | Q(nf_numero=numero) | Q(pedidos_origem__contains=[numero]),
        )
        .exclude(status__in=('faturado', 'aguardando_etiquetar', 'concluido'))
        .select_related('conferente', 'sequencia')
        .annotate(qtd_itens=Coalesce(Subquery(qtd_itens, output_field=IntegerField()), 0))
        .order_by('-criado_em')[:5]
    )


def _linha_lote(p: Pedido, numero: str) -> dict:
    """Uma linha do `buscar_lote`: a localização mais o que o Sup. Vendas olha antes de
    enviar (cliente, transportadora, frete, itens)."""
    linha = _localizacao(p, numero)
    linha.update({
        'cliente': p.cliente, 'transportadora': p.transportadora, 'frete': p.frete,
        'qtd_itens': p.qtd_itens, 'pedidos_origem': p.pedidos_origem or [],
    })
    return linha


class PedidoViewSet(viewsets.ModelViewSet):
    serializer_class = PedidoSerializer
    http_method_names = ['get', 'patch', 'post']

    def get_serializer_class(self):
        if self.action == 'list':
            return PedidoListSerializer
        return PedidoSerializer

    def perform_create(self, serializer):
        # Rota genérica herdada do fluxo antigo (as telas não usam): o documento nasce na
        # empresa de quem cria — a empresa é obrigatória desde 2026-12-17.
        from rest_framework.exceptions import ValidationError
        from apps.core.empresas import empresa_unica
        empresa_id = empresa_unica(self.request.user)
        if empresa_id is None:
            raise ValidationError({'erro': 'usuário com mais de uma empresa não cria documento por aqui'})
        serializer.save(empresa_id=empresa_id)

    def get_queryset(self):
        if self.action == 'list':
            # Listagem slim — sem prefetch de itens, com qtd_itens anotada.
            # Subqueries correlacionadas em vez de Count() com join: o Postgres só
            # conta para as linhas da página (após ORDER BY/LIMIT) e o COUNT(*) da
            # paginação não arrasta os joins — a lista de pendentes caía de ~1 s
            # para dezenas de ms com 12k pedidos.
            qtd_itens = (
                PedidoItem.objects.filter(pedido=OuterRef('pk'))
                .order_by().values('pedido').annotate(c=Count('id')).values('c')
            )
            qtd_divergencias = (
                DivergenciaBarra.objects.filter(pedido_item__pedido=OuterRef('pk'))
                .order_by().values('pedido_item__pedido').annotate(c=Count('id')).values('c')
            )
            from apps.impressao.models import ImpressaoEtiqueta
            etiqueta_volume_em = (
                ImpressaoEtiqueta.objects.filter(pedido=OuterRef('pk'), status='ok')
                .order_by('-criado_em').values('criado_em')[:1]
            )
            # Transportadora trocada no Senior depois de importada (2026-12-01): se foi depois
            # da última etiqueta impressa, a etiqueta colada na caixa está com a antiga
            transportadora_alterada_em = (
                PedidoLog.objects.filter(pedido=OuterRef('pk'), acao='transportadora_alterada')
                .order_by('-criado_em').values('criado_em')[:1]
            )
            qs = pedidos_de(self.request.user).select_related('conferente', 'separado_por', 'sequencia', 'devolucao_por',
                                               'conferido_fora_por').annotate(
                qtd_itens=Coalesce(Subquery(qtd_itens, output_field=IntegerField()), 0),
                qtd_divergencias=Coalesce(Subquery(qtd_divergencias, output_field=IntegerField()), 0),
                etiqueta_volume_em=Subquery(etiqueta_volume_em),
                transportadora_alterada_em=Subquery(transportadora_alterada_em),
            )
        else:
            qs = pedidos_de(self.request.user).select_related('marketplace', 'conferente', 'separado_por', 'sequencia').prefetch_related('itens', 'volumes__itens', 'volumes__embalagem')

        status_filter = self.request.query_params.get('status')
        marketplace = self.request.query_params.get('marketplace')
        tipo = self.request.query_params.get('tipo', '').strip()
        frete = self.request.query_params.get('frete', '').strip().upper()
        # 'com' | 'sem' — o Sup. Vendas quer saber antes de enviar se o documento já
        # tem transportadora (a etiqueta de volume só sai com ela), 2026-10-23.
        transportadora = self.request.query_params.get('transportadora', '').strip().lower()
        search = self.request.query_params.get('search', '').strip()

        if status_filter:
            qs = qs.filter(status=status_filter)
        if tipo:
            qs = qs.filter(tipo=tipo)
        if frete:
            qs = qs.filter(frete=frete)
        if transportadora == 'com':
            qs = qs.exclude(transportadora='')
        elif transportadora == 'sem':
            qs = qs.filter(transportadora='')
        if self.request.query_params.get('sem_sequencia') == '1':
            qs = qs.filter(sequencia__isnull=True)
        # Lista colada (2026-11-26): `ids=1,2,3` restringe a lista aos documentos que o
        # `buscar_lote` (para=consulta) achou — o filtro das telas de consulta.
        ids = self.request.query_params.get('ids', '').strip()
        if ids:
            qs = qs.filter(pk__in=[int(i) for i in ids.split(',') if i.strip().isdigit()][:LOTE_MAX])
        # Etiqueta de volume (2026-11-26, filtro de Conferidos): 'nao_impressa' = nenhuma impressão
        # confirmada (`ok`) — a mesma regra do botão "Etiqueta" × "Reimprimir"; 'impressa' = o contrário.
        etiqueta = self.request.query_params.get('etiqueta', '').strip().lower()
        if etiqueta in ('nao_impressa', 'impressa'):
            from apps.impressao.models import ImpressaoEtiqueta
            tem_etiqueta = Exists(ImpressaoEtiqueta.objects.filter(pedido=OuterRef('pk'), status='ok'))
            qs = qs.filter(tem_etiqueta) if etiqueta == 'impressa' else qs.filter(~tem_etiqueta)
        # Embarcados (2026-11-24): 'com' = passou pela conferência antes de sair;
        # 'sem' = embarcou direto de Pendente/Selecionado
        conferencia = self.request.query_params.get('conferencia', '').strip().lower()
        if conferencia == 'com':
            qs = qs.filter(status_anterior=Pedido.Status.CONFERIDO)
        elif conferencia == 'sem':
            qs = qs.exclude(status_anterior=Pedido.Status.CONFERIDO)
        # Conferidos por dia e por quem conferiu (2026-12-03): `conferido_de` / `conferido_ate`
        # (AAAA-MM-DD, dia local, os dois inclusive) e `conferente` (id do usuário).
        conferente = self.request.query_params.get('conferente', '').strip()
        if conferente.isdigit():
            qs = qs.filter(conferente_id=int(conferente))
        conferido_de = _dia_local(self.request.query_params.get('conferido_de'))
        conferido_ate = _dia_local(self.request.query_params.get('conferido_ate'))
        if conferido_de:
            qs = qs.filter(conferido_em__gte=conferido_de)
        if conferido_ate:
            qs = qs.filter(conferido_em__lt=conferido_ate + timedelta(days=1))
        if marketplace:
            qs = qs.filter(marketplace__slug=marketplace)
        if search:
            # NF também pelo número: a do pedido faturado (`nf_numero`) e, pelo número do
            # pedido, as notas que saíram dele (`pedidos_origem`, faturamento parcial).
            filtro = Q(numero_externo__icontains=search) | Q(cliente__icontains=search) | Q(nf_numero__icontains=search)
            if search.isdigit():
                filtro |= Q(pedidos_origem__contains=[str(int(search))])
            if status_filter == Pedido.Status.EMBARCADO:
                # na lista de Embarcados também se procura pelo caminhão
                filtro |= (Q(embarque_numero=search) | Q(embarque_placa__icontains=search)
                           | Q(embarque_motorista__icontains=search) | Q(transportadora__icontains=search))
            qs = qs.filter(filtro)

        if self.request.query_params.get('ordem') == 'transportadora':
            # Ponto 3 da diretoria (2026-10-05): a fila do Pátio sai ordenada pela
            # transportadora com mais documentos nela. A contagem é sobre a fila inteira
            # (mesmos filtros de status/sequência/tipo/frete, SEM a busca) — a ordem não
            # muda conforme o que foi digitado, e o "carregar mais" continua coerente.
            # Documentos sem transportadora (retira, sem frete) vão para o fim.
            fila = pedidos_de(self.request.user).filter(codtra=OuterRef('codtra'))
            if status_filter:
                fila = fila.filter(status=status_filter)
            if tipo:
                fila = fila.filter(tipo=tipo)
            if frete:
                fila = fila.filter(frete=frete)
            if transportadora == 'com':
                fila = fila.exclude(transportadora='')
            elif transportadora == 'sem':
                fila = fila.filter(transportadora='')
            if self.request.query_params.get('sem_sequencia') == '1':
                fila = fila.filter(sequencia__isnull=True)
            qtd_transportadora = (
                fila.order_by().values('codtra').annotate(c=Count('id')).values('c')
            )
            qs = qs.annotate(
                qtd_transportadora=Case(
                    When(codtra='', then=Value(0)),
                    default=Coalesce(Subquery(qtd_transportadora, output_field=IntegerField()), 0),
                    output_field=IntegerField(),
                ),
            )
            return qs.order_by('-qtd_transportadora', 'transportadora', '-criado_em')
        if self.request.query_params.get('ordem') == 'embarque':
            # Embarcados: o que saiu por último primeiro, junto por embarque (caminhão)
            return qs.order_by(models.F('embarcado_em').desc(nulls_last=True), '-embarque_numero', 'numero_externo')
        if conferido_de or conferido_ate:
            # filtrando pelo dia da conferência, a lista sai pela hora em que cada um foi conferido
            return qs.order_by(models.F('conferido_em').desc(nulls_last=True), '-id')
        return qs.order_by('-criado_em')

    @action(detail=True, methods=['post'])
    def bipar_item(self, request, pk=None):
        pedido = self.get_object()
        codigo = request.data.get('codigo', '').strip()
        manual = bool(request.data.get('manual', False))

        if not codigo:
            return Response({'erro': 'código obrigatório'}, status=status.HTTP_400_BAD_REQUEST)

        item = pedido.itens.filter(
            models.Q(ean=codigo) | models.Q(sku=codigo),
            status=PedidoItem.Status.OK,
        ).first()

        if not item:
            PedidoLog.objects.create(
                pedido=pedido, usuario=request.user,
                acao='bip_manual' if manual else 'bip_nao_encontrado',
                payload={'codigo': codigo},
            )
            return Response({'resultado': 'nao_encontrado'}, status=status.HTTP_404_NOT_FOUND)

        if item.qtd_separada >= item.qtd_pedida:
            return Response({'resultado': 'excesso', 'item_id': item.id}, status=status.HTTP_409_CONFLICT)

        item.qtd_separada += 1
        item.save()
        PedidoLog.objects.create(
            pedido=pedido, usuario=request.user,
            acao='item_bipado',
            payload={'sku': item.sku, 'qtd_separada': item.qtd_separada, 'manual': manual},
        )
        return Response({
            'resultado': 'ok',
            'item_id': item.id,
            'qtd_separada': item.qtd_separada,
            'qtd_pedida': item.qtd_pedida,
        })

    @action(detail=True, methods=['post'])
    def cancelar_item(self, request, pk=None):
        pedido = self.get_object()
        item_id = request.data.get('item_id')
        if not item_id:
            return Response({'erro': 'item_id obrigatório'}, status=status.HTTP_400_BAD_REQUEST)
        item = get_object_or_404(PedidoItem, pk=item_id, pedido=pedido)
        item.status = PedidoItem.Status.CANCELADO
        item.save()
        PedidoLog.objects.create(
            pedido=pedido, usuario=request.user,
            acao='item_cancelado', payload={'item_id': item_id, 'sku': item.sku},
        )
        return Response({'id': item.id, 'status': item.status})

    @action(detail=True, methods=['post'])
    def marcar_falta(self, request, pk=None):
        pedido = self.get_object()
        item_id = request.data.get('item_id')
        if not item_id:
            return Response({'erro': 'item_id obrigatório'}, status=status.HTTP_400_BAD_REQUEST)
        item = get_object_or_404(PedidoItem, pk=item_id, pedido=pedido)
        item.status = PedidoItem.Status.FALTA
        item.save()
        PedidoLog.objects.create(
            pedido=pedido, usuario=request.user,
            acao='item_falta', payload={'item_id': item_id, 'sku': item.sku},
        )
        return Response({'id': item.id, 'status': item.status})

    @action(detail=True, methods=['post'])
    def atribuir_endereco(self, request, pk=None):
        pedido = self.get_object()
        endereco = request.data.get('endereco', '').strip().upper()
        if not endereco:
            return Response({'erro': 'endereço obrigatório'}, status=status.HTTP_400_BAD_REQUEST)
        pedido.endereco_fisico = endereco
        pedido.save()
        PedidoLog.objects.create(
            pedido=pedido, usuario=request.user,
            acao='endereco_atribuido', payload={'endereco': endereco},
        )
        return Response({'endereco': pedido.endereco_fisico})

    # ------------------------------------------------------------------
    # Onde está o documento (2026-11-05): a busca de cada lista só olha um status, e
    # procurar em Vendas um pedido que já está em conferência voltava "nada". As telas
    # chamam isto quando a busca vem vazia e dizem em que etapa ele está.
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Em cotação de frete (2026-11-26): a nota tem transportadora, mas ela vai mudar — a etiqueta
    # de volume fica segura. `{em_cotacao: true|false}`. Regra em apps/pedidos/cotacao.py.
    # ------------------------------------------------------------------
    @action(detail=True, methods=['post'])
    def cotacao(self, request, pk=None):
        from . import cotacao as regra
        if request.user.perfil not in regra.PERFIS:
            return Response({'erro': 'restrito aos supervisores'}, status=status.HTTP_403_FORBIDDEN)
        pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
        valor = request.data.get('em_cotacao')
        if not isinstance(valor, bool):
            return Response({'erro': 'informe em_cotacao: true ou false'}, status=status.HTTP_400_BAD_REQUEST)
        if valor:
            try:
                regra.marcar(pedido, request.user)
            except regra.ErroCotacao as e:
                return Response({'erro': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        else:
            # Tirar de cotação pelo botão NÃO imprime (2026-12-07, NF 152951): quem tira não é o
            # conferente, e a etiqueta ia direto para a impressora dele. Ela fica liberada e a
            # pessoa imprime pelo botão Etiqueta, escolhendo a impressora. Nada do que vier
            # depois (beats, carta automática dos volumes) imprime sozinho também —
            # `impressao.services.escolha_de_quem_corrigiu` lê o log `cotacao_encerrada`.
            regra.encerrar(pedido, request.user, regra.MOTIVO_MANUAL)
        from apps.impressao.services import aguarda_primeira_etiqueta, motivo_bloqueio
        return Response({
            'id': pedido.id, 'em_cotacao': pedido.em_cotacao,
            'codtra': pedido.codtra, 'transportadora': pedido.transportadora,
            'etiqueta_bloqueio': motivo_bloqueio(pedido),
            # Conferido que ainda não teve a 1ª etiqueta: a tela manda imprimir pelo botão
            'etiqueta_aguardando': aguarda_primeira_etiqueta(pedido),
        })

    # ------------------------------------------------------------------
    # Devolução (2026-12-01): nota que vai ser devolvida — a conferência para. Só no Separa.
    # `{devolucao: true, motivo?}` marca; `{devolucao: false}` desfaz (volta à situação
    # anterior). Regra em apps/pedidos/devolucao.py.
    # ------------------------------------------------------------------
    @action(detail=True, methods=['post'])
    def devolucao(self, request, pk=None):
        from . import devolucao as regra
        if request.user.perfil not in regra.PERFIS:
            return Response({'erro': 'restrito aos supervisores'}, status=status.HTTP_403_FORBIDDEN)
        pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
        valor = request.data.get('devolucao')
        if not isinstance(valor, bool):
            return Response({'erro': 'informe devolucao: true ou false'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            if valor:
                pedido = regra.marcar(pedido, request.user, str(request.data.get('motivo') or ''))
            else:
                pedido = regra.desfazer(pedido, request.user)
        except regra.ErroDevolucao as e:
            return Response({'erro': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': pedido.id, 'status': pedido.status, 'status_label': pedido.get_status_display()})

    # ------------------------------------------------------------------
    # Conferido fora do Separa (2026-12-03): o galpão conferiu sem o Separa. Só no Separa.
    # Detalhe `{conferido_fora: true, motivo?}` marca / `{conferido_fora: false}` desfaz;
    # lote `POST /api/pedidos/conferido_fora/` `{ids, motivo?}` marca vários.
    # Sup. Pátio e admin. Regra em apps/pedidos/conferido_fora.py.
    # ------------------------------------------------------------------
    @action(detail=True, methods=['post'], url_path='conferido_fora')
    def conferido_fora(self, request, pk=None):
        from . import conferido_fora as regra
        if request.user.perfil not in regra.PERFIS:
            return Response({'erro': 'restrito ao Sup. Pátio e ao admin'}, status=status.HTTP_403_FORBIDDEN)
        pedido = get_object_or_404(pedidos_de(request.user), pk=pk)
        valor = request.data.get('conferido_fora')
        if not isinstance(valor, bool):
            return Response({'erro': 'informe conferido_fora: true ou false'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            if valor:
                pedido = regra.marcar(pedido, request.user, str(request.data.get('motivo') or ''))
            else:
                pedido = regra.desfazer(pedido, request.user)
        except regra.ErroConferidoFora as e:
            return Response({'erro': str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'id': pedido.id, 'status': pedido.status, 'status_label': pedido.get_status_display()})

    @action(detail=False, methods=['post'], url_path='conferido_fora')
    def conferido_fora_lote(self, request):
        from . import conferido_fora as regra
        if request.user.perfil not in regra.PERFIS:
            return Response({'erro': 'restrito ao Sup. Pátio e ao admin'}, status=status.HTTP_403_FORBIDDEN)
        ids = request.data.get('ids')
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
            return Response({'erro': 'informe ids: lista de números'}, status=status.HTTP_400_BAD_REQUEST)
        if len(ids) > regra.LOTE_MAX:
            return Response({'erro': f'no máximo {regra.LOTE_MAX} de uma vez'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(regra.marcar_lote(list(dict.fromkeys(ids)), request.user, str(request.data.get('motivo') or '')))

    # ------------------------------------------------------------------
    # Devolver para Vendas pelo Pátio (2026-12-03): Selecionado ou Atribuído sem volume → Pendente.
    # `POST /api/pedidos/devolver_vendas/` `{ids, motivo?}`. Sup. Pátio e admin.
    # Regra em apps/pedidos/devolver_vendas.py.
    # ------------------------------------------------------------------
    @action(detail=False, methods=['post'], url_path='devolver_vendas')
    def devolver_vendas(self, request):
        from . import devolver_vendas as regra
        if request.user.perfil not in regra.PERFIS:
            return Response({'erro': 'restrito ao Sup. Pátio e ao admin'}, status=status.HTTP_403_FORBIDDEN)
        ids = request.data.get('ids')
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
            return Response({'erro': 'informe ids: lista de números'}, status=status.HTTP_400_BAD_REQUEST)
        if len(ids) > regra.LOTE_MAX:
            return Response({'erro': f'no máximo {regra.LOTE_MAX} de uma vez'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(regra.devolver_lote(list(dict.fromkeys(ids)), request.user, str(request.data.get('motivo') or '')))

    @action(detail=False, methods=['get'])
    def localizar(self, request):
        q = request.query_params.get('q', '').strip()
        if not q.isdigit():
            return Response([])
        numero = str(int(q))
        docs = (
            pedidos_de(request.user).filter(
                Q(numero_externo=numero) | Q(nf_numero=numero) | Q(pedidos_origem__contains=[numero]),
            )
            .exclude(status__in=('faturado', 'aguardando_etiquetar', 'concluido'))  # escopo antigo congelado
            .select_related('conferente', 'sequencia')
            .order_by('-criado_em')[:5]
        )
        return Response([_localizacao(p, numero) for p in docs])

    # ------------------------------------------------------------------
    # Lista de notas colada (2026-11-13): o setor que fatura manda a relação das NFs e o
    # Sup. Vendas procurava uma a uma na busca. Agora cola a lista (ou abre o .txt) e o
    # sistema acha cada número — no Separa e, quando não está aqui, no Senior na hora
    # (`importar_nf`, mesma regra do sync: faturamento de pedido em conferência vira
    # vínculo, o resto vira documento Pendente). O botão "Buscar no Senior" da busca vazia
    # usa o mesmo endpoint com um número só. Só a lista pede o Senior — a busca normal
    # não, para não importar nota a cada número digitado pela metade.
    # ------------------------------------------------------------------
    @action(detail=False, methods=['post'])
    def buscar_lote(self, request):
        # `para` (2026-11-16): 'vendas' (default) — Sup. Vendas, o que falta vem do Senior;
        # 'patio' — Sup. Pátio cola a lista para montar a sequência: só o que já está no
        # Separa (o que não está nem foi enviado por Vendas, então não há o que sequenciar).
        para = (request.data.get('para') or 'vendas').strip()
        if para == 'vendas':
            perfis, consultar_senior, restrito = ('supervisor_vendas', 'admin'), True, 'Supervisor de Vendas'
        elif para == 'patio':
            perfis, consultar_senior, restrito = ('supervisor_patio', 'admin'), False, 'Supervisor de Pátio'
        elif para == 'consulta':
            # 2026-11-26: a lista colada só FILTRA a tela (Conferidos, Embarcados, Não conformes…).
            # Vale para os dois supervisores e não vai ao Senior — é só "onde estão estas notas".
            perfis, consultar_senior, restrito = ('supervisor_vendas', 'supervisor_patio', 'admin'), False, 'supervisor'
        else:
            return Response({'erro': "para deve ser 'vendas', 'patio' ou 'consulta'"}, status=status.HTTP_400_BAD_REQUEST)
        if request.user.perfil not in perfis:
            return Response({'erro': f'restrito ao {restrito}'}, status=status.HTTP_403_FORBIDDEN)
        brutos = request.data.get('numeros')
        if not isinstance(brutos, list) or not brutos:
            return Response({'erro': 'numeros (lista) obrigatório'}, status=status.HTTP_400_BAD_REQUEST)

        numeros, invalidos, vistos = [], [], set()
        for bruto in brutos:
            s = str(bruto).strip()
            if not s:
                continue
            if not s.isdigit():
                invalidos.append(s)
                continue
            n = str(int(s))
            if n not in vistos:
                vistos.add(n)
                numeros.append(n)
        if len(numeros) > LOTE_MAX:
            return Response({'erro': f'no máximo {LOTE_MAX} números por vez'}, status=status.HTTP_400_BAD_REQUEST)

        from apps.senior.tasks import importar_nf  # lazy: tasks importa models de vários apps
        from apps.core.empresas import empresas_de, empresas_lidas_de
        if consultar_senior:
            # Só traz do Senior nota de empresa lida que o usuário enxerga (2026-12-18).
            consultar_senior = bool(empresas_lidas_de(request.user))

        resultados, senior_consultadas, senior_falhou = [], 0, False
        for numero in numeros:
            docs = _documentos_do_numero(numero, request.user)
            origem = 'separa' if docs else 'nenhum'
            if not docs and consultar_senior and not senior_falhou:
                senior_consultadas += 1
                try:
                    importar_nf(numero, empresas=empresas_de(request.user))
                except Exception:
                    # Oracle fora: não insistir nos próximos (cada um esperaria o timeout)
                    logger.exception('buscar_lote: falha ao consultar a NF no Senior', extra={'nf': numero})
                    senior_falhou = True
                else:
                    docs = _documentos_do_numero(numero, request.user)
                    if docs:
                        origem = 'senior'
            resultados.append({
                'numero': numero, 'origem': origem,
                'documentos': [_linha_lote(p, numero) for p in docs],
            })
        logger.info(
            'buscar_lote: %d número(s), %d consultado(s) no Senior', len(numeros), senior_consultadas,
            extra={'usuario': request.user.username, 'senior_falhou': senior_falhou, 'para': para},
        )
        return Response({
            'resultados': resultados, 'invalidos': invalidos,
            'senior_consultadas': senior_consultadas, 'senior_falhou': senior_falhou,
        })

    # ------------------------------------------------------------------
    # Sup. Vendas — seleção em lote (Pendente → Selecionado)
    # ------------------------------------------------------------------
    @action(detail=False, methods=['post'])
    def selecionar(self, request):
        if request.user.perfil not in ('supervisor_vendas', 'admin'):
            return Response(
                {'erro': 'restrito ao Supervisor de Vendas'},
                status=status.HTTP_403_FORBIDDEN,
            )

        ids = request.data.get('pedido_ids') or []
        if not isinstance(ids, list) or not ids:
            return Response({'erro': 'pedido_ids obrigatório'}, status=status.HTTP_400_BAD_REQUEST)

        agora = timezone.now()
        qs = pedidos_de(request.user).filter(pk__in=ids, status=Pedido.Status.PENDENTE)
        # Faturamento parcial (2026-11-05): o pedido e a NF que saiu dele não vão os dois
        # para a conferência — seria conferir a mesma mercadoria duas vezes.
        conflitos = []
        docs = list(qs)
        pedidos_no_lote = {d.numero_externo for d in docs if d.tipo == Pedido.Tipo.PEDIDO}
        juntos = {n for d in docs if d.tipo == Pedido.Tipo.NOTA_FISCAL for n in d.pedidos_origem or []} & pedidos_no_lote
        for doc in docs:
            junto = (doc.numero_externo in juntos if doc.tipo == Pedido.Tipo.PEDIDO
                     else bool(juntos & set(doc.pedidos_origem or [])))
            motivo = ('pedido e NF dele marcados juntos — escolha um dos dois' if junto
                      else conflito_conferencia_dupla(doc))
            if motivo:
                conflitos.append({'id': doc.id, 'numero': doc.numero_externo, 'tipo': doc.tipo, 'motivo': motivo})
        if conflitos:
            qs = qs.exclude(pk__in=[c['id'] for c in conflitos])
        atualizados = list(qs.values_list('id', flat=True))
        qs.update(
            status=Pedido.Status.SELECIONADO,
            selecionado_em=agora,
            selecionado_por=request.user,
        )
        for pid in atualizados:
            PedidoLog.objects.create(
                pedido_id=pid, usuario=request.user,
                acao='pedido_selecionado', payload={},
            )

        ignorados = [i for i in ids if i not in atualizados]
        return Response({'selecionados': atualizados, 'ignorados': ignorados, 'conflitos': conflitos})

    # ------------------------------------------------------------------
    # Sup. Pátio — DESATIVADO na Fase 3: atribuição agora é por sequência
    # (POST /api/sequencias/<id>/atribuir/). Mantido só para responder claro.
    # ------------------------------------------------------------------
    @action(detail=False, methods=['post'])
    def atribuir(self, request):
        return Response(
            {'erro': 'atribuição direta desativada — monte uma sequência e use /api/sequencias/<id>/atribuir/'},
            status=status.HTTP_410_GONE,
        )

    @action(detail=True, methods=['post'])
    def finalizar_separacao(self, request, pk=None):
        # LEGADO (escopo antigo) — nome do action preservado para manter a URL congelada
        pedido = self.get_object()

        if pedido.status != Pedido.Status.PENDENTE:
            return Response(
                {'erro': f'Pedido está com status "{pedido.status}", esperado "pendente"'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        endereco = request.data.get('endereco', '').strip().upper()
        if not endereco:
            return Response({'erro': 'endereço obrigatório'}, status=status.HTTP_400_BAD_REQUEST)

        itens_pendentes = [
            i for i in pedido.itens.all()
            if i.status == PedidoItem.Status.OK and i.qtd_separada < i.qtd_pedida
        ]
        if itens_pendentes:
            return Response(
                {'erro': f'{len(itens_pendentes)} item(ns) pendentes de conferência'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pedido.endereco_fisico = endereco
        pedido.conferente = request.user
        pedido.conferido_em = timezone.now()
        pedido.status = Pedido.Status.CONFERINDO
        pedido.save()

        from apps.senior.tasks import enviar_embalagem
        enviar_embalagem.delay(pedido.id)

        PedidoLog.objects.create(
            pedido=pedido, usuario=request.user,
            acao='separacao_finalizada',
            payload={'endereco': endereco},
        )
        return Response(PedidoSerializer(pedido).data)
