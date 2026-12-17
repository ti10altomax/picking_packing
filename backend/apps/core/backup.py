"""Backup do banco do Separa para o Google Drive (2026-12-17, pedido da chefia).

Uma implementação, dois jeitos de chamar:

- **diário**: tarefa do Celery `apps.core.tasks.backup_diario` (01:30), que aparece em
  Admin → Saúde como as outras;
- **deploy**: o playbook do Ansible roda `manage.py backup_drive --origem deploy` depois do
  build das imagens e antes de subir os containers — antes do `migrate`, que roda na subida
  do backend. Num deploy pequeno, pula-se com `ansible-playbook deploy.yml -e backup=nao`.

Passos: `pg_dump` (formato custom, cliente 16 = a versão do servidor de produção, para a
cópia voltar sem surpresa) → **cópia local primeiro** em `BACKUP_DIR` (volume `backup_data`),
para um Drive fora do ar ou cheio não deixar o dia sem cópia → envio à pasta
`BACKUP_DRIVE_PASTA` do Drive → limpeza: no Drive o que passou de `BACKUP_DRIVE_DIAS` é
apagado de vez (a lixeira do Drive conta na cota — foi a cota cheia que parou o backup do
grmetas/crm), no disco o que passou de `BACKUP_LOCAL_DIAS` (o disco da VM estava em 93%).

Credenciais: client id/secret + refresh token do OAuth (escopo `drive.file`: o cliente
enxerga o que ele criou — como é o mesmo cliente do grmetas/crm, os arquivos deles também; a
limpeza só olha dentro da pasta do Separa) vêm do `.env`; o token
de acesso é renovado em memória a cada execução e nunca gravado. Mesma conta do backup do
grmetas/crm (`~/backup` na VM), pasta separada; aquele script não é tocado.

Independente do backup da stack `postgres` do Portainer (diário, só local na VM), que continua.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

ESCOPO = 'https://www.googleapis.com/auth/drive.file'
TOKEN_URI = 'https://oauth2.googleapis.com/token'
API = 'https://www.googleapis.com/drive/v3/files'
API_UPLOAD = 'https://www.googleapis.com/upload/drive/v3/files'
PASTA_MIME = 'application/vnd.google-apps.folder'
ORIGENS = ('diario', 'deploy', 'manual')
PREFIXO = 'separa_'
EXTENSAO = '.dump'


class BackupErro(Exception):
    pass


# ---------------------------------------------------------------------------
# Dump local
# ---------------------------------------------------------------------------

def _pg_dump() -> str:
    """O pg_dump 16 (pacote do PGDG na imagem). Cliente mais novo copia, mas a cópia
    pode não voltar num servidor 16."""
    for candidato in (settings.BACKUP_PG_DUMP, '/usr/lib/postgresql/16/bin/pg_dump', 'pg_dump'):
        caminho = candidato and shutil.which(candidato)
        if caminho:
            return caminho
    raise BackupErro('pg_dump não encontrado na imagem do backend')


def gerar_dump(pasta: Path, origem: str) -> Path:
    db = settings.DATABASES['default']
    pasta.mkdir(parents=True, exist_ok=True)
    nome = f'{PREFIXO}{origem}_{timezone.localtime():%Y-%m-%d_%H-%M-%S}{EXTENSAO}'
    final = pasta / nome
    parcial = pasta / f'{nome}.parcial'
    cmd = [
        _pg_dump(),
        '-h', str(db['HOST']), '-p', str(db['PORT'] or 5432),
        '-U', str(db['USER']), '-d', str(db['NAME']),
        '-F', 'c', '-Z', '6', '--no-owner', '--no-privileges',
        '-f', str(parcial),
    ]
    # Senha pelo ambiente, nunca na linha de comando (apareceria no `ps`).
    env = {**os.environ, 'PGPASSWORD': str(db.get('PASSWORD') or '')}
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired as exc:
        parcial.unlink(missing_ok=True)
        raise BackupErro('pg_dump passou de 30 min') from exc
    if proc.returncode != 0:
        parcial.unlink(missing_ok=True)
        raise BackupErro(f'pg_dump falhou: {(proc.stderr or "").strip()[-500:]}')
    parcial.rename(final)
    return final


def limpar_local(pasta: Path, dias: int, manter: Path | None = None) -> list[str]:
    """Apaga as cópias locais mais velhas que `dias` (e `.parcial` esquecido de mais de 1 dia)."""
    agora = time.time()
    apagados = []
    for arq in sorted(pasta.glob(f'{PREFIXO}*')):
        if manter and arq == manter:
            continue
        idade_dias = (agora - arq.stat().st_mtime) / 86400
        velho = (arq.name.endswith(EXTENSAO) and idade_dias > dias) or \
                (arq.name.endswith('.parcial') and idade_dias > 1)
        if velho:
            arq.unlink(missing_ok=True)
            apagados.append(arq.name)
    return apagados


# ---------------------------------------------------------------------------
# Google Drive (REST direto, com google-auth para renovar o token)
# ---------------------------------------------------------------------------

def drive_configurado() -> bool:
    return bool(settings.GOOGLE_DRIVE_CLIENT_ID and settings.GOOGLE_DRIVE_CLIENT_SECRET
                and settings.GOOGLE_DRIVE_REFRESH_TOKEN)


def sessao_drive():
    if not drive_configurado():
        raise BackupErro('Google Drive não configurado (GOOGLE_DRIVE_CLIENT_ID / _SECRET / _REFRESH_TOKEN)')
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.credentials import Credentials

    cred = Credentials(
        None,
        refresh_token=settings.GOOGLE_DRIVE_REFRESH_TOKEN,
        client_id=settings.GOOGLE_DRIVE_CLIENT_ID,
        client_secret=settings.GOOGLE_DRIVE_CLIENT_SECRET,
        token_uri=TOKEN_URI,
        scopes=[ESCOPO],
    )
    return AuthorizedSession(cred)


def _ok(resp, oque: str):
    if resp.status_code >= 400:
        raise BackupErro(f'Drive recusou {oque}: HTTP {resp.status_code} {resp.text[:300]}')
    return resp


def pasta_drive(sessao, nome: str) -> str:
    """Id da pasta do Separa no Drive; cria na primeira vez."""
    nome_q = nome.replace('\\', '\\\\').replace("'", "\\'")
    achou = _ok(sessao.get(API, params={
        'q': f"name='{nome_q}' and mimeType='{PASTA_MIME}' and trashed=false",
        'fields': 'files(id)', 'spaces': 'drive',
    }, timeout=60), 'a busca da pasta').json()
    if achou.get('files'):
        return achou['files'][0]['id']
    criada = _ok(sessao.post(API, params={'fields': 'id'},
                             json={'name': nome, 'mimeType': PASTA_MIME}, timeout=60),
                 'a criação da pasta').json()
    logger.info('backup: pasta criada no Drive', extra={'pasta': nome})
    return criada['id']


def enviar(sessao, pasta_id: str, arquivo: Path) -> dict:
    """Envio resumível em duas chamadas: abre a sessão de upload e manda o arquivo."""
    inicio = _ok(sessao.post(
        API_UPLOAD, params={'uploadType': 'resumable', 'fields': 'id,size'},
        json={'name': arquivo.name, 'parents': [pasta_id]}, timeout=60,
    ), 'a abertura do envio')
    url = inicio.headers.get('Location')
    if not url:
        raise BackupErro('Drive não devolveu o endereço do envio')
    with arquivo.open('rb') as f:
        resp = _ok(sessao.put(url, data=f, timeout=1800,
                              headers={'Content-Length': str(arquivo.stat().st_size)}),
                   'o arquivo')
    return resp.json()


def limpar_drive(sessao, pasta_id: str, dias: int) -> list[str]:
    """Apaga DE VEZ (não lixeira) os arquivos da pasta criados há mais de `dias`."""
    limite = (timezone.now() - dt.timedelta(days=dias)).astimezone(dt.timezone.utc)
    q = (f"'{pasta_id}' in parents and trashed=false "
         f"and createdTime < '{limite:%Y-%m-%dT%H:%M:%S}'")
    apagados, pagina = [], None
    while True:
        params = {'q': q, 'fields': 'nextPageToken,files(id,name)', 'pageSize': 100}
        if pagina:
            params['pageToken'] = pagina
        lista = _ok(sessao.get(API, params=params, timeout=60), 'a lista dos antigos').json()
        for f in lista.get('files', []):
            _ok(sessao.delete(f"{API}/{f['id']}", timeout=60), f"apagar {f['name']}")
            apagados.append(f['name'])
        pagina = lista.get('nextPageToken')
        if not pagina:
            return apagados


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------

def executar(origem: str = 'manual', drive: bool = True, drive_obrigatorio: bool = True,
             sessao=None) -> dict:
    """Faz o backup. Falha no dump sempre levanta `BackupErro`. Falha no Drive levanta
    com `drive_obrigatorio` (tarefa diária: o erro aparece em Admin → Saúde) ou só volta
    em `drive_erro` (deploy: a cópia local basta para voltar atrás, Drive cheio não trava
    a versão nova). `sessao` existe para os testes."""
    if origem not in ORIGENS:
        raise BackupErro(f'origem inválida: {origem}')
    t0 = time.monotonic()
    pasta = Path(settings.BACKUP_DIR)
    arquivo = gerar_dump(pasta, origem)
    tamanho = arquivo.stat().st_size
    res = {
        'origem': origem,
        'arquivo': arquivo.name,
        'tamanho_mb': round(tamanho / 1048576, 1),
        'local': str(arquivo),
        'local_apagados': limpar_local(pasta, settings.BACKUP_LOCAL_DIAS, manter=arquivo),
    }
    logger.info('backup: cópia local feita', extra={'arquivo': arquivo.name, 'bytes': tamanho})

    if drive:
        try:
            s = sessao or sessao_drive()
            pasta_id = pasta_drive(s, settings.BACKUP_DRIVE_PASTA)
            enviado = enviar(s, pasta_id, arquivo)
            res['drive_id'] = enviado.get('id')
            res['drive_pasta'] = settings.BACKUP_DRIVE_PASTA
            res['drive_apagados'] = limpar_drive(s, pasta_id, settings.BACKUP_DRIVE_DIAS)
            logger.info('backup: enviado ao Drive', extra={'arquivo': arquivo.name})
        except Exception as exc:  # noqa: BLE001 — qualquer erro do Drive vira mensagem
            res['drive_erro'] = f'{type(exc).__name__}: {exc}'
            logger.error('backup: envio ao Drive falhou', extra={'arquivo': arquivo.name,
                                                                 'erro': res['drive_erro']})
            if drive_obrigatorio:
                raise BackupErro(f'cópia local feita ({arquivo.name}), mas o envio ao Drive '
                                 f'falhou: {res["drive_erro"]}') from exc
    res['segundos'] = round(time.monotonic() - t0, 1)
    return res
