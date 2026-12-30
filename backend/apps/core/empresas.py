"""Empresas liberadas por usuário — o ponto único do filtro por empresa (2026-12-17).

Todo documento (`Pedido`) é de uma empresa; `Sequencia` e `EmbarqueSepara` também. O
usuário tem as empresas liberadas em `User.empresas` (Django Admin) e só enxerga o que é
delas: listas, buscas, painéis, exportações e qualquer ação por id.

**Regra para view nova**: nunca `Pedido.objects` / `get_object_or_404(Pedido, …)` direto
num caminho de requisição. Use:

    pedidos_de(request.user)                         # no lugar de Pedido.objects
    get_object_or_404(pedidos_de(request.user), pk=pk)
    sequencias_de(request.user) / embarques_de(request.user)
    restringir(PedidoLog.objects.filter(...), request.user, 'pedido__empresa_id')

Serviços chamados pelas telas recebem `empresas` (o que `empresas_de(user)` devolve) e
aplicam `restringir_ids`. Tarefas do Celery, sinais e comandos NÃO filtram: trabalham
sobre todas as empresas (não passam `empresas`, que fica `None`).

`None` quer dizer "sem filtro": vale para o usuário que tem todas as empresas cadastradas
— e, enquanto só existir uma empresa no cadastro, para todo mundo (nenhuma consulta muda).
Sem empresa liberada e com mais de uma cadastrada, o usuário não vê nada.

`manage.py sondar_empresas` confere se alguma rota deixa passar documento de outra empresa.
"""
import time

_TTL_S = 30
_cache = {'ate': 0.0, 'ids': frozenset(), 'codigos': {}}


def _carregar():
    agora = time.monotonic()
    if agora >= _cache['ate']:
        from .models import Empresa
        codigos = dict(Empresa.objects.values_list('id', 'codigo'))
        _cache['codigos'] = codigos
        _cache['ids'] = frozenset(codigos)
        _cache['ate'] = agora + _TTL_S


def todas_as_empresas() -> frozenset:
    """Ids de todas as empresas cadastradas (ativas ou não); guardado por 30 s no processo."""
    _carregar()
    return _cache['ids']


def esquecer_cache():
    _cache['ate'] = 0.0
    _regras['ate'] = 0.0


def empresas_de(user):
    """Ids das empresas que o usuário enxerga, ou `None` quando não há o que filtrar.

    O resultado fica no próprio objeto do usuário (um por requisição).
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return frozenset()
    guardado = getattr(user, '_empresas_ids', False)
    if guardado is not False:
        return guardado
    todas = todas_as_empresas()
    if len(todas) <= 1:
        ids = None
    else:
        minhas = frozenset(user.empresas.values_list('id', flat=True))
        ids = None if minhas >= todas else minhas
    user._empresas_ids = ids
    return ids


def restringir_ids(qs, empresas, campo='empresa_id'):
    """Filtra o queryset pelas empresas (`None` = sem filtro). `campo` é o caminho até o id
    da empresa a partir do modelo do queryset (ex.: 'pedido__empresa_id')."""
    if empresas is None:
        return qs
    return qs.filter(**{f'{campo}__in': empresas})


def restringir(qs, user, campo='empresa_id'):
    return restringir_ids(qs, empresas_de(user), campo)


def pode_ver(user, empresa_id) -> bool:
    empresas = empresas_de(user)
    return empresas is None or empresa_id in empresas


def chave_cache(empresas) -> str:
    """Pedaço de chave de cache para resultado que depende das empresas visíveis."""
    return 'todas' if empresas is None else 'e' + '-'.join(str(i) for i in sorted(empresas))


# --- atalhos dos modelos que têm empresa -----------------------------------

def pedidos_de(user):
    from apps.pedidos.models import Pedido
    return restringir(Pedido.objects.all(), user)


def sequencias_de(user):
    from apps.pedidos.models import Sequencia
    return restringir(Sequencia.objects.all(), user)


def embarques_de(user):
    """Embarques do Separa das empresas do usuário. Embarque ainda sem nota de quem tem
    mais de uma empresa nasce sem empresa e fica visível a todos até a primeira nota."""
    from django.db.models import Q
    from apps.embarques.models import EmbarqueSepara
    empresas = empresas_de(user)
    qs = EmbarqueSepara.objects.all()
    if empresas is None:
        return qs
    return qs.filter(Q(empresa_id__in=empresas) | Q(empresa__isnull=True))


def empresa_unica(user):
    """Id da empresa do usuário quando ele tem exatamente uma (ou só existe uma); senão None."""
    empresas = empresas_de(user)
    if empresas is None:
        todas = todas_as_empresas()
        return next(iter(todas)) if len(todas) == 1 else None
    return next(iter(empresas)) if len(empresas) == 1 else None


# --- Senior: de que empresa ler (2026-12-18 — etapa 2, fatia A) ---------------

def codemp_de(pedido) -> int:
    """CODEMP do Senior da empresa do documento — o que vai em toda consulta e em toda chamada
    ao WS sobre ele (situação, nota, carta de correção). A numeração do Senior é por empresa:
    consultar com a empresa errada acha a nota de OUTRA empresa com o mesmo número."""
    return codigo_senior(pedido.empresa_id)


def codigo_senior(empresa_id) -> int:
    _carregar()
    codigo = _cache['codigos'].get(empresa_id)
    if codigo is None:      # empresa cadastrada há menos de 30 s
        esquecer_cache()
        _carregar()
        codigo = _cache['codigos'][empresa_id]
    return codigo


def empresas_lidas(empresas=None) -> list:
    """Empresas com a leitura do Senior ligada (`senior_ler`) e filiais definidas, por código.
    `empresas`: ids a que se restringe (o que `empresas_de(user)` devolve; `None` = todas) — é
    o que decide de quais empresas um usuário pode trazer nota do Senior na hora."""
    from .models import Empresa
    qs = Empresa.objects.filter(senior_ler=True).order_by('codigo')
    if empresas is not None:
        qs = qs.filter(id__in=empresas)
    return [e for e in qs if e.filiais_lidas != ()]


def empresas_lidas_de(user) -> list:
    return empresas_lidas(empresas_de(user))


# --- regras por empresa (2026-12-18, etapa 2, fatia B) -------------------------
#
# Etiqueta de volume e carta de correção valem por empresa (`Empresa.etiqueta_volume` /
# `Empresa.carta_correcao`, Django Admin). Lidas aqui, guardadas por 30 s no processo — a
# regra da etiqueta roda linha a linha nas listas. Empresa que o processo ainda não conhece
# (cadastrada há menos de 30 s) conta como desligada. Cache próprio, separado do de cima: se
# a leitura falhar (worker de código novo antes do `migrate`), só etiqueta e carta param.

_regras = {'ate': 0.0, 'etiqueta': frozenset(), 'carta': frozenset(),
           'sem_etiqueta': frozenset(), 'sem_carta': frozenset(), 'marketplace': frozenset()}

MENSAGEM_SEM_ETIQUETA = 'a empresa deste documento não usa a etiqueta de volume do Separa'
MENSAGEM_SEM_CARTA = 'A empresa deste documento não faz carta de correção pelo Separa.'


def _carregar_regras():
    agora = time.monotonic()
    if agora >= _regras['ate']:
        from .models import Empresa
        linhas = list(Empresa.objects.values_list('id', 'etiqueta_volume', 'carta_correcao', 'entrada_marketplace'))
        _regras['etiqueta'] = frozenset(l[0] for l in linhas if l[1])
        _regras['sem_etiqueta'] = frozenset(l[0] for l in linhas if not l[1])
        _regras['carta'] = frozenset(l[0] for l in linhas if l[2])
        _regras['sem_carta'] = frozenset(l[0] for l in linhas if not l[2])
        _regras['marketplace'] = frozenset(l[0] for l in linhas if l[3])
        _regras['ate'] = agora + _TTL_S


def imprime_etiqueta(empresa_id) -> bool:
    """Os documentos desta empresa usam a etiqueta de volume do Separa?"""
    _carregar_regras()
    return empresa_id in _regras['etiqueta']


def pode_ter_etiqueta_marketplace(empresa_id) -> bool:
    """Vale a pena procurar a etiqueta do marketplace para um documento desta empresa? Sim se ela
    tem a entrada automática do marketplace ou não usa a etiqueta de volume. Serve para as listas
    não gastarem uma consulta por linha com os documentos da Altomax."""
    _carregar_regras()
    return empresa_id in _regras['marketplace'] or empresa_id not in _regras['etiqueta']


def empresas_marketplace() -> frozenset:
    """Ids das empresas com a entrada automática do marketplace (o e-commerce). Nelas o conferente
    escolhe a nota pelo filtro marketplace → família → marca, e a trava de sequência não vale
    (2026-12-30). Vazio enquanto nenhuma empresa tem a entrada ligada."""
    _carregar_regras()
    return _regras['marketplace']


def empresas_marketplace_de(user) -> frozenset:
    """As empresas do marketplace que o usuário enxerga (vazio = a tela dele não muda)."""
    todas = empresas_marketplace()
    if not todas:
        return todas
    minhas = empresas_de(user)
    return todas if minhas is None else todas & frozenset(minhas)


def faz_carta(empresa_id) -> bool:
    """As notas desta empresa recebem carta de correção pelo Separa (à mão e a automática)?"""
    _carregar_regras()
    return empresa_id in _regras['carta']


def empresas_sem_etiqueta() -> frozenset:
    """Ids das empresas com a etiqueta de volume desligada — vazio enquanto todas usam (e
    então nenhuma consulta muda): `qs.exclude(empresa_id__in=…)` só quando há o que tirar."""
    _carregar_regras()
    return _regras['sem_etiqueta']


def empresas_sem_carta() -> frozenset:
    _carregar_regras()
    return _regras['sem_carta']


def sem_etiqueta_fora(qs, campo='empresa_id'):
    """Tira do queryset os documentos de empresa que não usa a etiqueta de volume."""
    fora = empresas_sem_etiqueta()
    return qs.exclude(**{f'{campo}__in': fora}) if fora else qs


def alguma_faz_carta(user) -> bool:
    """Alguma das empresas que o usuário enxerga faz carta de correção pelo Separa? (menu
    Gestão → Cartas de correção e botão Corrigir NF do web)"""
    _carregar_regras()
    empresas = empresas_de(user)
    if empresas is None:
        return bool(_regras['carta'])
    return bool(_regras['carta'] & frozenset(empresas))


# --- usuários ----------------------------------------------------------------

def usuarios_de(qs, user):
    """Usuários (conferentes etc.) que dividem alguma empresa com quem está pedindo a lista."""
    empresas = empresas_de(user)
    if empresas is None:
        return qs
    return qs.filter(empresas__in=empresas).distinct()


def usuario_tem_empresa(usuario, empresa_id) -> bool:
    """O usuário (ex.: o conferente que vai receber o documento) está liberado para a empresa?
    Com uma empresa só no cadastro, sempre."""
    if len(todas_as_empresas()) <= 1:
        return True
    return usuario.empresas.filter(id=empresa_id).exists()
