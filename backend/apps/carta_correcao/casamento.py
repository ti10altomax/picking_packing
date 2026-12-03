"""Qual linha do Senior (E140CCE já fundida com o eDocs) é qual carta do Separa.

Até 2026-12-03 cada carta procurava sozinha "a linha com o mesmo texto", e duas cartas podiam
ficar com a mesma linha. Não aparecia porque o texto acumulava as cartas anteriores e por isso
quase nunca se repetia. Com o texto novo (`texto.py`: só a última frase de cada assunto) a nota
que vai de 2 volumes para 1 e volta para 2 tem duas cartas com o MESMO texto — e a segunda,
ainda sem resposta da SEFAZ, casaria com a linha autorizada da primeira: viraria "Transmitida"
com o protocolo errado e o Separa gravaria os volumes na nota sem a carta ter sido aceita.

Regra: **uma linha para uma carta.** Cada linha escolhe, entre as cartas ainda sem linha:
  1. a que já tem o protocolo dela (veio na resposta do EmitirCartaCorrecao);
  2. senão, a de mesmo texto criada ANTES da linha (com folga de relógio) e mais perto dela —
     uma linha autorizada antes de a carta existir não é dessa carta;
  3. por último, como sempre foi, a mesma data/hora do evento que o Separa mandou (o fiscal pode
     ter editado o texto no Senior), desde que o texto da linha não seja o de outra carta.

Módulo sem banco e sem Django: recebe dicionários, para dar para repassar as cartas de produção.
"""
from datetime import datetime, timedelta

from .texto import ascii_maiusculo

# Folga entre o relógio do Separa e a hora que o Senior/SEFAZ registram (minuto cheio, sem segundos)
FOLGA_RELOGIO = timedelta(minutes=10)
SITCCE_ERRO = 10


def _dt(valor):
    try:
        return datetime.strptime((valor or '').strip(), '%d/%m/%Y %H:%M')
    except (TypeError, ValueError):
        return None


def quando_linha(linha: dict):
    """Momento da linha: a autorização, se autorizada; senão a data/hora do evento."""
    evento = _dt(f"{linha.get('data') or ''} {linha.get('hora') or ''}")
    if linha.get('sitcce') == 3:
        return _dt(linha.get('autorizada_em')) or evento
    return evento


def casar(cartas: list[dict], linhas: list[dict]) -> dict:
    """`cartas` = [{'id', 'texto', 'protocolo', 'criado' (datetime local sem fuso), 'datEve',
    'horEve'}] do Separa para UMA nota; `linhas` = `senior.cartas_anteriores(...)['cartas']`.
    Devolve {id da carta: linha}. Carta sem par não entra."""
    pares: dict = {}
    sem_par = list(cartas)
    livres = list(range(len(linhas)))
    # a autorizada escolhe primeiro (carta reenviada: a linha autorizada vale mais que as outras);
    # as com erro por último
    ordem = sorted(livres, key=lambda i: (linhas[i].get('sitcce') != 3, linhas[i].get('sitcce') == SITCCE_ERRO, i))
    for i in ordem:
        linha = linhas[i]
        prot = (linha.get('protocolo') or '').strip()
        texto = ascii_maiusculo(linha.get('texto') or '')
        t = quando_linha(linha)
        candidatas = []
        for c in sem_par:
            do_protocolo = bool(prot) and (c.get('protocolo') or '').strip() == prot
            if not do_protocolo:
                if not texto or ascii_maiusculo(c.get('texto') or '') != texto:
                    continue
                if t and c.get('criado') and c['criado'] > t + FOLGA_RELOGIO:
                    continue          # a linha é anterior à carta: não é dela
            distancia = abs((c['criado'] - t).total_seconds()) if t and c.get('criado') else 0
            candidatas.append((not do_protocolo, distancia, c.get('criado') or datetime.min, c))
        if not candidatas:
            continue
        escolhida = min(candidatas, key=lambda x: x[:3])[3]
        pares[escolhida['id']] = linha
        sem_par.remove(escolhida)
        livres.remove(i)
    # texto editado no Senior: mesma data/hora do evento, e a linha não tem o texto de outra carta
    for c in list(sem_par):
        if not c.get('datEve'):
            continue
        de_outras = {ascii_maiusculo(o.get('texto') or '') for o in cartas if o['id'] != c['id']}
        for i in list(livres):
            linha = linhas[i]
            if (linha.get('data') == c.get('datEve') and linha.get('hora') == c.get('horEve')
                    and ascii_maiusculo(linha.get('texto') or '') not in de_outras):
                pares[c['id']] = linha
                sem_par.remove(c)
                livres.remove(i)
                break
    return pares
