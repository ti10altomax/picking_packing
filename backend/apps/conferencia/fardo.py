"""Volume fechado da fábrica lido pela OP (2026-11-05).

O volume chega lacrado com a etiqueta da OP do Sisplan (só dígitos, sem tamanho fixo — sempre
menos de 13, que é o tamanho do EAN). A TI publicou a view
`REPORTS.USU_OP_PRODUTOS` (OP, CODPRO, CODBAR, TAM, QTD) com o que vai dentro. Bipar a OP
na conferência compara o volume inteiro com o que ainda falta no documento:

- bateu  → cria um volume "OP N" já fechado, com os itens lançados;
- não bateu (produto fora do documento ou mais do que falta) → bloqueia tudo e não lança
  nada, porque volume lacrado não se divide;
- OP já lida em outro volume → bloqueia, a não ser que o documento de lá esteja Cancelado ou
  em Devolução (`STATUS_LIBERAM_OP`): a mercadoria voltou a estar livre.

Caixa ou fardo (2026-11-09): nem toda OP é fardo. O tipo sai do produto — posições 4-5 do
CODPRO em RP ou AL = fardo, o resto = caixa (regra da TI, `tipo_volume_da_op`). Basta o
primeiro item da OP: um volume nunca mistura os dois tipos.

Embalagem (2026-12-01, pedido do usuário): o volume da OP recebe sozinho a embalagem do Senior
do primeiro produto da OP (E075DER.CODEMB pelo espelho `EmbalagemDerivacao`) — a cotação de
frete passa a ver as medidas dele em Conferidos. Produto sem embalagem cadastrada → volume sem
embalagem, como antes. O tipo continua vindo da regra RP/AL.

Casamento: o CODBAR da OP com o código de barras do item (`PedidoItem.ean`, que já é o
efetivo: CODBAR → CODGTN → CODBAR do tamanho base — ver `senior.tasks.codigo_barras`); sem
código no item, produto + tamanho (G1/G2/G60 → G).

Uma OP, uma derivação (2026-12-10, reclamação recebida pelo usuário): G1 e G2 têm a mesma barra
(a do tamanho G) e a view só diz "G", então a barra sozinha acha as duas linhas da nota. Até
aqui o fardo enchia a primeira e passava para a próxima — o volume ficava com P1 e P2 misturados
(notas 149929 e 152343) e o fardo 2 era aceito inteiro numa nota que só pede o fardo 1 (153847).
Agora (`_distribuir`):

- produto com fardo cadastrado (`FardoComposicao`, Django Admin): as quantidades por tamanho da
  OP dizem QUAL fardo é (1 = P1-M1-G1-GG1, 2 = P2-M2-G2-GG2) e a OP só entra nas derivações
  dele. A nota só pede o outro fardo → recusa (`outro_fardo`), nada é lançado;
- sem cadastro: a OP inteira vai para uma família de derivação só (a primeira em que cabe
  inteira). Só quando não cabe em nenhuma sozinha vale a regra antiga (enche uma e passa para a
  outra), com `derivacoes_misturadas` no log.
"""
import logging
import re
from collections import OrderedDict

from django.db import models, transaction
from django.utils import timezone
from rest_framework import status as http_status

from apps.pedidos.models import Pedido, PedidoItem, PedidoLog, Volume, VolumeItem

logger = logging.getLogger(__name__)

# Sem tamanho fixo (a numeração vai crescer); sempre menor que os 13 dígitos do EAN.
RE_OP = re.compile(r'^\d{1,12}$')


class FardoErro(Exception):
    def __init__(self, resultado, mensagem, status=http_status.HTTP_409_CONFLICT, **dados):
        super().__init__(mensagem)
        self.resultado = resultado
        self.mensagem = mensagem
        self.status = status
        self.dados = dados


def _texto(v) -> str:
    if v is None:
        return ''
    if isinstance(v, (int, float)) or type(v).__name__ == 'Decimal':
        return str(int(v))
    return str(v).strip()


def _tamanho_base(codder: str) -> str:
    return re.sub(r'\d+$', '', codder or '')


# Famílias de produto que saem em fardo (posições 4-5 do CODPRO); o resto vai em caixa.
FAMILIAS_FARDO = ('RP', 'AL')


def tipo_volume_da_op(codpro) -> str:
    """Caixa ou fardo pelo CODPRO do (primeiro) item da OP — mesma regra do SQL da TI:
    `CASE WHEN substr(codpro, 4, 2) IN ('RP', 'AL') THEN 'FARDO' ELSE 'CAIXA' END`."""
    return Volume.Tipo.FARDO if _texto(codpro)[3:5].upper() in FAMILIAS_FARDO else Volume.Tipo.CAIXA


def buscar_op(op: str) -> list[dict]:
    """Linhas da OP na view, somadas por código de barras. Erro de Oracle sobe."""
    from apps.senior.oracle import QUERY_OP_PRODUTOS, fetch

    agrupado: OrderedDict[str, dict] = OrderedDict()
    for r in fetch(QUERY_OP_PRODUTOS, [op]):
        codbar = _texto(r.get('codbar'))
        codpro = _texto(r.get('codpro'))
        tam = _texto(r.get('tam'))
        try:
            qtd = int(r.get('qtd') or 0)
        except (TypeError, ValueError):
            qtd = 0
        if qtd <= 0:
            continue
        chave = codbar if codbar.strip('0') else f'{codpro}|{tam}'
        linha = agrupado.setdefault(chave, {'codbar': codbar, 'codpro': codpro, 'tam': tam, 'qtd': 0})
        linha['qtd'] += qtd
    return list(agrupado.values())


def _candidatos(itens, linha):
    codbar = linha['codbar']
    return [
        i for i in itens
        if (codbar and i.ean == codbar)
        or (i.codpro == linha['codpro'] and _tamanho_base(i.codder) == linha['tam'])
    ]


def _sufixo(codder: str) -> str:
    """O número no fim da derivação: G1 → '1', GG2 → '2', G → ''."""
    m = re.search(r'\d+$', codder or '')
    return m.group() if m else ''


def _fardo_da_op(linhas):
    """Qual fardo cadastrado (`FardoComposicao`) esta OP é: aquele cujas quantidades por tamanho
    são as da OP. Devolve (fardo, derivações dos outros fardos do produto); fardo =
    {'grupo', 'derivacoes': [codder, …]} ou None (produto sem cadastro, OP com mais de um
    produto, quantidades que não batem com nenhum ou batem com mais de um)."""
    from apps.pedidos.models import FardoComposicao

    codpros = {l['codpro'] for l in linhas}
    if len(codpros) != 1:
        return None, set()
    da_op: dict[str, int] = {}
    for l in linhas:
        da_op[l['tam']] = da_op.get(l['tam'], 0) + l['qtd']

    iguais, todas = [], []
    for comp in FardoComposicao.objects.filter(codpro=codpros.pop(), ativo=True).prefetch_related('itens'):
        derivacoes = [(i.codder, i.quantidade) for i in comp.itens.all()]
        por_tam: dict[str, int] = {}
        for codder, qtd in derivacoes:
            por_tam[_tamanho_base(codder)] = por_tam.get(_tamanho_base(codder), 0) + qtd
        todas.append((comp.grupo, [d for d, _ in derivacoes]))
        if por_tam == da_op or dict(derivacoes) == da_op:
            iguais.append(todas[-1])
    if len(iguais) != 1:
        return None, set()
    grupo, derivacoes = iguais[0]
    outras = {d for g, ds in todas if g != grupo for d in ds} - set(derivacoes)
    return {'grupo': grupo, 'derivacoes': derivacoes}, outras


def _cabe(distribuicao) -> bool:
    """A OP inteira cabe nestes candidatos? Conta numa cópia das quantidades livres."""
    livre: dict[int, int] = {}
    for linha, cands in distribuicao:
        falta = linha['qtd']
        for i in cands:
            livre.setdefault(i.id, max(i.qtd_pedida - i.qtd_separada, 0))
            q = min(livre[i.id], falta)
            livre[i.id] -= q
            falta -= q
        if falta:
            return False
    return True


def _distribuir(itens, linhas):
    """Para cada linha da OP, os itens do documento que podem recebê-la — de UMA derivação só
    quando a barra é a mesma em duas (G1 e G2). Devolve (fardo, [(linha, candidatos, pede)]):
    `pede` vem preenchido (derivações da nota) quando a linha só casa com itens de OUTRO fardo
    cadastrado — a OP não é deste documento, mesmo com a barra batendo."""
    todos = [(linha, _candidatos(itens, linha)) for linha in linhas]
    fardo, de_outros_fardos = _fardo_da_op(linhas)

    if fardo:
        saida = []
        for linha, cands in todos:
            proprios = [i for i in cands if i.codder in fardo['derivacoes']]
            # derivação fora de qualquer fardo cadastrado (a peça solta, "G"): como sempre foi,
            # depois das derivações do próprio fardo
            livres = [i for i in cands if i.codder not in de_outros_fardos and i not in proprios]
            if proprios or livres or not cands:
                saida.append((linha, proprios + livres, None))
            else:
                saida.append((linha, [], sorted({i.codder for i in cands})))
        return fardo, saida

    # Sem cadastro: a OP inteira numa família de derivação só, se couber em alguma
    sufixos = sorted({_sufixo(i.codder) for _, cands in todos if len(cands) > 1 for i in cands})
    if len(sufixos) > 1:
        for s in sufixos:
            tentativa = []
            for linha, cands in todos:
                da_familia = [i for i in cands if _sufixo(i.codder) == s]
                tentativa.append((linha, da_familia if len(cands) > 1 and da_familia else cands))
            if _cabe(tentativa):
                return None, [(linha, cands, None) for linha, cands in tentativa]
    return None, [(linha, cands, None) for linha, cands in todos]


# Documento nestas situações não segura mais a OP: a mercadoria voltou a estar livre no galpão
# e o volume pode entrar em outra nota. Cancelado desde o começo; Devolução desde 2026-12-07
# (pedido do usuário — OP de nota devolvida não entrava em nota nova).
STATUS_LIBERAM_OP = (Pedido.Status.CANCELADO, Pedido.Status.DEVOLUCAO)


def _op_em_uso(op: str):
    return (
        Volume.objects.filter(op=op)
        .exclude(pedido__status__in=STATUS_LIBERAM_OP)
        .select_related('pedido')
        .first()
    )


def ops_em_outro_documento(pedido: Pedido) -> list[tuple[str, str]]:
    """[(op, número do outro documento)] das OPs deste documento que já foram lidas em outro
    que continua valendo (nem Cancelado nem Devolução). É o que impede desfazer a devolução:
    a mesma caixa ficaria em duas notas. Trava as linhas dos volumes de OP deste documento —
    chamar dentro de transação (a leitura da OP trava as mesmas linhas, ver `ler_fardo`)."""
    ops = list(
        Volume.objects.select_for_update().filter(pedido=pedido).exclude(op='')
        .order_by('id').values_list('op', flat=True)
    )
    if not ops:
        return []
    outros = (
        Volume.objects.filter(op__in=ops)
        .exclude(pedido=pedido)
        .exclude(pedido__status__in=STATUS_LIBERAM_OP)
        .order_by('op')
        .values_list('op', 'pedido__numero_externo', 'pedido__empresa_id')
    )
    # uma linha por OP; documento de outra empresa não tem o número mostrado (2026-12-17)
    return list({op: (numero if empresa_id == pedido.empresa_id else 'de outra empresa')
                 for op, numero, empresa_id in outros}.items())


def ler_fardo(pedido: Pedido, op, user):
    """Lança o fardo da OP no pedido (status Em conferência). Devolve (volume, lançados)."""
    op = _texto(op)
    if not RE_OP.match(op):
        raise FardoErro('op_invalida', 'código de OP inválido (só dígitos, menos de 13)', http_status.HTTP_400_BAD_REQUEST)

    usado = _op_em_uso(op)
    if usado:
        mesmo = usado.pedido_id == pedido.id
        if usado.pedido.empresa_id != pedido.empresa_id:
            # a caixa é uma só: continua bloqueada, mas o documento de outra empresa não é
            # mostrado a quem está conferindo este (2026-12-17)
            raise FardoErro('op_ja_lida', 'esta OP já foi lida em um documento de outra empresa',
                            numero=None, mesmo_documento=False)
        raise FardoErro(
            'op_ja_lida',
            'esta OP já foi lida neste documento' if mesmo
            else f'esta OP já foi lida no documento {usado.pedido.numero_externo}',
            numero=usado.pedido.numero_externo, mesmo_documento=mesmo,
        )

    try:
        linhas = buscar_op(op)
    except Exception as e:
        logger.error('falha ao consultar a OP no Oracle', extra={'pedido': pedido.id, 'op': op, 'erro': str(e)})
        raise FardoErro('oracle_indisponivel', 'não foi possível consultar a OP agora — tente de novo',
                        http_status.HTTP_503_SERVICE_UNAVAILABLE)
    if not linhas:
        raise FardoErro('op_nao_encontrada', f'OP {op} não encontrada', http_status.HTTP_404_NOT_FOUND)

    with transaction.atomic():
        itens = list(
            pedido.itens.select_for_update()
            .filter(status=PedidoItem.Status.OK)
            .order_by('sku', 'id')
        )
        # Volumes que já têm esta OP (em nota cancelada ou devolvida): travados para a leitura
        # não cruzar com um "Desfazer devolução" da nota de onde a OP está saindo.
        list(Volume.objects.select_for_update().filter(op=op).order_by('id').values_list('id', flat=True))
        if _op_em_uso(op):  # leitura simultânea em outro coletor (ou devolução desfeita agora)
            raise FardoErro('op_ja_lida', 'esta OP acabou de ser lida em outro coletor')
        # Rastro: de que nota (cancelada ou devolvida) este volume está vindo
        antes = [
            {'numero': n, 'status': s}
            for n, s in Volume.objects.filter(op=op, pedido__status__in=STATUS_LIBERAM_OP)
            .exclude(pedido=pedido).values_list('pedido__numero_externo', 'pedido__status')
        ]

        plano, divergencias, misturadas = [], [], False
        fardo, distribuicao = _distribuir(itens, linhas)
        for linha, cands, pede in distribuicao:
            restante = sum(max(i.qtd_pedida - i.qtd_separada, 0) for i in cands)
            if pede:   # a barra bate, mas a nota pede o outro fardo do produto (G1 × G2)
                divergencias.append({**linha, 'restante': 0, 'motivo': 'outro_fardo', 'fardo': fardo['grupo'],
                                     'fardo_derivacoes': fardo['derivacoes'], 'documento_pede': pede})
                continue
            if not cands:
                divergencias.append({**linha, 'restante': 0, 'motivo': 'fora_do_documento'})
                continue
            if linha['qtd'] > restante:
                divergencias.append({**linha, 'restante': restante, 'motivo': 'excede'})
                continue
            falta = linha['qtd']
            usados = 0
            for i in cands:
                livre = i.qtd_pedida - i.qtd_separada
                if livre <= 0 or not falta:
                    continue
                q = min(livre, falta)
                plano.append((i, q))
                i.qtd_separada += q  # para o próximo cálculo dentro desta OP
                falta -= q
                usados += 1
            misturadas = misturadas or usados > 1

        if not divergencias:
            return _lancar(pedido, op, plano, user, tipo_volume_da_op(linhas[0]['codpro']),
                           embalagem=_embalagem_do_primeiro(plano), reaproveitada_de=antes,
                           rastro={**({'fardo_cadastrado': fardo['grupo']} if fardo else {}),
                                   **({'derivacoes_misturadas': True} if misturadas else {})})

    # fora da transação (que só travou os itens) para o rastro ficar gravado
    PedidoLog.objects.create(
        pedido=pedido, usuario=user, acao='fardo_op_divergente',
        payload={'op': op, 'divergencias': divergencias},
    )
    outro = next((d for d in divergencias if d['motivo'] == 'outro_fardo'), None)
    mensagem = (
        f"esta OP é do fardo {outro['fardo']} ({', '.join(outro['fardo_derivacoes'])}) — o documento pede outra derivação"
        if outro else 'a OP não confere com o documento'
    )
    raise FardoErro('fardo_divergente', mensagem, divergencias=divergencias)


def _embalagem_do_primeiro(plano):
    """Embalagem (ativa) do item do documento que recebeu o primeiro produto da OP; None sem
    cadastro. Nunca impede a leitura da OP."""
    if not plano:
        return None
    from apps.pedidos.embalagens import sugestoes
    from apps.pedidos.models import Embalagem
    try:
        item = plano[0][0]
        codemb = sugestoes([item]).get(item.id)
        return Embalagem.objects.filter(codigo=codemb, ativa=True).first() if codemb else None
    except Exception:
        logger.exception('OP: falha ao achar a embalagem do produto')
        return None


def _lancar(pedido, op, plano, user, tipo=Volume.Tipo.FARDO, embalagem=None, reaproveitada_de=None, rastro=None):
    """Dentro da transação de `ler_fardo`: volume fechado (caixa ou fardo, pelo produto) +
    lançamentos + rastro."""
    volume = Volume.objects.create(
        pedido=pedido, tipo=tipo, identificador=f'OP {op}', op=op,
        criado_por=user, fechado_em=timezone.now(), embalagem=embalagem,
    )
    lancados = []
    for item, q in plano:
        VolumeItem.objects.create(volume=volume, pedido_item=item, qtd=q)
        PedidoItem.objects.filter(pk=item.pk).update(qtd_separada=models.F('qtd_separada') + q)
        lancados.append({'item_id': item.id, 'sku': item.sku, 'qtd': q})
    PedidoLog.objects.create(
        pedido=pedido, usuario=user, acao='fardo_op_lido',
        payload={'op': op, 'volume_id': volume.id, 'tipo': tipo, 'itens': lancados,
                 'embalagem': embalagem.descricao if embalagem else None,
                 **({'reaproveitada_de': reaproveitada_de} if reaproveitada_de else {}),
                 **(rastro or {})},
    )
    return volume, lancados


def desfazer_fardo(pedido: Pedido, volume: Volume, user):
    """Apaga o volume da OP e devolve as quantidades aos itens."""
    with transaction.atomic():
        devolvidos = []
        for vi in volume.itens.select_related('pedido_item'):
            PedidoItem.objects.filter(pk=vi.pedido_item_id).update(
                qtd_separada=models.Case(
                    models.When(qtd_separada__gte=vi.qtd, then=models.F('qtd_separada') - vi.qtd),
                    default=0,
                ),
            )
            devolvidos.append({'item_id': vi.pedido_item_id, 'sku': vi.pedido_item.sku, 'qtd': vi.qtd})
        op, volume_id = volume.op, volume.id
        volume.delete()
        PedidoLog.objects.create(
            pedido=pedido, usuario=user, acao='fardo_op_desfeito',
            payload={'op': op, 'volume_id': volume_id, 'itens': devolvidos},
        )
