from pathlib import Path
from decouple import config
from datetime import timedelta
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('DJANGO_SECRET_KEY')
DEBUG = config('DJANGO_DEBUG', default=False, cast=bool)
if DEBUG:
    # Em dev: aceita qualquer host (LAN, celular, etc.)
    ALLOWED_HOSTS = ['*']
else:
    ALLOWED_HOSTS = config('DJANGO_ALLOWED_HOSTS', default='localhost').split(',')
    # O healthcheck do Docker bate em http://localhost:8000/api/health/ de dentro
    # do container — precisa passar pelo ALLOWED_HOSTS mesmo em produção.
    for _h in ('localhost', '127.0.0.1'):
        if _h not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_h)

INSTALLED_APPS = [
    # Unfold tem que vir ANTES de django.contrib.admin pra sobrescrever templates
    'unfold',
    'unfold.contrib.filters',       # filtros visuais melhorados
    'unfold.contrib.forms',          # widgets de form com cara melhor
    'unfold.contrib.inlines',        # inlines com tabs (opcional)
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party
    'rest_framework',
    'rest_framework_simplejwt',
    'django_prometheus',  # /metrics/ — latência e status por view, queries no Postgres (2026-10-08)
    'corsheaders',
    'channels',
    'django_celery_beat',
    # Local
    'apps.core',
    'apps.pedidos',
    'apps.conferencia',
    'apps.separadores',
    'apps.sequencias',
    'apps.senior',
    'apps.impressao',
    'apps.carta_correcao',
    'apps.app_mobile',
    'apps.embarques',   # embarque conferido por volume (2026-11-28)
    'apps.shopee',      # autorização da loja na Shopee: rota de retorno + tokens (2026-12-21)
    'apps.marketplace', # nota do e-commerce: entrada automática, etiqueta do marketplace antes da conferência (2026-12-23)
    'apps.vtex',
    'apps.etiquetas',
]

MIDDLEWARE = [
    # django-prometheus mede do primeiro ao último middleware — Before fica no topo, After no fim
    'django_prometheus.middleware.PrometheusBeforeMiddleware',
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise serve os arquivos de STATIC_ROOT em produção sem precisar
    # de nginx; em dev (DEBUG=True) o Django serve sozinho como sempre.
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # Uma linha de log por requisição /api/ (método, caminho, status, duração, usuário)
    'apps.core.middleware.LogRequisicaoMiddleware',
    'django_prometheus.middleware.PrometheusAfterMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

DATABASES = {
    'default': {
        # Engine do django-prometheus: mesmo Postgres, mais contadores de query/erro por conexão
        'ENGINE': 'django_prometheus.db.backends.postgresql',
        'NAME': config('POSTGRES_DB', default='separa'),
        'USER': config('POSTGRES_USER', default='separa'),
        'PASSWORD': config('POSTGRES_PASSWORD'),
        'HOST': config('POSTGRES_HOST', default='postgres'),
        'PORT': config('POSTGRES_PORT', default='5432'),
        # JIT do Postgres desligado na conexão do Separa (2026-11-24): a fila do Pátio
        # (`?ordem=transportadora`) rodava em 0,2 s e gastava mais 5 s só compilando — o
        # planejador superestima o custo das subconsultas e passa do `jit_above_cost`.
        # Nossas consultas são curtas (OLTP); JIT só serve a relatório pesado. POSTGRES_OPTIONS
        # vazio no .env volta ao padrão do servidor.
        'OPTIONS': (
            {'options': config('POSTGRES_OPTIONS', default='-c jit=off')}
            if config('POSTGRES_OPTIONS', default='-c jit=off') else {}
        ),
    }
}

AUTH_USER_MODEL = 'core.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=config('JWT_ACCESS_TOKEN_LIFETIME_MINUTES', default=60, cast=int)),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=config('JWT_REFRESH_TOKEN_LIFETIME_DAYS', default=7, cast=int)),
}

if DEBUG:
    # Em dev: aceita qualquer origin (LAN, celular, etc.)
    CORS_ALLOW_ALL_ORIGINS = True
    CSRF_TRUSTED_ORIGINS = []
else:
    CORS_ALLOWED_ORIGINS = config(
        'CORS_ALLOWED_ORIGINS',
        default='http://localhost:3000',
    ).split(',')
    # CSRF — Django admin (session auth) exige a origin na lista quando
    # atrás de reverse proxy. Reusa a mesma lista do CORS.
    CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS

# Atrás do Caddy (HTTPS): backend recebe HTTP mas o cliente fala HTTPS.
# Esses dois settings dizem ao Django que pode confiar nos headers do proxy.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True

CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {'hosts': [config('REDIS_URL', default='redis://redis:6379/0')]},
    }
}

CELERY_BROKER_URL = config('REDIS_URL', default='redis://redis:6379/0')
CELERY_RESULT_BACKEND = config('REDIS_URL', default='redis://redis:6379/0')
# O worker não substitui o logger root — assim os logs do Celery saem no mesmo
# formato (JSON em produção) que os do Django. Ver LOGGING abaixo.
CELERY_WORKER_HIJACK_ROOT_LOGGER = False

# Backup do banco para o Google Drive (2026-12-17) — ver apps/core/backup.py.
# BACKUP_ATIVO liga a tarefa diária (o deploy faz o seu com `manage.py backup_drive` mesmo desligado).
BACKUP_ATIVO = config('BACKUP_ATIVO', default=False, cast=bool)
BACKUP_DIR = config('BACKUP_DIR', default=str(BASE_DIR / 'backups'))
BACKUP_LOCAL_DIAS = config('BACKUP_LOCAL_DIAS', default=7, cast=int)
BACKUP_DRIVE_DIAS = config('BACKUP_DRIVE_DIAS', default=30, cast=int)
BACKUP_DRIVE_PASTA = config('BACKUP_DRIVE_PASTA', default='Separa_Backups')
BACKUP_PG_DUMP = config('BACKUP_PG_DUMP', default='')
GOOGLE_DRIVE_CLIENT_ID = config('GOOGLE_DRIVE_CLIENT_ID', default='')
GOOGLE_DRIVE_CLIENT_SECRET = config('GOOGLE_DRIVE_CLIENT_SECRET', default='')
GOOGLE_DRIVE_REFRESH_TOKEN = config('GOOGLE_DRIVE_REFRESH_TOKEN', default='')
# Segundo destino do backup: Backblaze B2 (2026-12-29). Chave de aplicação restrita a UM
# bucket (o bucket é o da chave). Sem as duas, o backup não fala com o Backblaze.
BACKBLAZE_KEY_ID = config('BACKBLAZE_KEY_ID', default='')
BACKBLAZE_APPLICATION_KEY = config('BACKBLAZE_APPLICATION_KEY', default='')

CELERY_BEAT_SCHEDULE = {
    'backup-diario': {
        'task': 'apps.core.tasks.backup_diario',
        # Horário de Brasília: o Celery pega o TIME_ZONE do Django e o django-celery-beat grava
        # a agenda com esse fuso (conferido em 17/12 — com hour=4 rodaria às 04:30).
        'schedule': crontab(hour=1, minute=30),  # banco → cópia local + Google Drive (2026-12-17)
    },
    'sincronizar-pedidos-oracle': {
        'task': 'apps.senior.tasks.sincronizar_pedidos_oracle',
        'schedule': 120.0,  # a cada 2 minutos — importa sitPed=1 como Pendente (CODEMP=1)
    },
    'monitorar-cancelamentos': {
        'task': 'apps.senior.tasks.monitorar_cancelamentos',
        'schedule': 60.0,  # documentos cancelados no Senior (sitPed=5 / sitNfv=9) → Cancelado
    },
    'monitorar-cancelamentos-tardios': {
        'task': 'apps.senior.tasks.monitorar_cancelamentos_tardios',
        'schedule': 1800.0,  # nota cancelada no Senior depois de embarcada → Cancelado, libera as OPs (2026-12-07)
    },
    'vincular-nfs-pedidos': {
        'task': 'apps.senior.tasks.vincular_nfs_pedidos',
        'schedule': 300.0,  # pedido em andamento → NF emitida (E140IPV); base da carta de correção
    },
    'sincronizar-embarques': {
        'task': 'apps.senior.tasks.sincronizar_embarques',
        'schedule': 120.0,  # nota que entrou num embarque no Senior (E145EBQ/E145NFV) → Embarcado
    },
    'sincronizar-embalagens': {
        'task': 'apps.senior.tasks.sincronizar_embalagens',
        'schedule': 1800.0,  # E059EMB + E075DER.CODEMB → escolha da embalagem do volume (2026-12-01)
    },
    'sincronizar-classes-produto': {
        'task': 'apps.senior.tasks.sincronizar_classes_produto',
        'schedule': 1800.0,  # família e marca do produto → filtro das notas do e-commerce (2026-12-30)
    },
    'preencher-eans-vazios': {
        'task': 'apps.senior.tasks.preencher_eans_vazios',
        'schedule': 600.0,  # item sem código de barras em andamento: o Senior já tem? (2026-12-04)
    },
    'sincronizar-quantidades-derivacao': {
        'task': 'apps.senior.tasks.sincronizar_quantidades_derivacao',
        'schedule': 1800.0,  # qtdemb + caixa da fábrica por derivação → previsão de conferência (2026-12-04)
    },
    'calibrar-previsao-conferencia': {
        'task': 'apps.senior.tasks.calibrar_previsao_conferencia',
        'schedule': 3600.0,  # tempos do histórico de 30 dias para Gestão → Previsão (~10 s; 2026-12-04)
    },
    'verificar-cotacoes': {
        'task': 'apps.senior.tasks.verificar_cotacoes',
        'schedule': 300.0,  # nota em cotação de frete: a transportadora já mudou no Senior? (2026-11-26)
    },
    'renovar-tokens-shopee': {
        'task': 'apps.shopee.tasks.renovar_tokens_shopee',
        'schedule': 600.0,  # token de acesso da Shopee (4 h): renova quando falta 1 h (2026-12-21; SHOPEE_RENOVAR_TOKENS)
    },
    'avancar-envios-marketplace': {
        'task': 'apps.marketplace.tasks.avancar_envios',
        'schedule': 120.0,  # nota do e-commerce esperando etiqueta: olha o pedido no marketplace e anda um passo (2026-12-23; MARKETPLACE_ACOES)
    },
    'verificar-cartas-pendentes': {
        'task': 'apps.carta_correcao.tasks.verificar_cartas_pendentes',
        'schedule': 120.0,  # carta gravada/aguardando SDE → confere no eDocs se a SEFAZ autorizou (10 min até 2026-11-23)
    },
    # CONGELADO — escopo antigo (Senior+CLICK+VTEX). Códigos preservados em apps/senior/tasks.py
    # e apps/vtex/tasks.py. Reativar removendo o comentário se voltar ao fluxo de marketplace.
    # 'monitorar-faturamento': {
    #     'task': 'apps.senior.tasks.monitorar_faturamento',
    #     'schedule': 120.0,
    # },
    # 'resgatar-etiquetas-vtex': {
    #     'task': 'apps.vtex.tasks.resgatar_etiquetas_pendentes',
    #     'schedule': 60.0,
    # },
}

# ---------------------------------------------------------------------------
# Logs (observabilidade, 2026-10-08) — ver config/logging.py.
# LOG_NIVEL: DEBUG | INFO | WARNING. LOG_FORMATO: json (prod) | texto (dev).
# ---------------------------------------------------------------------------
from config.logging import montar_logging  # noqa: E402

LOG_NIVEL = config('LOG_NIVEL', default='INFO').upper()
LOG_FORMATO = config('LOG_FORMATO', default='texto' if DEBUG else 'json')
LOGGING = montar_logging(LOG_NIVEL, LOG_FORMATO)

LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Sao_Paulo'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# APK do app do coletor (apps/app_mobile, 2026-10-28): backend/media/ em dev (gitignored),
# volume `media_data` em produção. Servido pela própria view /apk/, não por MEDIA_URL.
MEDIA_ROOT = BASE_DIR / 'media'
# WhiteNoise: comprime e adiciona hash ao nome do arquivo (cache eterno seguro)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ---------------------------------------------------------------------------
# Unfold — estilo do Django admin (Tailwind, dark mode auto, sidebar moderna)
# ---------------------------------------------------------------------------
UNFOLD = {
    "SITE_TITLE": "Separa — Admin",
    "SITE_HEADER": "Separa",
    "SITE_SUBHEADER": "Painel administrativo",
    "SITE_URL": "/",
    "SITE_SYMBOL": "warehouse",  # ícone do Material Icons no header
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "THEME": None,  # None = segue preferência do navegador (light/dark auto)
    "BORDER_RADIUS": "8px",
    "COLORS": {
        # Paleta stone do Tailwind (neutros quentes) — mesma base do frontend
        # desde o passe visual de 2026-08-28 (frontend/app/globals.css).
        "base": {
            "50": "250 250 249",
            "100": "245 245 244",
            "200": "231 229 228",
            "300": "214 211 209",
            "400": "168 162 158",
            "500": "120 113 108",
            "600": "87 83 78",
            "700": "68 64 60",
            "800": "41 37 36",
            "900": "28 25 23",
            "950": "12 10 9",
        },
        # Azul continua como cor de ação — é a dominante nos botões do frontend
        "primary": {
            "50": "239 246 255",
            "100": "219 234 254",
            "200": "191 219 254",
            "300": "147 197 253",
            "400": "96 165 250",
            "500": "59 130 246",
            "600": "37 99 235",
            "700": "29 78 216",
            "800": "30 64 175",
            "900": "30 58 138",
            "950": "23 37 84",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": [
            {
                "title": "Operação",
                "separator": True,
                "items": [
                    {
                        "title": "Pedidos",
                        "icon": "receipt_long",
                        "link": "/django-admin/pedidos/pedido/",
                    },
                    {
                        "title": "Sequências",
                        "icon": "format_list_numbered",
                        "link": "/django-admin/pedidos/sequencia/",
                    },
                    {
                        "title": "Volumes",
                        "icon": "inventory_2",
                        "link": "/django-admin/pedidos/volume/",
                    },
                    {
                        "title": "Divergências de barra",
                        "icon": "barcode_scanner",
                        "link": "/django-admin/pedidos/divergenciabarra/",
                    },
                    {
                        "title": "Erros de separação",
                        "icon": "report",
                        "link": "/django-admin/pedidos/erroseparacao/",
                    },
                ],
            },
            {
                "title": "Cadastros",
                "separator": True,
                "items": [
                    {
                        "title": "Usuários",
                        "icon": "person",
                        "link": "/django-admin/core/user/",
                    },
                    {
                        "title": "Separadores",
                        "icon": "engineering",
                        "link": "/django-admin/pedidos/separador/",
                    },
                    {
                        "title": "Liberações diárias",
                        "icon": "event_available",
                        "link": "/django-admin/pedidos/separadorliberacao/",
                    },
                    {
                        "title": "Marketplaces (congelado)",
                        "icon": "storefront",
                        "link": "/django-admin/pedidos/marketplace/",
                    },
                ],
            },
            {
                "title": "Etiquetagem (congelado)",
                "separator": True,
                "items": [
                    {"title": "Impressoras", "icon": "print", "link": "/django-admin/pedidos/impressora/"},
                    {"title": "Lotes", "icon": "inventory_2", "link": "/django-admin/pedidos/lote/"},
                    {"title": "Print Agents", "icon": "dns", "link": "/django-admin/pedidos/printagent/"},
                    {"title": "Print Jobs", "icon": "task", "link": "/django-admin/pedidos/printjob/"},
                ],
            },
            {
                "title": "Sistema",
                "separator": True,
                "items": [
                    {
                        "title": "Configurações",
                        "icon": "tune",
                        "link": "/django-admin/core/configuracao/",
                    },
                    {
                        "title": "Tarefas Celery",
                        "icon": "schedule",
                        "link": "/django-admin/django_celery_beat/periodictask/",
                    },
                    {
                        "title": "Logs de pedidos",
                        "icon": "history",
                        "link": "/django-admin/pedidos/pedidolog/",
                    },
                    {
                        "title": "Execuções de tarefas",
                        "icon": "monitor_heart",
                        "link": "/django-admin/core/execucaotarefa/",
                    },
                    {
                        "title": "Erros de cliente",
                        "icon": "bug_report",
                        "link": "/django-admin/core/errocliente/",
                    },
                    {
                        "title": "Shopee (loja autorizada)",
                        "icon": "storefront",
                        "link": "/django-admin/shopee/lojashopee/",
                    },
                ],
            },
        ],
    },
}

# Oracle Senior (used by apps/senior/oracle.py directly, not Django ORM)
ORACLE_USER = config('ORACLE_USER')
ORACLE_PASSWORD = config('ORACLE_PASSWORD')
ORACLE_HOST = config('ORACLE_HOST')
ORACLE_PORT = config('ORACLE_PORT', default='1521')
ORACLE_DB = config('ORACLE_DB')
ORACLE_SCHEMA = config('ORACLE_SCHEMA', default='ERP_PROD')
ORACLE_CLIENT_LIB = config('ORACLE_CLIENT_LIB', default='')

# Senior SOAP
SENIOR_WSDL_EMBALAGEM = config('SENIOR_WSDL_EMBALAGEM')
SENIOR_WS_USER = config('SENIOR_WS_USER', default='')
SENIOR_WS_PASSWORD = config('SENIOR_WS_PASSWORD', default='')
# Carta de correção (ponto 6, 2026-10-22): mesmo host/usuário do embalagempfa.
SENIOR_WSDL_CARTA_CORRECAO = config('SENIOR_WSDL_CARTA_CORRECAO', default='')
SENIOR_WSDL_DOCUMENTO_FISCAL = config('SENIOR_WSDL_DOCUMENTO_FISCAL', default='')
# Esquema Oracle do eDocs (SDE) — onde a carta de correção é conferida de verdade (2026-11-23):
# evento, cStat e protocolo da SEFAZ. Só leitura. Vazio = não consulta (fica só a E140CCE).
SENIOR_EDOCS_SCHEMA = config('SENIOR_EDOCS_SCHEMA', default='EDOCS_PROD_ERP')
# True = monta o payload, grava o rastro como 'simulada' e NÃO chama o Senior.
# Padrão ligado de propósito: produção precisa desligar explicitamente no .env.
SENIOR_WS_DRY_RUN = config('SENIOR_WS_DRY_RUN', default=True, cast=bool)

# URL do backend como o COLETOR enxerga (apps/app_mobile, 2026-10-28): monta o link
# de download do APK (http://IP:8003/apk/). Vazio = usa o host da própria requisição —
# errado quando o pedido chega pelo proxy do web (viria o host do Next/Caddy).
# Produção: http://192.168.1.199:8003 (a mesma EXPO_PUBLIC_API_URL embutida no APK).
SEPARA_URL_PUBLICA = config('SEPARA_URL_PUBLICA', default='').rstrip('/')
# URL do WEB (Next.js) como o COLETOR enxerga (manual embutido, 2026-10-29): o "?" do
# app abre `API_URL/ajuda…` e o backend redireciona para cá. Em produção a :8003 é o
# Django direto, não passa pelo Caddy — por isso o web precisa de URL própria.
# Vazio = primeira origem do CORS_ALLOWED_ORIGINS (dev: https://localhost:3000).
SEPARA_WEB_URL = config('SEPARA_WEB_URL', default='').rstrip('/')

# Shopee (e-commerce, 2026-12-21) — apps/shopee. Por enquanto só a rota de retorno da
# autorização da loja (/api/shopee/retorno/), que troca o código pelos tokens e guarda.
# Partner id e key são do aplicativo no console da Shopee; SHOP_ID é a única loja aceita
# no retorno. Os tokens NÃO ficam aqui (mudam sozinhos): tabela LojaShopee.
# Sem partner id, key ou loja a rota responde "não configurado" e não chama a Shopee.
SHOPEE_PARTNER_ID = config('SHOPEE_PARTNER_ID', default='').strip()
SHOPEE_PARTNER_KEY = config('SHOPEE_PARTNER_KEY', default='').strip()
SHOPEE_SHOP_ID = config('SHOPEE_SHOP_ID', default='').strip()
SHOPEE_API_URL = config('SHOPEE_API_URL', default='https://openplatform.shopee.com.br').strip().rstrip('/')
if SHOPEE_API_URL and '://' not in SHOPEE_API_URL:
    SHOPEE_API_URL = 'https://' + SHOPEE_API_URL
# Link de autorização (/api/shopee/autorizar/, 2026-12-22): página da Shopee onde a loja
# autoriza o aplicativo (não é o host das chamadas da API) e o endereço para onde ela devolve
# o navegador — o da rota de retorno, com o domínio cadastrado no aplicativo. O endereço de
# retorno é fixo no ambiente, nunca tirado do host da requisição (aberto pelo IP, a Shopee
# recusaria o domínio). Vazio (dev) = o Separa não oferece o link: o dev tem credenciais de
# outro aplicativo e não pode começar uma autorização.
SHOPEE_AUTH_URL = config('SHOPEE_AUTH_URL', default='https://open.shopee.com.br/auth').strip()
SHOPEE_RETORNO_URL = config('SHOPEE_RETORNO_URL', default='').strip()
# Liga a tarefa que renova os tokens da loja (apps.shopee.tasks.renovar_tokens_shopee).
# DESLIGADA por padrão de propósito: o dev tem as credenciais do aplicativo de verdade, e um
# banco de produção restaurado no dev entregaria ao beat do dev um token de renovação vivo —
# ele renovaria por baixo da produção. Só a produção liga (vars.yml → env.prod.j2).
SHOPEE_RENOVAR_TOKENS = config('SHOPEE_RENOVAR_TOKENS', default=False, cast=bool)

# Marketplace (2026-12-23) — apps/marketplace: nota do e-commerce espera a etiqueta do marketplace.
# MARKETPLACE_ACOES liga, NESTE AMBIENTE, a tarefa que fala com o marketplace (consultar o pedido
# e, conforme as chaves de Django Admin → Configurações, informar a nota, organizar o envio e
# baixar a etiqueta). DESLIGADO por padrão pelo mesmo motivo da renovação: um banco de produção
# restaurado no dev traria os tokens vivos e as chaves ligadas — o dev mexeria em pedido de
# verdade. Só a produção liga (vars.yml → env.prod.j2).
MARKETPLACE_ACOES = config('MARKETPLACE_ACOES', default=False, cast=bool)

# XML da NF-e pelo web service do SDE do Senior (apps/senior/sde.py, operação BaixarXml). O
# usuário é liberado por filial (o de hoje lê a Ameizin, empresa 8 / filial 1).
SENIOR_WSDL_XML = config('SENIOR_WSDL_XML', default='').strip()
SENIOR_WSDL_XML_USER = config('SENIOR_WSDL_XML_USER', default='').strip()
SENIOR_WSDL_XML_PASSWORD = config('SENIOR_WSDL_XML_PASSWORD', default='')

# VTEX API
VTEX_ACCOUNT_NAME = config('VTEX_ACCOUNT_NAME', default='')
VTEX_APP_KEY = config('VTEX_APP_KEY', default='')
VTEX_APP_TOKEN = config('VTEX_APP_TOKEN', default='')
