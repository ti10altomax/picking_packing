"""Texto da carta de correção (o `desCor` que vai para a SEFAZ).

A última carta de uma nota substitui as anteriores, então a carta nova precisa levar o que as
anteriores diziam e continua valendo. Até 2026-12-03 ela repetia o texto INTEIRO de cada carta
anterior, e a nota que trocava de volumes ou de transportadora mais de uma vez ficava com uma
fila de frases que se contradiziam ("QUANTIDADE PARA: 2 … MANTIDAS: QUANTIDADE PARA: 1").

Regra desde 2026-12-03 (pedido da chefia): **por assunto, só a última frase vale.**
  - assuntos: transportadora, frete e volumes;
  - a carta nova fala de um assunto → as frases antigas desse assunto saem;
  - a carta nova não fala dele → fica só a frase mais recente das anteriores;
  - texto que não é de nenhum assunto (complemento digitado, carta escrita à mão no Senior)
    é mantido sempre, sem repetir o que é igual.

Nada que o sistema não reconhece é descartado: frase fora do padrão vira "texto livre" e fica.
Módulo sem banco e sem Django de propósito — dá para repassar as cartas de produção por ele.
"""
import re
import unicodedata
from datetime import datetime

FRETE_LABEL = {'C': 'POR CONTA DO EMITENTE (CIF)', 'F': 'POR CONTA DO DESTINATARIO (FOB)', 'X': 'SEM FRETE'}
SEPARADOR_ANTERIORES = ' | CORRECOES ANTERIORES MANTIDAS: '
SEPARADOR_ITENS = ' / '
ASSUNTOS = ('transportadora', 'frete', 'volumes')


def ascii_maiusculo(texto) -> str:
    """Sem acento, maiúsculo, espaços normalizados — evita surpresa de encoding no XML/ERP."""
    sem_acento = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode('ascii')
    return ' '.join(sem_acento.upper().split())


def frase_transportadora(nome: str, codtra) -> str:
    return f'ALTERA-SE TRANSPORTADORA PARA: {ascii_maiusculo(nome)} ({codtra}).'


def frase_frete(frete: str) -> str:
    return f'ALTERA-SE FRETE PARA: {FRETE_LABEL[frete]}.'


def frase_volumes(volumes) -> str:
    return f'ALTERA-SE QUANTIDADE PARA: {volumes}.'


# ---------------------------------------------------------------------------
# Reconhecer as frases que o próprio sistema escreveu
# ---------------------------------------------------------------------------
# Padrões ancorados no começo e no fim da frase — nunca cortar em ". ": nome de transportadora
# tem ponto ("LOGTEMPO LOGIST. (8275).", "EXP.SAO MIGUEL"). O miolo não atravessa outra frase
# nem os separadores das anteriores.
_MIOLO = r"(?:(?!ALTERA-SE |LEIA-SE | \| | / ).)+?"
_FRETES = '|'.join(re.escape(v) for v in FRETE_LABEL.values())
_PADROES = [(assunto, re.compile(padrao)) for assunto, padrao in (
    # formato atual (desde 2026-11-19)
    ('transportadora', rf"ALTERA-SE TRANSPORTADORA PARA: {_MIOLO} \(\d+\)\."),
    ('frete', rf"ALTERA-SE FRETE PARA: (?:{_FRETES})\."),
    ('volumes', r"ALTERA-SE QUANTIDADE PARA: \d+\."),
    # formato antigo "ONDE SE LE … LEIA-SE …" e o do reenvio antigo (só "LEIA-SE")
    ('transportadora', rf"(?<![A-Z])TRANSPORTADORA: (?:ONDE SE LE {_MIOLO}, )?LEIA-SE '{_MIOLO}' \(\d+\)\."),
    ('frete', rf"(?<![A-Z])FRETE: (?:ONDE SE LE '{_MIOLO}', )?LEIA-SE '{_MIOLO}'\."),
    ('volumes', r"(?<![A-Z])QUANTIDADE DE VOLUMES: (?:ONDE SE LE (?:\d+|NAO INFORMADO), )?LEIA-SE \d+\."),
)]
_MARCA = re.compile(r'\s*\|?\s*CORRECOES ANTERIORES MANTIDAS:\s*')

# Carta digitada à mão no Senior sobre volumes ou transportadora (vistas em produção: "ALTERA
# VOLUME PARA 3", "ALTERA-SE QUANTIDADE PARA:06 VOLUMES / ALTERA-SE TRANSPORTADORA PARA: RODONAVES",
# "ALTERA-SE TRANSPORTADORA PARA COOPEX E ALTERA-SE VOLUME PARA 8"). Só vale a ORAÇÃO INTEIRA —
# do começo (ou de um separador) até o fim (ou o próximo separador) — e só com número/nome
# simples; qualquer coisa a mais ("…, ALTERA-SE ENDERECO PARA: RUA X, 265") não casa e fica
# como texto livre. Sem isso a nota corrigida à mão continuava com frases contraditórias.
_INI = r"(?:^|(?<= / )|(?<= E )|(?<=, ))"
_FIM = r"(?=$| / | E ALTERA|, ?ALTERA)"
_PADROES_SOLTOS = [(assunto, re.compile(_INI + padrao + _FIM)) for assunto, padrao in (
    ('volumes', r"ALTERA(?:-SE)? (?:A |O )?(?:QUANTIDADE(?: DE VOLUMES?)?|QTDE?\.?|VOLUMES?) PARA ?:? ?\d+(?: ?VOL(?:UMES?|S?\.?))?\.?"),
    ('transportadora', r"ALTERA(?:-SE)? (?:A )?TRANSPORTADORA PARA ?:? ?[A-Z0-9][A-Z0-9.&'-]*(?: [A-Z0-9.&'-]+){0,5}?(?: \(\d+\))?\.?"),
)]
_SEPARADOR_SOLTO = re.compile(r" / | E (?=ALTERA)|, ?(?=ALTERA)")


def _achar(padroes, texto: str, deslocamento: int = 0) -> list[tuple]:
    achados = []
    for assunto, padrao in padroes:
        achados += [(m.start() + deslocamento, m.end() + deslocamento, assunto) for m in padrao.finditer(texto)]
    return achados


def analisar(pedaco: str) -> tuple[dict, str]:
    """({assunto: frase}, texto livre) de um pedaço já normalizado. Duas frases do mesmo assunto
    no mesmo pedaço: vale a que vem depois. O texto livre é o que sobra fora das frases."""
    achados = _achar(_PADROES, pedaco)
    soltos = not achados
    if soltos:
        # só procura a frase digitada à mão em pedaço que o sistema não escreveu
        achados = _achar(_PADROES_SOLTOS, pedaco)
    achados.sort()
    frases, sobra, fim = {}, [], 0
    for ini, ate, assunto in achados:
        if ini < fim:            # sobreposta a uma frase já aceita
            continue
        antes = pedaco[fim:ini]
        frases[assunto] = pedaco[ini:ate]
        fim = ate
        # a frase sai junto com UM separador: o que a ligava à oração seguinte ou, na última, o de antes
        sep = _SEPARADOR_SOLTO.match(pedaco, fim) if soltos else None
        if sep:
            fim = sep.end()
        elif soltos:
            antes = re.sub(r"(?: /|,| E) ?$", '', antes)
        sobra.append(antes)
    sobra.append(pedaco[fim:])
    livre = ' '.join(' '.join(sobra).split()).strip(' |/,')
    return frases, livre


def pedacos(texto: str) -> list[str]:
    """Quebra o texto de uma carta em pedaços, do mais novo para o mais antigo: a cabeça (o que
    aquela carta corrigiu) e depois cada item das "correções anteriores mantidas" — que nos
    textos antigos são cartas inteiras, da mais antiga à mais nova, e a última pode trazer a
    própria lista de anteriores."""
    texto = ascii_maiusculo(texto)
    if not texto:
        return []
    m = _MARCA.search(texto)
    if not m:
        return [texto]
    cabeca, resto = texto[:m.start()].strip(), texto[m.end():]
    saida = [cabeca] if cabeca else []
    m2 = _MARCA.search(resto)
    itens = [i.strip() for i in (resto[:m2.start()] if m2 else resto).split(SEPARADOR_ITENS) if i.strip()]
    if m2:
        # o último item antes da marca é o dono da lista que vem depois dela
        dono = itens.pop() if itens else ''
        saida += pedacos(dono + resto[m2.start():])
    saida += reversed(itens)
    return saida


def _quando(carta: dict):
    for valor in (f"{carta.get('data') or ''} {carta.get('hora') or ''}".strip(), carta.get('autorizada_em') or ''):
        try:
            return datetime.strptime(valor, '%d/%m/%Y %H:%M')
        except (TypeError, ValueError):
            continue
    return None


def da_mais_nova(anteriores: list[dict]) -> list[dict]:
    """Cartas da nota da mais nova para a mais antiga. A lista vem na ordem da E140CCE (sequência);
    a carta que só existe no eDocs (apagada do ERP) vem solta no fim e é encaixada pela data."""
    base = [c for c in anteriores if not c.get('so_no_edocs')]
    for solta in (c for c in anteriores if c.get('so_no_edocs')):
        t = _quando(solta)
        pos = len(base)
        if t:
            for i, c in enumerate(base):
                tc = _quando(c)
                if tc and tc > t:
                    pos = i
                    break
        base.insert(pos, solta)
    return list(reversed(base))


def manter_das_anteriores(anteriores: list[dict], substituidos: set, ja_dito: set) -> list[str]:
    """O que a carta nova carrega das anteriores: no máximo UMA frase por assunto que ela não
    substitui (a mais recente) + os textos livres (do mais antigo ao mais novo, sem repetir).
    Linha marcada `do_separa` (quem chama marca as que casam com uma `CartaCorrecao`) encerra a
    busca: dali para trás já está tudo nela."""
    mantidas: dict[str, str] = {}
    livres: list[str] = []
    vistos = {ascii_maiusculo(t) for t in ja_dito if t}
    for carta in da_mais_nova(anteriores):
        for pedaco in pedacos(carta.get('texto') or ''):
            frases, livre = analisar(pedaco)
            for assunto, frase in frases.items():
                if assunto not in substituidos and assunto not in mantidas:
                    mantidas[assunto] = frase
            if livre and livre not in vistos:
                vistos.add(livre)
                livres.append(livre)
        if carta.get('do_separa'):
            # Carta escrita pelo Separa já carrega tudo o que valia até ela (e deixou de fora o que
            # substituiu): olhar as mais antigas ressuscitaria frase que ela tirou — por exemplo os
            # volumes antigos, depois de uma carta em modo livre que mudou os volumes sem escrever
            # a frase padrão. Carta digitada à mão no Senior não tem essa garantia: segue olhando.
            break
    return [mantidas[a] for a in ASSUNTOS if a in mantidas] + livres[::-1]


def _juntar(cabeca: str, mantidas: list[str]) -> str:
    if not mantidas:
        return cabeca
    # carta sem texto próprio (modo livre com o campo limpo): sem o ' | ' pendurado na frente
    return (cabeca + SEPARADOR_ANTERIORES if cabeca else SEPARADOR_ANTERIORES.lstrip(' |')) + SEPARADOR_ITENS.join(mantidas)


def montar_texto(base: dict, nova: dict | None, frete_novo: str, vol_novo: int | None, complemento: str,
                 anteriores: list[dict], livre: bool = False) -> str:
    """`base` = o que o documento autorizado diz hoje ({codtra, transportadora, frete, volumes});
    só decide o que mudou (o texto não cita o valor antigo desde 2026-11-19: "ALTERA-SE … PARA: …",
    pedido da supervisão). `vol_novo` = quantidade informada ou None.
    `livre` (cce_texto = livre): o texto é só o que o usuário digitou em `complemento`; as
    correções continuam indo nos campos do Gravar, mas o sistema não escreve nada por ele.
    Das anteriores fica só a última frase de cada assunto que esta carta não corrige (ver o
    cabeçalho do módulo) — nos dois modos o assunto corrigido é o do CAMPO alterado, mais o que
    o texto digitado disser no padrão do sistema."""
    frases, substituidos = [], set()
    if nova and nova['codtra'] != base['codtra']:
        frases.append(frase_transportadora(nova['nome'], nova['codtra']))
        substituidos.add('transportadora')
    if frete_novo and frete_novo != base['frete']:
        frases.append(frase_frete(frete_novo))
        substituidos.add('frete')
    if vol_novo is not None and vol_novo != base['volumes']:
        frases.append(frase_volumes(vol_novo))
        substituidos.add('volumes')
    digitado = ascii_maiusculo(complemento)
    partes = ([] if livre else frases) + ([digitado] if digitado else [])
    cabeca = ' '.join(partes)
    no_texto, livre_do_texto = analisar(cabeca)
    substituidos |= set(no_texto)
    mantidas = manter_das_anteriores(anteriores, substituidos, {cabeca, digitado, livre_do_texto})
    return _juntar(cabeca, mantidas)


def montar_texto_completo(situacao: dict, anteriores: list[dict]) -> str:
    """Texto de uma carta que só REPETE o estado atual da nota (transportadora, frete, volumes) —
    para a SEFAZ ficar com tudo numa carta só. Das anteriores entra o que não é desses assuntos."""
    partes = []
    codtra = str(situacao.get('codtra') or '').strip()
    if codtra:
        partes.append(frase_transportadora(situacao.get('nomtra') or '', codtra))
    ciffob = (situacao.get('ciffob') or '').upper()
    if ciffob in FRETE_LABEL:
        partes.append(frase_frete(ciffob))
    if situacao.get('qtdemb'):
        partes.append(frase_volumes(situacao['qtdemb']))
    cabeca = ' '.join(partes)
    mantidas = manter_das_anteriores(anteriores, set(analisar(cabeca)[0]), {cabeca})
    return _juntar(cabeca, mantidas)
