"""Notas do e-commerce para o conferente escolher na tela (2026-12-30).

Na empresa do e-commerce (`Empresa.entrada_marketplace`) o conferente não tem a nota na mão:
em vez de bipar o DANFE, ele filtra por **marketplace → família → marca** (ex.: Shopee → cueca
→ Reebok) e toca numa nota. A lista junta as notas livres de **todas** as sequências dessas
empresas — a trava de sequência não vale para elas (ver `views._trava_para_pegar`).

Regras:
- livre = a mesma de "Disponíveis na sequência": Selecionada, sem conferente, em sequência e
  já com a etiqueta do marketplace baixada (`aguardando_etiqueta` falso);
- a nota entra no filtro de família/marca quando ALGUM item dela é daquela família e marca;
- **as notas com um tipo só de mercadoria vêm primeiro** (uma família + marca); as misturadas
  vêm depois, marcadas `mista`. Dentro de cada grupo (pedido do usuário em 30/12, com o SQL de
  um relatório como modelo: `GROUP BY codpro, codder … ORDER BY SUM(qtdfat) DESC`), **primeiro
  as notas do produto com mais peças esperando nas notas do filtro** — produto = SKU, código
  + tamanho: CUECA001-G e CUECA001-P são dois. As notas do mesmo produto ficam juntas, a que
  pede mais peças dele primeiro, depois a mais antiga; empate entre produtos = pelo código.
  A nota com dois produtos aparece uma vez, no dela que tem mais peças esperando. A soma é
  refeita a cada chamada, e por isso (escolha minha) **o produto da última nota que o
  conferente pegou hoje fica no alto enquanto tiver nota livre** (`_produtos_em_andamento`):
  sem isso, com dois produtos de soma parecida, a lista trocaria de produto a cada nota pega;
- a tela recebe no máximo `LIMITE_NOTAS` notas, com até `ITENS_NO_CARTAO` linhas de produto em
  cada (sequência pode ter mais de mil documentos — nenhuma lista manda tudo com itens);
- as contagens dos botões seguem a escolha de cima: famílias dentro do marketplace escolhido,
  marcas dentro do marketplace e da família.

Família e marca vêm da cópia do cadastro do Senior (`apps/pedidos/classes_produto.py`). Produto
ainda sem cópia aparece como "Sem família" e a tela pede a sincronia (sem esperar o Senior).
"""
from django.db.models import Count, Q, Subquery
from django.utils import timezone

from apps.core.empresas import empresas_marketplace_de, pedidos_de
from apps.marketplace.models import EnvioMarketplace
from apps.pedidos import classes_produto
from apps.pedidos.models import Pedido, PedidoItem, ProdutoClasse

LIMITE_NOTAS = 50
ITENS_NO_CARTAO = 3
# trava de segurança: quantas notas livres a conta olha de uma vez (o dia tem ~100 a 150)
MAX_NOTAS_LIDAS = 3000

# "sem valor" nos filtros (nota sem marketplace identificado; produto sem família ou marca)
SEM = '_'

_CANAIS = {valor: rotulo for valor, rotulo in EnvioMarketplace.Canal.choices if valor}


def _nome(texto: str) -> str:
    """'POLO WEAR' → 'Polo Wear' (o Senior guarda tudo em maiúsculas)."""
    return ' '.join(p.capitalize() for p in str(texto or '').split())


def livres(user, empresas=None):
    """Notas das empresas do marketplace que o conferente pode pegar agora, ou None quando ele
    não enxerga nenhuma empresa dessas (a tela dele não muda)."""
    empresas = empresas_marketplace_de(user) if empresas is None else empresas
    if not empresas:
        return None
    return pedidos_de(user).filter(
        empresa_id__in=empresas, status=Pedido.Status.SELECIONADO, conferente__isnull=True,
        aguardando_etiqueta=False, sequencia__isnull=False,
    )


def _produtos_em_andamento(user, empresas) -> set:
    """SKUs da última nota do e-commerce que este conferente pegou HOJE. As notas livres que
    têm um deles ficam no alto da lista enquanto houver alguma: sem
    isso o produto que acabou de perder uma peça cairia para baixo de outro com a mesma
    quantidade esperando e a lista trocaria de produto a cada nota pega. Só vale no dia (no dia
    seguinte a lista começa pela regra pura) e não muda nada quando as notas dele acabam."""
    hoje = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    ultima = (pedidos_de(user).filter(conferente=user, empresa_id__in=empresas, atribuido_em__gte=hoje)
              .order_by('-atribuido_em', '-id').values('id')[:1])
    return set(PedidoItem.objects.filter(pedido_id__in=Subquery(ultima)).values_list('sku', flat=True))


def _limpo(valor) -> str:
    return str(valor or '').strip()[:20]


def _carregar(qs):
    """As notas livres com as linhas de produto já classificadas (família e marca da cópia do
    Senior). Devolve `(notas, faltam)`; `faltam` = algum produto ainda sem cópia (a sincronia
    foi pedida). Usada pela tela do conferente e pelo relatório do Pátio."""
    # `values`: nunca carrega o arquivo da etiqueta guardada no envio
    docs = list(
        qs.order_by('criado_em', 'id').values(
            'id', 'tipo', 'numero_externo', 'cliente', 'criado_em',
            'sequencia_id', 'sequencia__numero', 'sequencia__descricao',
            'envio_marketplace__canal', 'envio_marketplace__numero_pedido',
        )[:MAX_NOTAS_LIDAS]
    )
    ids = [d['id'] for d in docs]
    itens_por_doc = {}
    for it in (PedidoItem.objects.filter(pedido_id__in=ids)
               .values('pedido_id', 'sku', 'descricao', 'codpro', 'qtd_pedida').order_by('sku', 'id')):
        itens_por_doc.setdefault(it['pedido_id'], []).append(it)

    codpros = {it['codpro'] for itens in itens_por_doc.values() for it in itens if it['codpro']}
    classes = classes_produto.mapa(codpros)
    faltam = bool(codpros - set(classes))
    if faltam:
        classes_produto.pedir_sincronia()

    notas = []
    for d in docs:
        linhas = []
        for it in itens_por_doc.get(d['id'], []):
            codfam, nomefam, codmar, nomemar = classes.get(it['codpro'], ('', '', '', ''))
            linhas.append({
                'sku': it['sku'], 'descricao': it['descricao'], 'qtd': it['qtd_pedida'],
                'codfam': codfam or SEM, 'familia': _nome(nomefam) or 'Sem família',
                'codmar': codmar or SEM, 'marca': _nome(nomemar) or 'Sem marca',
            })
        notas.append({
            'doc': d,
            'canal': d['envio_marketplace__canal'] or SEM,
            'linhas': linhas,
            'mista': len({(l['codfam'], l['codmar']) for l in linhas}) > 1,
        })
    return notas, faltam


def painel(user, canal='', familia='', marca='') -> dict:
    canal, familia, marca = _limpo(canal), _limpo(familia), _limpo(marca)
    empresas = empresas_marketplace_de(user)
    qs = livres(user, empresas)
    if qs is None:
        return {'ativo': False}

    notas, faltam = _carregar(qs)

    def linhas_do_filtro(n, com_marca=True):
        return [l for l in n['linhas']
                if (not familia or l['codfam'] == familia)
                and (not com_marca or not marca or l['codmar'] == marca)]

    # --- contagens dos botões (cada nível dentro da escolha de cima) ---
    canais, familias, marcas = {}, {}, {}
    for n in notas:
        canais[n['canal']] = canais.get(n['canal'], 0) + 1
        if canal and n['canal'] != canal:
            continue
        for cod, nome in {(l['codfam'], l['familia']) for l in n['linhas']}:
            atual = familias.get(cod, (nome, 0))
            familias[cod] = (atual[0], atual[1] + 1)
        for cod, nome in {(l['codmar'], l['marca']) for l in linhas_do_filtro(n, com_marca=False)}:
            atual = marcas.get(cod, (nome, 0))
            marcas[cod] = (atual[0], atual[1] + 1)

    def opcoes(contagem: dict, escolhido: str, nome_do_escolhido) -> list:
        lista = [{'codigo': cod, 'nome': nome, 'qtd': qtd} for cod, (nome, qtd) in contagem.items()]
        lista.sort(key=lambda o: (-o['qtd'], o['nome']))
        # o filtro guardado continua na tela mesmo quando as notas dele acabaram
        if escolhido and escolhido not in contagem:
            lista.append({'codigo': escolhido, 'nome': nome_do_escolhido(), 'qtd': 0})
        return lista

    def nome_familia():
        if familia == SEM:
            return 'Sem família'
        linha = ProdutoClasse.objects.filter(codfam=familia).values_list('familia', flat=True).first()
        return _nome(linha) or familia

    def nome_marca():
        if marca == SEM:
            return 'Sem marca'
        linha = ProdutoClasse.objects.filter(codmar=marca).values_list('marca', flat=True).first()
        return _nome(linha) or marca

    def nome_canal(cod):
        return 'Sem marketplace' if cod == SEM else _CANAIS.get(cod, cod)

    filtros = {
        'canais': opcoes({c: (nome_canal(c), q) for c, q in canais.items()}, canal, lambda: nome_canal(canal)),
        'familias': opcoes(familias, familia, nome_familia),
        'marcas': opcoes(marcas, marca, nome_marca),
    }

    # --- a lista ---
    filtradas = []
    for n in notas:
        if canal and n['canal'] != canal:
            continue
        do_filtro = linhas_do_filtro(n)
        if (familia or marca) and not do_filtro:
            continue
        filtradas.append((n, do_filtro))

    # Quantas peças de cada produto (SKU = produto + tamanho: CUECA001-G e CUECA001-P são dois)
    # esperam nas notas do filtro. Só contam as linhas que o filtro deixou passar.
    esperando = {}
    for n, do_filtro in filtradas:
        for l in (do_filtro or n['linhas']):
            esperando[l['sku']] = esperando.get(l['sku'], 0) + l['qtd']

    em_andamento = _produtos_em_andamento(user, empresas)

    escolhidas = []
    for n, do_filtro in filtradas:
        # peças de cada produto NESTA nota (a mesma mercadoria em duas linhas soma)
        na_nota = {}
        for l in n['linhas']:
            na_nota[l['sku']] = na_nota.get(l['sku'], 0) + l['qtd']

        def peso(linha, na_nota=na_nota):
            sku = linha['sku']
            return (sku not in em_andamento, -esperando.get(sku, 0), sku, -na_nota[sku])

        # o produto que põe a nota no lugar: o que o conferente está fazendo, senão o dela
        # (do filtro) com mais peças esperando
        do_filtro = sorted(do_filtro, key=peso)
        linhas = sorted(n['linhas'], key=peso)
        ref = (do_filtro or linhas or [None])[0]
        chave = peso(ref) if ref else (True, 0, '', 0)
        escolhidas.append(((n['mista'],) + chave + (n['doc']['criado_em'], n['doc']['id']),
                           n, ref, do_filtro, linhas))
    escolhidas.sort(key=lambda e: e[0])

    saida = []
    for _, n, ref, do_filtro, linhas in escolhidas[:LIMITE_NOTAS]:
        d = n['doc']
        # as linhas do filtro primeiro: é o que o conferente veio buscar
        resto = [l for l in linhas if l not in do_filtro] if (familia or marca) else []
        ordem = (do_filtro + resto) if (familia or marca) else linhas
        saida.append({
            'id': d['id'],
            'tipo': d['tipo'],
            'numero_externo': d['numero_externo'],
            'cliente': d['cliente'],
            'criado_em': d['criado_em'],
            'canal': '' if n['canal'] == SEM else n['canal'],
            'canal_label': nome_canal(n['canal']),
            'pedido_marketplace': d['envio_marketplace__numero_pedido'] or '',
            'sequencia': {'id': d['sequencia_id'], 'numero': d['sequencia__numero'],
                          'descricao': d['sequencia__descricao']},
            'qtd_itens': len(n['linhas']),
            'qtd_pecas': sum(l['qtd'] for l in n['linhas']),
            'mista': n['mista'],
            'familia': ref['familia'] if ref else '',
            'marca': ref['marca'] if ref else '',
            'itens': [{'sku': l['sku'], 'descricao': l['descricao'], 'qtd': l['qtd'],
                       'familia': l['familia'], 'marca': l['marca']} for l in ordem[:ITENS_NO_CARTAO]],
            'itens_a_mais': max(0, len(ordem) - ITENS_NO_CARTAO),
        })

    return {
        'ativo': True,
        'total': len(notas),
        'encontradas': len(escolhidas),
        'filtro': {'canal': canal, 'familia': familia, 'marca': marca},
        'filtros': filtros,
        'notas': saida,
        # produto ainda sem família/marca na cópia: a sincronia foi pedida, aparece em instantes
        'classes_pendentes': faltam,
    }


def relatorio(user) -> dict:
    """Relatório do Pátio para entregar ao conferente do e-commerce (2026-12-30): ele não tem a
    nota na mão, então leva no papel o que vai buscar. O modelo é o SQL que o usuário passou
    (`E140IPV` por `codpro, codder`, da maior soma para a menor): **um bloco por produto** (SKU
    = código + tamanho), com a soma das peças e as notas que pedem aquele produto.

    - as notas são as mesmas da tela do conferente (`livres`), de todas as sequências, sem o
      corte em 50; os produtos saem na ordem da tela sem filtro — a maior soma primeiro, empate
      pelo código — e, dentro do produto, a nota que pede mais peças primeiro, depois a mais
      antiga. Não há "produto em andamento": isso é de cada conferente;
    - **toda peça aparece uma vez**: a nota com dois produtos aparece no bloco de cada um, com a
      quantidade daquele produto e `outros_produtos` > 0 (na tela ela aparece uma vez só, e a
      misturada no fim). Por isso a soma do bloco é a mesma que a tela usa para ordenar;
    - o cliente não vai no papel (é o nome do comprador).
    É um retrato: na tela a soma é refeita a cada nota pega."""
    empresas = empresas_marketplace_de(user)
    qs = livres(user, empresas)
    if qs is None:
        return {'ativo': False}
    notas, faltam = _carregar(qs)

    produtos, canais = {}, {}
    for n in notas:
        d = n['doc']
        canais[n['canal']] = canais.get(n['canal'], 0) + 1
        skus = {l['sku'] for l in n['linhas']}
        for l in n['linhas']:
            p = produtos.setdefault(l['sku'], {
                'sku': l['sku'], 'descricao': l['descricao'], 'familia': l['familia'], 'marca': l['marca'],
                'pecas': 0, 'notas': {},
            })
            p['pecas'] += l['qtd']
            nota = p['notas'].setdefault(d['id'], {
                'id': d['id'], 'numero_externo': d['numero_externo'], 'qtd': 0,
                'canal': '' if n['canal'] == SEM else n['canal'],
                'canal_label': 'Sem marketplace' if n['canal'] == SEM else _CANAIS.get(n['canal'], n['canal']),
                'pedido_marketplace': d['envio_marketplace__numero_pedido'] or '',
                'sequencia': d['sequencia__numero'],
                'outros_produtos': len(skus) - 1,
                'mista': n['mista'],
                '_ordem': (d['criado_em'], d['id']),
            })
            nota['qtd'] += l['qtd']

    saida = []
    for p in sorted(produtos.values(), key=lambda p: (-p['pecas'], p['sku'])):
        lista = sorted(p['notas'].values(), key=lambda x: (-x['qtd'],) + x['_ordem'])
        for x in lista:
            del x['_ordem']
        saida.append({**p, 'notas': lista, 'qtd_notas': len(lista)})

    # As que ainda não podem ser conferidas: a caminho (a etiqueta vai chegar sozinha) e paradas
    # (marketplace sem integração, pedido cancelado lá, passo recusado… — não entram sozinhas)
    fora = pedidos_de(user).filter(
        empresa_id__in=empresas, status=Pedido.Status.SELECIONADO, conferente__isnull=True,
        aguardando_etiqueta=True, sequencia__isnull=False,
    ).aggregate(
        total=Count('id'),
        paradas=Count('id', filter=Q(envio_marketplace__parada__gt='')),
    )
    return {
        'ativo': True,
        'gerado_em': timezone.now(),
        'total_notas': len(notas),
        'total_pecas': sum(p['pecas'] for p in saida),
        'total_produtos': len(saida),
        'canais': sorted(({'nome': 'Sem marketplace' if c == SEM else _CANAIS.get(c, c), 'qtd': q}
                          for c, q in canais.items()), key=lambda o: (-o['qtd'], o['nome'])),
        # notas da mesma empresa que não estão no papel: esperando a etiqueta (entram sozinhas)
        # e paradas (alguém precisa ver na sequência)
        'aguardando_etiqueta': fora['total'] - fora['paradas'],
        'paradas': fora['paradas'],
        'cortado': len(notas) >= MAX_NOTAS_LIDAS,
        'classes_pendentes': faltam,
        'produtos': saida,
    }
