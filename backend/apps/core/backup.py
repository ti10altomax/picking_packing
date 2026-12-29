"""Backup do banco do Separa para o Google Drive (2026-12-17, pedido da chefia) e, desde
2026-12-29, também para o Backblaze B2 (segundo destino, pedido do usuário).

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

**Backblaze B2** (segundo destino, opcional): a mesma cópia local vai também para um bucket
do B2 quando `BACKBLAZE_KEY_ID` e `BACKBLAZE_APPLICATION_KEY` existem no ambiente — sem elas
nada muda e nenhuma chamada é feita (só uma das duas é erro, para não passar calado). Os dois envios são independentes: um falhar não impede o
outro, e o erro (de qualquer um) aparece do mesmo jeito. A chave tem de ser restrita a UM
bucket (é a resposta da autorização que diz qual; não há nome de bucket no ambiente). O Separa
só ENVIA: não lista nem apaga no B2 — quem apaga os antigos é a regra de ciclo de vida do
próprio bucket (configurada no painel do Backblaze). A chave, o token e o endereço de envio
nunca vão para log, resultado ou mensagem de erro.

Independente do backup da stack `postgres` do Portainer (diário, só local na VM), que continua.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import os
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

import requests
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

# Backblaze B2, API própria (v4). O endereço das outras chamadas vem na resposta da autorização.
B2_AUTORIZAR = 'https://api.backblazeb2.com/b2api/v4/b2_authorize_account'
B2_PEDIR_ENVIO = '/b2api/v4/b2_get_upload_url'
B2_TENTATIVAS = 3
B2_ESPERA_S = (2, 5)          # entre uma tentativa de envio e a seguinte
# (conexão, leitura) em segundos. O envio é curto de propósito: o backup roda dentro do
# deploy, e três tentativas presas num Backblaze que não responde não podem segurá-lo.
B2_PRAZO = (15, 60)
B2_PRAZO_ENVIO = (15, 300)
# Acima disso o B2 só aceita envio em partes ("large file"), que não foi feito: o banco do
# Separa tem ~18 MB. O erro avisa em vez de a Backblaze recusar no meio do envio.
B2_TAMANHO_MAX = 5 * 1000 ** 3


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
# Backblaze B2 (API própria, com o `requests`; só envia)
# ---------------------------------------------------------------------------

class _B2TentarDeNovo(Exception):
    """Falha de envio que a documentação manda repetir com um endereço de envio novo."""


def b2_configurado() -> bool:
    return bool(settings.BACKBLAZE_KEY_ID and settings.BACKBLAZE_APPLICATION_KEY)


def b2_pedido() -> bool:
    """Alguma das duas variáveis existe: o destino foi pedido. Com uma só, o envio é tentado
    e falha com o nome da que falta — calado, ninguém perceberia que nada vai para lá."""
    return bool(settings.BACKBLAZE_KEY_ID or settings.BACKBLAZE_APPLICATION_KEY)


def _b2_erro(resp) -> tuple[str, str]:
    """(`code`, `message`) do erro do B2; vazios se a resposta não for o JSON de erro."""
    try:
        corpo = resp.json()
    except ValueError:
        return '', ''
    if not isinstance(corpo, dict):
        return '', ''
    return str(corpo.get('code') or ''), str(corpo.get('message') or '')


def _b2_motivo(resp) -> str:
    """`HTTP 403 storage_cap_exceeded: …` — só os campos de erro do B2 (status, code,
    message), nunca o corpo inteiro nem cabeçalho (a autorização devolve o token no corpo)."""
    codigo, mensagem = _b2_erro(resp)
    return f'HTTP {resp.status_code} {codigo}: {mensagem[:200]}'.rstrip(': ').strip()


def _b2_repetir(resp) -> bool:
    """Respostas em que a documentação manda pedir outro endereço de envio e repetir: token
    do envio vencido ou recusado (401 `bad_auth_token` / `expired_auth_token`), 408, 429 e
    5xx. O 401 `unauthorized` (a chave não pode gravar) e o 403 de cota não melhoram."""
    if resp.status_code in (408, 429) or resp.status_code >= 500:
        return True
    return resp.status_code == 401 and _b2_erro(resp)[0] != 'unauthorized'


def _b2_exigir_configurado():
    if not b2_configurado():
        falta = 'BACKBLAZE_KEY_ID' if not settings.BACKBLAZE_KEY_ID else 'BACKBLAZE_APPLICATION_KEY'
        raise BackupErro(f'Backblaze configurado pela metade: falta {falta}')


def b2_autorizar(http) -> dict:
    """Troca a chave por um token (vale até 24 h; pedido de novo a cada backup, nunca
    guardado) e descobre o bucket: o da chave. Chave da conta inteira, ou de vários buckets,
    é recusada — o backup não precisa enxergar mais nada."""
    _b2_exigir_configurado()
    resp = http.get(B2_AUTORIZAR, timeout=B2_PRAZO,
                    auth=(settings.BACKBLAZE_KEY_ID, settings.BACKBLAZE_APPLICATION_KEY))
    if resp.status_code >= 400:
        raise BackupErro(f'Backblaze recusou a autorização: {_b2_motivo(resp)}')
    try:
        dados = resp.json()
        armazenamento = dados['apiInfo']['storageApi']
        api, token = armazenamento['apiUrl'], dados['authorizationToken']
    except (ValueError, KeyError, TypeError) as exc:
        raise BackupErro('Backblaze: resposta da autorização em formato inesperado') from exc
    permitido = armazenamento.get('allowed') or {}
    buckets = permitido.get('buckets') or []
    capacidades = sorted(str(c) for c in (permitido.get('capabilities') or []))
    if len(buckets) != 1 or not (buckets[0] or {}).get('id'):
        raise BackupErro('Backblaze: a chave tem de ser restrita a UM bucket (esta vale para '
                         f'{len(buckets) or "todos os"} buckets) — crie uma chave só do bucket do backup')
    if 'writeFiles' not in capacidades:
        raise BackupErro('Backblaze: a chave não pode gravar arquivos (falta writeFiles)')
    return {'api': str(api).rstrip('/'), 'token': token, 'bucket_id': buckets[0]['id'],
            'bucket': buckets[0].get('name') or '', 'capacidades': capacidades}


def _sha1(arquivo: Path) -> str:
    h = hashlib.sha1()  # noqa: S324 — é o resumo que a API do B2 pede, não segurança
    with arquivo.open('rb') as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b''):
            h.update(bloco)
    return h.hexdigest()


def _b2_uma_tentativa(http, aut: dict, arquivo: Path, sha1: str, tamanho: int) -> dict:
    pedido = http.get(aut['api'] + B2_PEDIR_ENVIO, params={'bucketId': aut['bucket_id']},
                      headers={'Authorization': aut['token']}, timeout=B2_PRAZO)
    if _b2_repetir(pedido):
        raise _B2TentarDeNovo(f'pedir o endereço de envio: {_b2_motivo(pedido)}')
    if pedido.status_code >= 400:
        raise BackupErro(f'Backblaze recusou o pedido de envio: {_b2_motivo(pedido)}')
    try:
        destino = pedido.json()
        url, token_envio = destino['uploadUrl'], destino['authorizationToken']
    except (ValueError, KeyError, TypeError) as exc:
        raise BackupErro('Backblaze: resposta do pedido de envio em formato inesperado') from exc
    with arquivo.open('rb') as f:
        resp = http.post(url, data=f, timeout=B2_PRAZO_ENVIO, headers={
            'Authorization': token_envio,
            'X-Bz-File-Name': quote(arquivo.name, safe='/'),
            'Content-Type': 'application/octet-stream',
            'Content-Length': str(tamanho),
            'X-Bz-Content-Sha1': sha1,
        })
    if _b2_repetir(resp):
        raise _B2TentarDeNovo(f'o arquivo: {_b2_motivo(resp)}')
    if resp.status_code >= 400:
        raise BackupErro(f'Backblaze recusou o arquivo: {_b2_motivo(resp)}')
    try:
        return resp.json()
    except ValueError as exc:
        raise BackupErro('Backblaze: resposta do envio em formato inesperado') from exc


def enviar_b2(http, arquivo: Path) -> dict:
    """Autoriza, pede um endereço de envio e manda o arquivo, conferindo no fim que o B2
    guardou os mesmos bytes (tamanho e SHA-1). Devolve `{id, bucket, capacidades}`.
    `http` = sessão do `requests` (os testes passam um dublê); sem ela, abre uma."""
    _b2_exigir_configurado()
    http = http or requests.Session()
    tamanho = arquivo.stat().st_size
    if tamanho > B2_TAMANHO_MAX:
        raise BackupErro(f'Backblaze: {arquivo.name} tem {tamanho / 1e9:.1f} GB e o envio em '
                         'uma chamada só vai até 5 GB — é preciso implementar o envio em partes')
    aut = b2_autorizar(http)
    sha1 = _sha1(arquivo)
    ultimo = ''
    for tentativa in range(B2_TENTATIVAS):
        if tentativa:
            time.sleep(B2_ESPERA_S[min(tentativa - 1, len(B2_ESPERA_S) - 1)])
        try:
            guardado = _b2_uma_tentativa(http, aut, arquivo, sha1, tamanho)
        except _B2TentarDeNovo as exc:
            ultimo = str(exc)
        except requests.RequestException as exc:
            # Só o tipo: o texto de um erro de conexão traz o endereço de envio.
            ultimo = f'sem resposta ({type(exc).__name__})'
        else:
            if guardado.get('contentLength') != tamanho or guardado.get('contentSha1') != sha1:
                raise BackupErro(f'Backblaze guardou {arquivo.name} diferente do arquivo local '
                                 '(tamanho ou SHA-1 não batem) — a cópia de lá não é confiável')
            return {'id': guardado.get('fileId'), 'bucket': aut['bucket'],
                    'capacidades': aut['capacidades']}
        logger.warning('backup: envio ao Backblaze falhou, tentando de novo',
                       extra={'arquivo': arquivo.name, 'tentativa': tentativa + 1, 'erro': ultimo})
    raise BackupErro(f'Backblaze: o envio falhou {B2_TENTATIVAS} vezes — {ultimo}')


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------

def executar(origem: str = 'manual', drive: bool = True, envio_obrigatorio: bool = True,
             sessao=None, b2: bool = True, sessao_b2=None) -> dict:
    """Faz o backup. Falha no dump sempre levanta `BackupErro`. Os envios (Drive e, se
    configurado, Backblaze) são tentados os DOIS, um não depende do outro; falha em qualquer
    um levanta no fim com `envio_obrigatorio` (tarefa diária: o erro aparece em Admin → Saúde,
    dizendo qual destino falhou e qual recebeu) ou só volta em `drive_erro` / `b2_erro`
    (deploy: a cópia local basta para voltar atrás, destino cheio não trava a versão nova).
    `sessao` e `sessao_b2` existem para os testes."""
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
    situacao = {}   # destino → 'ok' | o erro; só dos destinos tentados

    if drive:
        try:
            s = sessao or sessao_drive()
            pasta_id = pasta_drive(s, settings.BACKUP_DRIVE_PASTA)
            enviado = enviar(s, pasta_id, arquivo)
            res['drive_id'] = enviado.get('id')
            res['drive_pasta'] = settings.BACKUP_DRIVE_PASTA
            res['drive_apagados'] = limpar_drive(s, pasta_id, settings.BACKUP_DRIVE_DIAS)
            situacao['Drive'] = 'ok'
            logger.info('backup: enviado ao Drive', extra={'arquivo': arquivo.name})
        except Exception as exc:  # noqa: BLE001 — qualquer erro do Drive vira mensagem
            res['drive_erro'] = situacao['Drive'] = f'{type(exc).__name__}: {exc}'
            logger.error('backup: envio ao Drive falhou', extra={'arquivo': arquivo.name,
                                                                 'erro': res['drive_erro']})

    # Sem nenhuma das duas variáveis do Backblaze este destino não existe: nenhuma chamada,
    # nenhum erro. Com uma só, é erro (ver `b2_pedido`).
    if b2 and (sessao_b2 is not None or b2_pedido()):
        try:
            guardado = enviar_b2(sessao_b2, arquivo)
            res['b2_id'] = guardado['id']
            res['b2_bucket'] = guardado['bucket']
            res['b2_capacidades'] = guardado['capacidades']
            situacao['Backblaze'] = 'ok'
            logger.info('backup: enviado ao Backblaze', extra={'arquivo': arquivo.name,
                                                               'bucket': guardado['bucket']})
        except BackupErro as exc:
            res['b2_erro'] = situacao['Backblaze'] = str(exc)
        except Exception as exc:  # noqa: BLE001 — só o tipo: o texto pode trazer endereço ou token
            res['b2_erro'] = situacao['Backblaze'] = f'{type(exc).__name__} no envio ao Backblaze'
        if 'b2_erro' in res:
            logger.error('backup: envio ao Backblaze falhou', extra={'arquivo': arquivo.name,
                                                                     'erro': res['b2_erro']})

    res['segundos'] = round(time.monotonic() - t0, 1)
    falhas = {destino: erro for destino, erro in situacao.items() if erro != 'ok'}
    if falhas and envio_obrigatorio:
        chegou = [destino for destino, erro in situacao.items() if erro == 'ok']
        raise BackupErro(
            f'cópia local feita ({arquivo.name}), mas o envio falhou — '
            + '; '.join(f'{destino}: {erro}' for destino, erro in falhas.items())
            + (f' (chegou a: {", ".join(chegou)})' if chegou else ' (não chegou a nenhum destino)'))
    return res
