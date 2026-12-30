import axios from 'axios'
import * as SecureStore from 'expo-secure-store'
import Constants from 'expo-constants'
import { router } from 'expo-router'
import { loginEstaNaFrente, useAuthStore } from '@/stores/authStore'
import { DISPOSITIVO, VERSAO_APP } from './versao'

// URL do backend — vem do .env via EXPO_PUBLIC_API_URL
export const API_URL =
  process.env.EXPO_PUBLIC_API_URL ||
  (Constants.expoConfig?.extra?.apiUrl as string) ||
  'http://localhost:8000'

export const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
    // Inventário do app (2026-10-28): o backend guarda quem está em qual versão
    // (Admin → App do coletor) a partir destes dois cabeçalhos.
    'X-App-Versao': VERSAO_APP,
    'X-App-Dispositivo': DISPOSITIVO,
  },
})

// Anexa token JWT em toda request
api.interceptors.request.use(async (config) => {
  const token = await SecureStore.getItemAsync('access_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Sessão que não dá mais para renovar → tela de login com o recado (2026-12-18). Antes o app
// só apagava os tokens e continuava na tela em que estava, como se estivesse logado: a lista
// parava de atualizar em silêncio e bipar a nota dava "Erro ao buscar o documento" (o 401 não
// traz `erro`). Caso real: um coletor ficou assim de 17/12 16:18 até a manhã seguinte.
//
// A pilha é limpa antes: a tela da nota fica POR CIMA da lista (router.push), e trocar só a de
// cima pelo login deixaria a lista viva embaixo — o voltar do Android cairia nela sem sessão.
// Se mesmo assim sobrar tela antiga (o Sair do cabeçalho só troca a de cima), a primeira
// chamada dela volta 401 sem token e cai aqui de novo. Com o login já na frente não navega:
// resposta atrasada não pode remontar a tela e apagar o que a pessoa está digitando.
let encerrando = false
async function sessaoExpirada() {
  if (encerrando) return
  encerrando = true
  try {
    await useAuthStore.getState().expirar()
    if (!loginEstaNaFrente()) {
      if (router.canDismiss()) router.dismissAll()
      router.replace('/login')
    }
  } catch {
    // a navegação falhar não pode virar outro erro por cima do 401
  } finally {
    encerrando = false
  }
}

// Refresh automático em 401
api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config
    if (error.response?.status === 401 && original && !original._retry) {
      original._retry = true
      const refresh = await SecureStore.getItemAsync('refresh_token')
      if (refresh) {
        try {
          const { data } = await axios.post(`${API_URL}/api/auth/token/refresh/`, { refresh })
          await SecureStore.setItemAsync('access_token', data.access)
          original.headers.Authorization = `Bearer ${data.access}`
          return api(original)
        } catch (e: unknown) {
          // Só o servidor RECUSANDO a renovação (401/400: o login venceu, usuário desativado)
          // encerra a sessão. Rede caída ou servidor fora no meio da renovação não é motivo
          // para deslogar o conferente no meio da nota: a sessão fica e a próxima chamada tenta
          // de novo. (Antes qualquer falha apagava os tokens.)
          const status = (e as { response?: { status?: number } })?.response?.status
          if (status === 401 || status === 400) await sessaoExpirada()
        }
      } else {
        // tela aberta sem nada para renovar (tokens já apagados, ou tela antiga que sobrou
        // embaixo do login): mesma saída. O login não usa este cliente, então não cai aqui.
        await sessaoExpirada()
      }
    }
    return Promise.reject(error)
  },
)

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

export type TokensLogin = { access: string; refresh: string }

/** Resposta do login quando falta a segunda etapa (2026-12-23): admin e supervisores, com os
 *  dois fatores ligados no servidor, recebem isto no lugar dos tokens. */
export type DesafioDoisFatores = {
  dois_fatores: 'verificar' | 'cadastrar'
  desafio: string
  validade_s: number
  usuario?: string
}

export const authApi = {
  // `dois_fatores: true` avisa o servidor que este app sabe pedir o código; sem isso (APK
  // antigo) admin e supervisor recebem 403 "atualize o aplicativo"
  login: (username: string, password: string) =>
    axios.post(`${API_URL}/api/auth/token/`, { username, password, dois_fatores: true })
      .then((r) => r.data as TokensLogin | DesafioDoisFatores),
  verificarCodigo: (desafio: string, codigo: string) =>
    axios.post(`${API_URL}/api/auth/dois-fatores/`, { desafio, codigo }).then((r) => r.data as TokensLogin),
}

// Versão publicada do APK (apps/app_mobile) — sem login, porque é checada já na tela de login
export type VersaoApp = {
  versao: string | null
  version_code: number
  tamanho_bytes: number
  notas: string
  obrigatoria: boolean
  caminho: string  // /apk/separa-X.Y.Z.apk — o app monta com a própria API_URL
  url: string      // absoluta pelo backend (SEPARA_URL_PUBLICA); fallback
  pagina: string   // página com o botão Baixar
}

export const appApi = {
  versao: () =>
    axios.get(`${API_URL}/api/app/versao/`, { timeout: 8000 }).then((r) => r.data as VersaoApp),
}

export const conferenciaApi = {
  // `secao_marketplace=1`: esta tela mostra as notas do e-commerce na lista com filtro (2026-12-30),
  // então o servidor não as repete em "Disponíveis na sequência"
  listarAtribuidos: () => api.get('/api/conferencia/pedidos/', { params: { secao_marketplace: 1 } }).then((r) => r.data),
  // Notas do e-commerce livres, com o filtro marketplace → família → marca (2026-12-30)
  notasMarketplace: (filtro: { canal?: string; familia?: string; marca?: string }) =>
    api.get('/api/conferencia/marketplace/', { params: filtro }).then((r) => r.data),
  // Ponto 4 (leitura B): bipa a nota (chave do DANFE ou número) e pega/abre o pedido
  pegarDocumento: (body: { codigo?: string; pedido_id?: number }) =>
    api.post('/api/conferencia/pegar/', body).then((r) => r.data),
  // Devolve documento Atribuído (pegou sem querer / Pátio errou) — volta a Selecionado na sequência
  devolverAtribuicao: (id: number) =>
    api.post(`/api/conferencia/pedidos/${id}/devolver_atribuicao/`).then((r) => r.data),
  detalhe: (id: number) => api.get(`/api/conferencia/pedidos/${id}/`).then((r) => r.data),
  iniciar: (id: number, apontamento: { separado_por?: number; nao_identificado?: boolean }) =>
    api.post(`/api/conferencia/pedidos/${id}/iniciar/`, apontamento).then((r) => r.data),
  alterarSeparadoPor: (id: number, apontamento: { separado_por?: number; nao_identificado?: boolean }) =>
    api.post(`/api/conferencia/pedidos/${id}/separado_por/`, apontamento).then((r) => r.data),
  // Volume nasce com a embalagem do Senior escolhida (2026-12-01); tipo vem dela
  criarVolume: (id: number, embalagem: number) =>
    api.post(`/api/conferencia/pedidos/${id}/volumes/`, { embalagem }).then((r) => r.data),
  embalagens: () =>
    api.get('/api/conferencia/embalagens/')
      .then((r) => r.data.embalagens as import('@/lib/embalagem').Embalagem[]),
  bipar: (id: number, body: { item_id: number; qtd: number; codigo: string; volume_id: number }) =>
    api.post(`/api/conferencia/pedidos/${id}/bipar/`, body).then((r) => r.data),
  concluir: (id: number, sobras: { item_id: number; qtd: number }[] = []) =>
    api.post(`/api/conferencia/pedidos/${id}/concluir/`, { sobras }).then((r) => r.data),
  marcarNaoConforme: (id: number, motivo: string, detalhe?: string) =>
    api.post(`/api/conferencia/pedidos/${id}/nao_conforme/`, { motivo, detalhe }).then((r) => r.data),
  removerVolumeItem: (pedidoId: number, volumeId: number, volumeItemId: number) =>
    api.delete(`/api/conferencia/pedidos/${pedidoId}/volumes/${volumeId}/itens/${volumeItemId}/`)
      .then((r) => r.data),
  removerVolume: (pedidoId: number, volumeId: number) =>
    api.delete(`/api/conferencia/pedidos/${pedidoId}/volumes/${volumeId}/`).then((r) => r.data),
  // fardo fechado da fábrica: bipou a OP do Sisplan (só dígitos, < 13), lança o fardo inteiro
  fardo: (pedidoId: number, op: string) =>
    api.post(`/api/conferencia/pedidos/${pedidoId}/fardo/`, { op }).then((r) => r.data),
  // Leitura que a TELA recusou (o código não é de nenhum item pendente) — 2026-12-03, para o painel de
  // desempenho do conferente. Só avisa: não espera resposta nem mostra erro.
  leituraRecusada: (pedidoId: number, codigo: string) => {
    api.post(`/api/conferencia/pedidos/${pedidoId}/leitura_recusada/`, { codigo }).catch(() => {})
  },
  // Conferente move lançamentos inteiros entre volumes durante a conferência (2026-11-20)
  moverLancamentos: (pedidoId: number, body: {
    volume_item_ids: number[]
    destino: { volume_id: number } | { novo: { embalagem: number } }
  }) =>
    api.post(`/api/conferencia/pedidos/${pedidoId}/mover_lancamentos/`, body).then((r) => r.data as {
      ok: boolean; movidos: number; destino_id: number; volumes_apagados: number[]
    }),
}

export const pedidosApi = {
  listar: (params?: Record<string, string>) =>
    api.get('/api/pedidos/', { params }).then((r) => r.data),
  buscar: (id: number) => api.get(`/api/pedidos/${id}/`).then((r) => r.data),
}

export const fechamentosApi = {
  listar: () => api.get('/api/fechamentos/').then((r) => r.data as unknown[]),
}

export type SequenciaResumo = {
  id: number
  numero: number
  /** Nome livre do Pátio — hoje, a aba da planilha paralela (2026-11-17) */
  descricao: string
  status: 'aberta' | 'em_andamento' | 'concluida'
  criado_em: string
  concluida_em: string | null
  qtd_pedidos: number
  qtd_sem_conferente: number
  qtd_pendentes: number
  qtd_finalizados: number
}

export type SequenciaPedido = {
  id: number
  tipo?: string
  frete?: string
  pedidos_origem?: string[]
  transportadora?: string
  numero_externo: string
  cliente: string
  status: string
  conferente: number | null
  conferente_username: string | null
  atribuido_em: string | null
  qtd_itens: number
  embarque_numero?: string   // nota já num embarque do Senior (2026-11-24)
}

export const sequenciasApi = {
  listar: (status?: string) =>
    api.get('/api/sequencias/', { params: status ? { status } : {} })
      .then((r) => r.data as SequenciaResumo[]),
  criar: (pedidoIds: number[], descricao = '') =>
    api.post('/api/sequencias/', { pedido_ids: pedidoIds, descricao })
      .then((r) => r.data as SequenciaResumo & { adicionados: number[]; ignorados: number[] }),
  renomear: (id: number, descricao: string) =>
    api.patch(`/api/sequencias/${id}/`, { descricao }).then((r) => r.data as SequenciaResumo),
  detalhe: (id: number) =>
    api.get(`/api/sequencias/${id}/`)
      .then((r) => r.data as SequenciaResumo & { pedidos: SequenciaPedido[] }),
  adicionar: (id: number, pedidoIds: number[]) =>
    api.post(`/api/sequencias/${id}/adicionar/`, { pedido_ids: pedidoIds }).then((r) => r.data),
  remover: (id: number, pedidoIds: number[]) =>
    api.post(`/api/sequencias/${id}/remover/`, { pedido_ids: pedidoIds }).then((r) => r.data),
  atribuir: (id: number, pedidoIds: number[], conferenteId: number) =>
    api.post(`/api/sequencias/${id}/atribuir/`, {
      pedido_ids: pedidoIds,
      conferente_id: conferenteId,
    }).then((r) => r.data),
  excluir: (id: number) =>
    api.delete(`/api/sequencias/${id}/`).then((r) => r.data),
  relatorio: (id: number) =>
    api.get(`/api/sequencias/${id}/relatorio/`).then((r) => r.data as RelatorioSequencia),
}

export type RelatorioDocumento = {
  id: number
  tipo: string
  numero_externo: string
  frete: string
  frete_label: string
  transportadora?: string
  cliente: string
  status: string
  status_label: string
  conferente: string | null
  separado_por: string | null
  separador_nao_identificado: boolean
  volumes: { caixa: number; fardo: number; outro: number; total: number }
  unid_pedidas: number
  unid_conferidas: number
  conferido_em: string | null
  transferido_para: string | null
}

export type RelatorioSequencia = {
  sequencia: { id: number; numero: number; descricao?: string; status: string; criado_em: string; concluida_em: string | null }
  documentos: RelatorioDocumento[]
  linhas: { sku: string; descricao: string; caixa: number; fardo: number; outro: number; total: number }[]
  totais: { caixa: number; fardo: number; outro: number; total: number }
  volumes: Record<string, number>
}

export type ErroSeparacaoResumo = {
  separador_id: number | null
  nome: string
  nao_identificado: boolean
  sobras: number
  faltas: number
  total: number
  ocorrencias: number
}

export type ErroSeparacaoItem = {
  id: number
  criado_em: string
  tipo: 'a_mais' | 'a_menos'
  qtd: number
  sku: string | null
  descricao: string | null
  pedido_id: number
  tipo_doc?: string
  numero_externo: string
  separador: string | null
  registrado_por: string | null
}

export const errosApi = {
  listar: (params: { tipo?: string; separador?: string } = {}) =>
    api.get('/api/erros-separacao/', { params })
      .then((r) => r.data as { resumo: ErroSeparacaoResumo[]; erros: ErroSeparacaoItem[] }),
}

export type SeparadorCadastro = {
  id: number
  nome: string
  apelido: string
  documento: string
  tipo: 'extra' | 'funcionario'
  ativo: boolean
  criado_em: string
  liberado_hoje?: boolean
}

export type SeparadorLiberado = { id: number; nome: string; apelido: string }

export const separadoresApi = {
  listar: (params: { search?: string; ativos?: '1' } = {}) =>
    api.get('/api/separadores/', { params }).then((r) => r.data as SeparadorCadastro[]),
  criar: (dados: { nome: string; apelido?: string; documento?: string; tipo?: string }) =>
    api.post('/api/separadores/', dados).then((r) => r.data as SeparadorCadastro),
  atualizar: (id: number, dados: Partial<Pick<SeparadorCadastro, 'nome' | 'apelido' | 'documento' | 'tipo' | 'ativo'>>) =>
    api.patch(`/api/separadores/${id}/`, dados).then((r) => r.data as SeparadorCadastro),
  liberar: (separadorIds: number[], data?: string) =>
    api.post('/api/separadores/liberar/', { separador_ids: separadorIds, data }).then((r) => r.data),
  desliberar: (separadorIds: number[], data?: string) =>
    api.post('/api/separadores/desliberar/', { separador_ids: separadorIds, data }).then((r) => r.data),
  liberados: (data?: string) =>
    api.get('/api/separadores/liberados/', { params: data ? { data } : {} })
      .then((r) => r.data as SeparadorLiberado[]),
}

// Onde está um documento em qualquer status (2026-11-05) — as listas chamam quando a busca vem vazia
export type Localizacao = {
  id: number
  tipo: string
  numero_externo: string
  status: string
  status_label: string
  descricao: string
  via: string
  lista: 'vendas' | 'patio' | 'sequencia' | 'fechamentos' | 'conferidos' | 'embarcados' | 'nao_conformes' | 'cancelados' | 'devolucoes' | ''
  sequencia: number | null
  sequencia_numero: number | null
  conferente: string | null
}

export const supervisorApi = {
  localizar: (q: string) =>
    api.get('/api/pedidos/localizar/', { params: { q } }).then((r) => r.data as Localizacao[]),
  listarPendentes: (params: { search?: string; page?: number; tipo?: string; frete?: string; transportadora?: 'com' | 'sem' | '' } = {}) =>
    api.get('/api/pedidos/', { params: { status: 'pendente', ...params } }).then((r) => r.data),
  selecionar: (pedidoIds: number[]) =>
    api.post('/api/pedidos/selecionar/', { pedido_ids: pedidoIds }).then((r) => r.data),
  listarSelecionados: (params: { search?: string; page?: number; sem_sequencia?: '1'; ordem?: 'transportadora' } = {}) =>
    api.get('/api/pedidos/', { params: { status: 'selecionado', ...params } }).then((r) => r.data),
  listarConferentes: () =>
    api.get('/api/users/conferentes/').then((r) => r.data),
  // `transportadora`: 'com' | 'sem' filtra pela presença da transportadora (2026-11-09)
  // `etiqueta`: 'nao_impressa' = sem etiqueta de volume impressa (2026-11-26)
  listarConferidos: (params: { search?: string; page?: number; transportadora?: 'com' | 'sem' | ''; etiqueta?: 'nao_impressa' | 'impressa' | '' } = {}) =>
    api.get('/api/pedidos/', { params: { status: 'conferido', ...params } }).then((r) => r.data),
  // Embarcados (2026-11-24): nota num embarque do Senior. `conferencia`: 'com' = foi conferido
  // antes de sair | 'sem' = embarcou direto de Pendente/Selecionado.
  listarEmbarcados: (params: { search?: string; page?: number; conferencia?: 'com' | 'sem' | '' } = {}) =>
    api.get('/api/pedidos/', { params: { status: 'embarcado', ordem: 'embarque', ...params } }).then((r) => r.data),
  listarNaoConformes: () =>
    api.get('/api/nao-conformes/').then((r) => r.data),
  cancelarNaoConforme: (id: number) =>
    api.post(`/api/nao-conformes/${id}/cancelar/`).then((r) => r.data),
  // Só admin desde 2026-11-24 (devolve para Vendas); o caminho normal é o retomar
  retornarNaoConforme: (id: number) =>
    api.post(`/api/nao-conformes/${id}/retornar/`).then((r) => r.data),
  retomarNaoConforme: (id: number, modo: 'mesmo' | 'sequencia' = 'mesmo') =>
    api.post(`/api/nao-conformes/${id}/retomar/`, { modo }).then((r) => r.data),
  // Cancelados no Senior (ou pelo supervisor) com conferência a transferir
  listarCancelados: () =>
    api.get('/api/cancelados/').then((r) => r.data),
  buscarDestinosTransferencia: (id: number, q: string) =>
    api.get(`/api/cancelados/${id}/destinos/`, { params: { q } }).then((r) => r.data),
  transferirConferencia: (id: number, destinoId: number) =>
    api.post(`/api/cancelados/${id}/transferir/`, { destino_id: destinoId }).then((r) => r.data),
}

// ---------------------------------------------------------------------------
// Etiquetas de volume (ponto 7 da diretoria, 2026-10-07)
// ---------------------------------------------------------------------------

export type ImpressaoEtiqueta = {
  id: number
  criado_em: string
  canal: 'rede' | 'agente' | 'navegador'
  canal_label: string
  /** na_fila = job esperando o agente USB imprimir; vira ok/erro quando ele confirma (2026-11-11) */
  status: 'ok' | 'erro' | 'na_fila'
  impressora: string | null
  impressora_id: number | null
  qtd_etiquetas: number
  automatica: boolean
  usuario: string | null
  erro: string
  /** Reimpressão só de alguns volumes (2026-11-19): números e o texto "12-30, 35"; null = todos */
  volumes?: number[] | null
  volumes_texto?: string
}

export type ImpressoraEtiqueta = {
  id: number
  nome: string
  modelo: string
  tipo_conexao: 'rede' | 'usb'
  mesa: string
  ip: string | null
  porta: number
  ultimo_heartbeat: string | null
  padrao: boolean
}

export type EtiquetaPendente = {
  id: number
  tipo: string
  numero_externo: string
  frete: string
  cliente: string
  transportadora: string
  conferido_em: string | null
  conferente: string | null
  sequencia_numero: number | null
  qtd_volumes: number
  nf_numero?: string
  pronta: boolean
  /** Por que não está pronta (sem_transportadora | sem_nf); null = pronta */
  bloqueio?: BloqueioEtiqueta | null
  ultimo_erro: string | null
  /** Job esperando o agente USB (2026-11-11); null = nenhum. Não mandar de novo enquanto houver. */
  na_fila: { impressora: string | null; desde: string } | null
}

/** Motivo de a etiqueta não poder sair agora (regra única no backend, 2026-10-27) */
export type BloqueioEtiqueta = { codigo: string; mensagem: string }

/** Texto curto para o botão desabilitado */
export function rotuloBloqueio(b: BloqueioEtiqueta | null | undefined): string {
  if (!b) return ''
  if (b.codigo === 'sem_transportadora') return 'sem transportadora'
  if (b.codigo === 'sem_nf') return 'sem NF emitida'
  if (b.codigo === 'volumes_divergentes') return 'volumes ≠ NF'
  if (b.codigo === 'em_cotacao') return 'em cotação de frete'   // 2026-11-26
  return 'indisponível'
}

/** Veredito da impressão automática devolvido pelo concluir */
export type VereditoEtiqueta = {
  resultado: 'enfileirada' | 'sem_transportadora' | 'sem_nf' | 'volumes_divergentes' | 'sem_impressora_padrao' | 'desligada' | 'erro'
    | 'nao_conferido' | 'pedido_cancelado' | 'sem_volumes' | 'em_cotacao'
  impressora: string | null
  /** a carta de correção dos volumes foi agendada para sair sozinha (2026-11-26) */
  carta_automatica?: boolean
  impressora_id?: number
  mensagem?: string
  qtd_volumes: number
}

export const impressaoApi = {
  // `volumes` (2026-11-19) = "12-30, 35": só esses volumes (reimpressão); sem ele, todos
  imprimir: (pedidoId: number, body: { impressora_id?: number; volumes?: string }) =>
    api.post(`/api/impressao/pedidos/${pedidoId}/imprimir/`, body)
      // `minha_impressora` vem quando esta foi a primeira impressora escolhida pelo conferente e
      // ficou gravada como a dele (2026-11-26)
      .then((r) => r.data as { resultado: string; erro: string | null; impressao: ImpressaoEtiqueta; minha_impressora?: { id: number; nome: string } }),
  pendentes: () =>
    api.get('/api/impressao/pendentes/')
      // `aguardando_transportadora` = aguardando o Senior (transportadora ou, com exige_nf, a NF)
      .then((r) => r.data as { prontas: EtiquetaPendente[]; aguardando_transportadora: EtiquetaPendente[]; exige_nf?: boolean }),
  impressoras: () =>
    api.get('/api/impressao/impressoras/')
      // `minha` = impressora do próprio usuário (as etiquetas dele saem nela sozinhas)
      .then((r) => r.data as { impressoras: ImpressoraEtiqueta[]; impressora_padrao: number | null; automatica: boolean; exige_nf?: boolean; minha?: number | null }),
  // Impressora do conferente (2026-11-26): null = perguntar sempre
  definirMinhaImpressora: (impressoraId: number | null) =>
    api.put('/api/impressao/minha-impressora/', { impressora_id: impressoraId })
      .then((r) => r.data as { impressora: { id: number; nome: string } | null }),
}

// Painel "agora no galpão" (observabilidade, 2026-10-08)
export type AgoraConferente = {
  conferente: string
  em_conferencia: {
    id: number
    tipo: string
    numero_externo: string
    cliente: string
    sequencia: number | null
    separado_por: string | null
    iniciada_em: string | null
    ha_min: number | null
    ultimo_bip_em: string | null
    sem_bip_min: number | null
    qtd_pedida: number
    qtd_separada: number
  } | null
  atribuidos: number
  bips_1h: number
  conferidos_hoje: number
  parado: boolean
}

export type AgoraPainel = {
  gerado_em: string
  conferentes: AgoraConferente[]
  sem_iniciar: { id: number; tipo: string; numero_externo: string; conferente: string | null; sequencia: number | null; ha_min: number | null }[]
  filas: {
    selecionados_sem_sequencia: number
    selecionados_em_sequencia: number
    atribuidos: number
    atribuido_mais_antigo_min: number | null
    em_conferencia: number
    aguardando_fechamento: number
    nao_conformes: number
    cancelados_a_transferir: number
    etiquetas_prontas: number
    etiquetas_aguardando_transportadora: number
    conferidos_hoje: number
    conferidos_1h: number
    bips_1h: number
    bips_hoje: number
    divergencias_hoje: number
    cancelados_hoje: number
  }
  sequencias: {
    id: number; numero: number; descricao?: string; status: string; total: number; selecionados: number; atribuidos: number
    em_conferencia: number; finalizados: number; outros: number; conferentes: string[]; criado_em: string
  }[]
  por_hora: { hora: string; bips: number; conferidos: number }[]
  parado_apos_min: number
  sem_iniciar_apos_min: number
}

export const agoraApi = {
  painel: () => api.get('/api/agora/').then((r) => r.data as AgoraPainel),
}

// ---------------------------------------------------------------------------
// Embarque conferido por volume (2026-11-28) — perfil embarcador; regras em apps/embarques
// ---------------------------------------------------------------------------
export type EmbarqueSepara = {
  id: number; numero: number; status: 'aberto' | 'fechado' | 'cancelado'; status_label: string
  codtra: string; transportadora: string; placa: string; motorista: string; observacao: string
  criado_em: string; criado_por: string | null; fechado_em: string | null; fechado_por: string | null
  divergencias_no_fechamento: string[]
  notas?: number; volumes_lidos?: number
}
export type EmbarqueLeitura = {
  id: number; origem: 'qr' | 'chave' | 'numero' | 'manual'; origem_label: string
  volume_numero: number | null; lido_em: string; lido_por: string | null
}
export type EmbarqueNotaResumo = {
  id: number; pedido_id: number; tipo: string; numero_externo: string; nf_numero: string
  cliente: string; transportadora: string; status: string
  esperados: number | null; lidos: number; situacao: 'ok' | 'falta' | 'sobra' | 'sem_referencia'
  sem_conferencia: boolean; avisos: string[]; volumes_faltando: number[]
  ultimo_volume_numero: number | null; embarque_senior: string | null; leituras: EmbarqueLeitura[]
}
export type EmbarquePendente = {
  pedido_id: number; tipo: string; numero_externo: string; nf_numero: string; cliente: string
  volumes: number; conferido_em: string | null; em_cotacao: boolean
}
export type EmbarqueResumo = {
  embarque: EmbarqueSepara
  notas: EmbarqueNotaResumo[]
  pendentes: EmbarquePendente[]
  pendentes_total: number
  totais: { notas: number; ok: number; falta: number; sobra: number; sem_referencia: number
            sem_conferencia: number; volumes_lidos: number; volumes_esperados: number }
  embarques_senior: string[]
  // só na resposta do fechar
  fechado?: boolean; precisa_confirmar?: boolean; divergencias?: string[]
}
export type EmbarqueBipe = {
  resultado: 'ok'; avisos: string[]; nota: EmbarqueNotaResumo; volume_numero: number | null
  totais: EmbarqueResumo['totais']
}
export const embarquesApi = {
  listar: (status?: string) =>
    api.get('/api/embarques/', { params: status ? { status } : {} }).then((r) => r.data as { embarques: EmbarqueSepara[] }),
  transportadoras: () =>
    api.get('/api/embarques/transportadoras/').then((r) => r.data as { transportadoras: { codtra: string; transportadora: string; notas: number }[] }),
  criar: (dados: { codtra: string; transportadora: string; placa?: string; motorista?: string; observacao?: string }) =>
    api.post('/api/embarques/', dados).then((r) => r.data as EmbarqueSepara),
  detalhe: (id: number) => api.get(`/api/embarques/${id}/`).then((r) => r.data as EmbarqueResumo),
  editar: (id: number, dados: { placa?: string; motorista?: string; observacao?: string }) =>
    api.patch(`/api/embarques/${id}/`, dados).then((r) => r.data as EmbarqueResumo),
  bipar: (id: number, codigo: string) =>
    api.post(`/api/embarques/${id}/bipar/`, { codigo }).then((r) => r.data as EmbarqueBipe),
  incluir: (id: number, codigo: string) =>
    api.post(`/api/embarques/${id}/incluir/`, { codigo }).then((r) => r.data as EmbarqueNotaResumo),
  confirmar: (id: number, notaId: number, quantidade: number) =>
    api.post(`/api/embarques/${id}/notas/${notaId}/confirmar/`, { quantidade }).then((r) => r.data as EmbarqueNotaResumo),
  apagarLeitura: (id: number, leituraId: number) =>
    api.delete(`/api/embarques/${id}/leituras/${leituraId}/`).then((r) => r.data as EmbarqueResumo),
  removerNota: (id: number, notaId: number) =>
    api.delete(`/api/embarques/${id}/notas/${notaId}/`).then((r) => r.data as EmbarqueResumo),
  fechar: (id: number, confirmar = false) =>
    api.post(`/api/embarques/${id}/fechar/`, { confirmar }).then((r) => r.data as EmbarqueResumo),
  reabrir: (id: number) => api.post(`/api/embarques/${id}/reabrir/`).then((r) => r.data as EmbarqueResumo),
  cancelar: (id: number) => api.post(`/api/embarques/${id}/cancelar/`).then((r) => r.data as EmbarqueResumo),
}

// Doca (2026-12-02) — o que já chegou na frente para embarcar; regras em apps/embarques/doca.py
export type DocaTotais = {
  notas: number; notas_completas: number; notas_na_doca: number
  volumes: number; volumes_na_doca: number
  m3: number; m3_na_doca: number; sem_medida: number; sem_medida_na_doca: number
}
export type DocaTransportadora = DocaTotais & { codtra: string; transportadora: string }
export type DocaMedidas = { comprimento: number; largura: number; altura: number }
export type DocaVolume = {
  id: number; numero: number; na_doca: boolean; embalagem: string; tipo: string
  medidas: DocaMedidas | null; m3: number; peso_kg: number | null   // peso: ainda não existe no Separa
  lido_em: string | null; lido_por: string | null; origem: 'qr' | 'nota_inteira' | null
}
export type DocaNota = {
  pedido_id: number; tipo: string; numero_externo: string; nf_numero: string; cliente: string
  codtra: string; transportadora: string; conferido_em: string | null; em_cotacao: boolean; nf_volumes: number | null
  volumes: DocaVolume[]; na_doca: number; total: number; completa: boolean; faltam: number[]
  m3: number; sem_medida: number
}
export type DocaDetalhe = { codtra: string; transportadora: string; notas: DocaNota[]; totais: DocaTotais; gerado_em: string }
export type DocaBipe = { resultado: 'ok'; avisos: string[]; volume_numero: number | null; marcados?: number; nota: DocaNota }
export type Veiculo = {
  placa: string; descricao: string; comprimento_cm: number; largura_cm: number; altura_cm: number
  peso_max_kg: number | null; m3: number; atualizado_em: string
}
/** codtra vazio vai na URL como "_" */
export const codtraUrl = (codtra: string) => encodeURIComponent(codtra || '_')

export const docaApi = {
  painel: () => api.get('/api/doca/').then((r) => r.data as { transportadoras: DocaTransportadora[]; totais: DocaTotais; gerado_em: string }),
  transportadora: (codtra: string) => api.get(`/api/doca/transportadoras/${codtraUrl(codtra)}/`).then((r) => r.data as DocaDetalhe),
  bipar: (codigo: string, notaInteira = false) =>
    api.post('/api/doca/bipar/', { codigo, ...(notaInteira ? { nota_inteira: true } : {}) }).then((r) => r.data as DocaBipe),
  tirarVolume: (volumeId: number) => api.delete(`/api/doca/volumes/${volumeId}/`).then((r) => r.data as { nota: DocaNota }),
  tirarNota: (pedidoId: number) => api.delete(`/api/doca/notas/${pedidoId}/`).then((r) => r.data as { nota: DocaNota }),
  veiculos: () => api.get('/api/doca/veiculos/').then((r) => r.data as { veiculos: Veiculo[] }),
  veiculo: (placa: string) => api.get(`/api/doca/veiculos/${encodeURIComponent(placa)}/`).then((r) => r.data as Veiculo),
  salvarVeiculo: (placa: string, dados: { comprimento_cm: number; largura_cm: number; altura_cm: number; peso_max_kg?: number | null; descricao?: string }) =>
    api.put(`/api/doca/veiculos/${encodeURIComponent(placa)}/`, dados).then((r) => r.data as Veiculo),
}
