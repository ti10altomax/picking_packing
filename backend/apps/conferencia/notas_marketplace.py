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
from django.db.models import Subquery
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


def painel(user, canal='', familia='', marca='') -> dict:
    canal, familia, marca = _limpo(canal), _limpo(familia), _limpo(marca)
    empresas = empresas_marketplace_de(user)
    qs = livres(user, empresas)
    if qs is None:
        return {'ativo': False}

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
