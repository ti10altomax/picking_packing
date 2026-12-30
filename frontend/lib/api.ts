import axios from 'axios'

// URLs relativas — o Next.js faz o proxy /api/* para o backend internamente.
// Funciona em HTTP e HTTPS sem mixed content.
export const api = axios.create({
  baseURL: '',
  headers: { 'Content-Type': 'application/json' },
})

api.interceptors.request.use((config) => {
  if (typeof window !== 'undefined') {
    const token = localStorage.getItem('access_token')
    if (token) config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config
    if (error.response?.status === 401 && !original._retry) {
      original._retry = true
      const refresh = typeof window !== 'undefined' ? localStorage.getItem('refresh_token') : null
      if (refresh) {
        try {
          const { data } = await axios.post('/api/auth/token/refresh/', { refresh })
          localStorage.setItem('access_token', data.access)
          original.headers.Authorization = `Bearer ${data.access}`
          return api(original)
        } catch {
          localStorage.removeItem('access_token')
          localStorage.removeItem('refresh_token')
          window.location.href = '/login'
        }
      } else {
        if (typeof window !== 'undefined') window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  }
)

export const pedidosApi = {
  listar: (params?: Record<string, string>) =>
    api.get('/api/pedidos/', { params }).then((r) => r.data),
  buscar: (id: number) =>
    api.get(`/api/pedidos/${id}/`).then((r) => r.data),
  biparItem: (id: number, codigo: string, manual = false) =>
    api.post(`/api/pedidos/${id}/bipar_item/`, { codigo, manual }).then((r) => r.data),
  cancelarItem: (pedidoId: number, itemId: number) =>
    api.post(`/api/pedidos/${pedidoId}/cancelar_item/`, { item_id: itemId }).then((r) => r.data),
  marcarFalta: (pedidoId: number, itemId: number) =>
    api.post(`/api/pedidos/${pedidoId}/marcar_falta/`, { item_id: itemId }).then((r) => r.data),
  atribuirEndereco: (id: number, endereco: string) =>
    api.post(`/api/pedidos/${id}/atribuir_endereco/`, { endereco }).then((r) => r.data),
  // LEGADO (escopo antigo) — endpoint congelado mantém o nome antigo
  finalizarSeparacao: (id: number, endereco: string) =>
    api.post(`/api/pedidos/${id}/finalizar_separacao/`, { endereco }).then((r) => r.data),
}

export const etiquetasApi = {
  listarImpressoras: () =>
    api.get('/api/etiquetas/impressoras/').then((r) => r.data),
  criarLote: (impressoraId: number) =>
    api.post('/api/etiquetas/lotes/criar/', { impressora_id: impressoraId }).then((r) => r.data),
  getLote: (id: number) =>
    api.get(`/api/etiquetas/lotes/${id}/`).then((r) => r.data),
  confirmarPedido: (loteId: number, codigo: string) =>
    api.post(`/api/etiquetas/lotes/${loteId}/confirmar/`, { codigo }).then((r) => r.data),
  finalizarLote: (loteId: number) =>
    api.post(`/api/etiquetas/lotes/${loteId}/finalizar/`).then((r) => r.data),
  loteAtivo: () =>
    api.get('/api/etiquetas/lotes/ativo/').then((r) => r.data),
}

export const conferenciaApi = {
  // `secao_marketplace=1`: esta tela mostra as notas do e-commerce na lista com filtro (2026-12-30),
  // então o servidor não as repete em "Disponíveis na sequência"
  listarAtribuidos: () =>
    api.get('/api/conferencia/pedidos/', { params: { secao_marketplace: 1 } }).then((r) => r.data),
  // Notas do e-commerce livres, com o filtro marketplace → família → marca (2026-12-30)
  notasMarketplace: (filtro: { canal?: string; familia?: string; marca?: string }) =>
    api.get('/api/conferencia/marketplace/', { params: filtro }).then((r) => r.data),
  // Ponto 4 (leitura B): bipa a nota (chave do DANFE ou número) e pega/abre o pedido
  pegarDocumento: (body: { codigo?: string; pedido_id?: number }) =>
    api.post('/api/conferencia/pegar/', body).then((r) => r.data),
  // Devolve documento Atribuído (pegou sem querer / Pátio errou) — volta a Selecionado na sequência
  devolverAtribuicao: (id: number) =>
    api.post(`/api/conferencia/pedidos/${id}/devolver_atribuicao/`).then((r) => r.data),
  detalhe: (id: number) =>
    api.get(`/api/conferencia/pedidos/${id}/`).then((r) => r.data),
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

export type Divergencia = {
  id: number
  criado_em: string
  codigo_bipado: string
  qtd: number
  observacao: string
  /** 'alias' = entrou pelo código alternativo cadastrado no Django Admin, sem liberação à mão (2026-11-17) */
  origem?: 'alias' | 'supervisor'
  vinculado_por: string | null
  sku: string
  descricao: string
  ean: string
  pedido_id: number
  tipo?: string
  numero_externo: string
}

export type Fechamento = {
  id: number
  tipo?: string
  numero_externo: string
  cliente: string
  conferente: string | null
  separado_por: string | null
  separador_nao_identificado: boolean
  sequencia_numero: number | null
  sobras: { sku: string | null; descricao: string | null; qtd: number }[]
}

export const divergenciasApi = {
  listar: () =>
    api.get('/api/divergencias/').then((r) => r.data as Divergencia[]),
  liberar: (pedidoId: number, dados: { item_id: number; codigo: string; qtd: number; observacao?: string }) =>
    api.post(`/api/conferencia/pedidos/${pedidoId}/liberar_divergencia/`, dados).then((r) => r.data),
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
  listar: (params: { tipo?: string; separador?: string; data_inicio?: string; data_fim?: string } = {}) =>
    api.get('/api/erros-separacao/', { params })
      .then((r) => r.data as { resumo: ErroSeparacaoResumo[]; erros: ErroSeparacaoItem[] }),
}

export const fechamentosApi = {
  listar: () =>
    api.get('/api/fechamentos/').then((r) => r.data as Fechamento[]),
  fechar: (pedidoId: number) =>
    api.post(`/api/fechamentos/${pedidoId}/fechar/`).then((r) => r.data),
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
  /** Documentos em Não conforme na sequência e o mais antigo deles (2026-12-17) */
  qtd_nao_conforme?: number
  nao_conforme_desde?: string | null
  /** Notas do e-commerce que ainda esperam a etiqueta do marketplace (2026-12-23) */
  qtd_aguardando_etiqueta?: number
  /** Sequência criada sozinha pela entrada do e-commerce (uma por dia) */
  automatica?: boolean
}

/** Andamento da nota do e-commerce no marketplace (2026-12-23) */
export type MarketplaceResumo = {
  canal: string
  canal_label: string
  pedido: string
  etapa: string
  etapa_label: string
  parada: string
  parada_label: string
  detalhe: string
  rastreio: string
  tem_etiqueta: boolean
  liberada_em: string | null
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
  em_cotacao?: boolean       // cotação de frete: etiqueta segura (2026-11-26)
  aguardando_etiqueta?: boolean          // e-commerce: só confere depois da etiqueta do marketplace (2026-12-23)
  marketplace?: MarketplaceResumo | null
}

export const sequenciasApi = {
  /** `comPendencia`: junta as concluídas que ainda têm documento em Não conforme (lista do Pátio). */
  listar: (status?: string, comPendencia = false) =>
    api.get('/api/sequencias/', {
      params: { ...(status ? { status } : {}), ...(comPendencia ? { com_pendencia: '1' } : {}) },
    })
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

export type Paginado<T> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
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
  lista: 'vendas' | 'patio' | 'sequencia' | 'fechamentos' | 'conferidos' | 'embarcados' | 'nao_conformes' | 'cancelados' | 'devolucoes' | 'conferidos_fora' | ''
  sequencia: number | null
  sequencia_numero: number | null
  conferente: string | null
}

// Uma linha de `buscar_lote` (lista de notas colada em Vendas, 2026-11-13): a localização
// mais o que se olha antes de enviar.
export type LinhaLote = Localizacao & {
  cliente: string
  transportadora: string
  frete: string
  qtd_itens: number
  pedidos_origem: string[]
}
export type BuscaLote = {
  // origem: 'separa' já estava aqui · 'senior' foi trazida do Senior agora · 'nenhum' não achou
  resultados: { numero: string; origem: 'separa' | 'senior' | 'nenhum'; documentos: LinhaLote[] }[]
  invalidos: string[]
  senior_consultadas: number
  senior_falhou: boolean
}

export type DocSemTransportadora = {
  id: number
  tipo: string
  numero_externo: string
  pedidos_origem: string[]
  nf_numero: string
  cliente: string
  frete: string
  frete_label: string
  conferido_em: string | null
  conferente: string | null
  /** volumes com itens na conferência */
  volumes: number
  /** quantidade de volumes da nota no Senior; null = ainda não lida */
  nf_volumes: number | null
}

export type RelatorioSemTransportadora = {
  gerado_em: string
  /** false = o Senior não respondeu; a lista usa a última leitura automática */
  senior_consultado: boolean
  /** notas que já tinham transportadora no Senior e saíram da lista nesta consulta */
  preenchidas_agora: number
  documentos: DocSemTransportadora[]
}

/** Relatório do Pátio: notas livres do e-commerce agrupadas por produto (2026-12-30) */
export type NotaRelatorioEcommerce = {
  id: number
  numero_externo: string
  /** peças DESTE produto na nota */
  qtd: number
  canal: string
  canal_label: string
  pedido_marketplace: string
  sequencia: number | null
  /** a nota tem também outros produtos (aparece no bloco de cada um) */
  outros_produtos: number
  mista: boolean
}

export type ProdutoRelatorioEcommerce = {
  sku: string
  descricao: string
  familia: string
  marca: string
  pecas: number
  qtd_notas: number
  notas: NotaRelatorioEcommerce[]
}

export type RelatorioEcommerce =
  | { ativo: false }
  | {
      ativo: true
      gerado_em: string
      total_notas: number
      total_pecas: number
      total_produtos: number
      canais: { nome: string; qtd: number }[]
      /** notas que ainda esperam a etiqueta do marketplace (entram sozinhas): não estão no relatório */
      aguardando_etiqueta: number
      /** notas paradas (marketplace sem integração, pendência): não entram sozinhas */
      paradas: number
      cortado: boolean
      classes_pendentes: boolean
      produtos: ProdutoRelatorioEcommerce[]
    }

export const supervisorApi = {
  localizar: (q: string) =>
    api.get('/api/pedidos/localizar/', { params: { q } }).then((r) => r.data as Localizacao[]),
  // `para`: 'vendas' (default, busca no Senior o que falta) | 'patio' (só o que já está no Separa)
  buscarLote: (numeros: string[], para: 'vendas' | 'patio' | 'consulta' = 'vendas') =>
    api.post('/api/pedidos/buscar_lote/', { numeros, para }).then((r) => r.data as BuscaLote),
  listarPendentes: (params: { search?: string; page?: number; tipo?: string; frete?: string; transportadora?: 'com' | 'sem' | '' } = {}) =>
    api.get('/api/pedidos/', {
      params: { status: 'pendente', ...params },
    }).then((r) => r.data),
  selecionar: (pedidoIds: number[]) =>
    api.post('/api/pedidos/selecionar/', { pedido_ids: pedidoIds }).then((r) => r.data),
  listarSelecionados: (params: { search?: string; page?: number; sem_sequencia?: '1'; ordem?: 'transportadora' } = {}) =>
    api.get('/api/pedidos/', {
      params: { status: 'selecionado', ...params },
    }).then((r) => r.data),
  listarConferentes: () =>
    api.get('/api/users/conferentes/').then((r) => r.data),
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
  // Devolução (2026-12-01): nota que vai ser devolvida — a conferência para. Só no Separa.
  listarDevolucoes: (params: { search?: string; page?: number } = {}) =>
    api.get('/api/pedidos/', { params: { status: 'devolucao', ...params } }).then((r) => r.data),
  marcarDevolucao: (id: number, motivo: string) =>
    api.post(`/api/pedidos/${id}/devolucao/`, { devolucao: true, motivo }).then((r) => r.data),
  desfazerDevolucao: (id: number) =>
    api.post(`/api/pedidos/${id}/devolucao/`, { devolucao: false }).then((r) => r.data),
  // Conferido fora do Separa (2026-12-03): o galpão conferiu sem o Separa. Só Sup. Pátio e admin.
  listarConferidosFora: (params: { search?: string; page?: number } = {}) =>
    api.get('/api/pedidos/', { params: { status: 'conferido_fora', ...params } }).then((r) => r.data),
  // Devolver para Vendas pelo Pátio (2026-12-03): Selecionado ou Atribuído sem volume → Pendente
  devolverParaVendas: (ids: number[], motivo = '') =>
    api.post('/api/pedidos/devolver_vendas/', { ids, motivo }).then((r) => r.data as {
      devolvidos: number[]; recusados: { id: number; numero_externo: string | null; erro: string }[]
    }),
  marcarConferidoFora: (ids: number[], motivo = '') =>
    api.post('/api/pedidos/conferido_fora/', { ids, motivo }).then((r) => r.data as {
      marcados: number[]; recusados: { id: number; numero_externo: string | null; erro: string }[]
    }),
  desfazerConferidoFora: (id: number) =>
    api.post(`/api/pedidos/${id}/conferido_fora/`, { conferido_fora: false }).then((r) => r.data),
  // `transportadora`: 'com' | 'sem' filtra pela presença da transportadora (2026-11-09)
  // `etiqueta`: 'nao_impressa' = sem etiqueta de volume impressa (2026-11-26)
  // `ids`: "1,2,3" = só os documentos da lista colada (2026-11-26)
  // `conferido_de` / `conferido_ate` (AAAA-MM-DD, os dois inclusive) e `conferente` (id): por dia e por
  // quem conferiu (2026-12-03); com data, a lista sai pela hora da conferência
  listarConferidos: (params: { search?: string; page?: number; transportadora?: 'com' | 'sem' | ''; etiqueta?: 'nao_impressa' | 'impressa' | ''; ids?: string; conferido_de?: string; conferido_ate?: string; conferente?: number } = {}) =>
    api.get('/api/pedidos/', {
      params: { status: 'conferido', ...params },
    }).then((r) => r.data),
  // Quem conferiu os documentos que estão em Conferidos — opções do filtro "Conferente"
  conferentesDosConferidos: () =>
    api.get('/api/conferidos/conferentes/').then((r) => r.data as { conferentes: { id: number; username: string; nome: string; qtd: number }[] }),
  // Embarcados (2026-11-24): nota que entrou num embarque do Senior. `conferencia`:
  // 'com' = passou pela conferência antes de sair | 'sem' = embarcou direto de Pendente/Selecionado.
  // A busca também acha por embarque, placa, motorista e transportadora.
  listarEmbarcados: (params: { search?: string; page?: number; conferencia?: 'com' | 'sem' | ''; ids?: string } = {}) =>
    api.get('/api/pedidos/', {
      params: { status: 'embarcado', ordem: 'embarque', ...params },
    }).then((r) => r.data),
  // Relatório das notas conferidas que ainda precisam de transportadora (2026-11-23).
  // O backend relê a transportadora no Senior antes de responder.
  relatorioSemTransportadora: () =>
    api.get('/api/conferidos/sem_transportadora/').then((r) => r.data as RelatorioSemTransportadora),
  // Relatório do e-commerce (Pátio, 2026-12-30): notas livres por produto, da maior soma para a menor
  relatorioEcommerce: () =>
    api.get('/api/conferencia/marketplace/relatorio/').then((r) => r.data as RelatorioEcommerce),
  // Devolver para Vendas (admin, 2026-11-16): Conferido → Pendente, apaga volumes e zera o separado
  // Em cotação de frete (2026-11-26): segura a etiqueta de volume até a transportadora mudar
  cotacao: (id: number, emCotacao: boolean) =>
    api.post(`/api/pedidos/${id}/cotacao/`, { em_cotacao: emCotacao })
      .then((r) => r.data as {
        id: number; em_cotacao: boolean; codtra?: string; transportadora?: string
        etiqueta_bloqueio: BloqueioEtiqueta | null; etiqueta_aguardando?: boolean
      }),
  devolverConferido: (id: number, motivo?: string) =>
    api.post(`/api/conferidos/${id}/devolver/`, { motivo: motivo ?? '' }).then((r) => r.data),
  // Trocar o separador de um Conferido (Sup. Pátio/admin, 2026-12-09); as sobras/faltas vão junto
  trocarSeparadorConferido: (id: number, apontamento: { separado_por?: number; nao_identificado?: boolean }) =>
    api.post(`/api/conferidos/${id}/separador/`, apontamento).then((r) => r.data as {
      ok: boolean; separado_por: number | null; separado_por_nome: string
      separador_nao_identificado: boolean; erros_separacao_movidos: number
    }),
  // Mover lançamentos inteiros entre volumes de um Conferido / Aguardando fechamento (2026-11-19)
  moverLancamentos: (id: number, body: {
    volume_item_ids: number[]
    destino: { volume_id: number } | { novo: { embalagem: number } }
  }) =>
    api.post(`/api/conferidos/${id}/mover_lancamentos/`, body).then((r) => r.data as {
      ok: boolean; movidos: number; destino_id: number; volumes_apagados: number[]
      volumes: import('@/components/pedidos/ItensPorVolume').VolumeDoc[]
      etiqueta_bloqueio: BloqueioEtiqueta | null; etiqueta_impressa: boolean
    }),
}

export const adminApi = {
  listarImpressoras: () =>
    api.get('/api/etiquetas/admin/impressoras/').then((r) => r.data),
  criarImpressora: (dados: Record<string, unknown>) =>
    api.post('/api/etiquetas/admin/impressoras/', dados).then((r) => r.data),
  getImpressora: (id: number) =>
    api.get(`/api/etiquetas/admin/impressoras/${id}/`).then((r) => r.data),
  editarImpressora: (id: number, dados: Record<string, unknown>) =>
    api.patch(`/api/etiquetas/admin/impressoras/${id}/`, dados).then((r) => r.data),
  desativarImpressora: (id: number) =>
    api.delete(`/api/etiquetas/admin/impressoras/${id}/`),
  testarImpressora: (id: number) =>
    api.post(`/api/etiquetas/admin/impressoras/${id}/testar/`).then((r) => r.data),
  listarAgents: () =>
    api.get('/api/etiquetas/admin/agents/').then((r) => r.data),
}

export type TokensLogin = { access: string; refresh: string }

/** Resposta do login quando falta a segunda etapa (2026-12-23): admin e supervisores, com os
 *  dois fatores ligados, recebem isto no lugar dos tokens. `cadastrar` = primeiro acesso, vem
 *  o segredo para o QR Code; `verificar` = só o código. */
export type DesafioDoisFatores = {
  dois_fatores: 'verificar' | 'cadastrar'
  desafio: string
  validade_s: number
  usuario?: string
  segredo?: string
  uri?: string
}

export const authApi = {
  // `dois_fatores: true` avisa o servidor que esta tela sabe pedir o código
  login: (username: string, password: string) =>
    axios.post('/api/auth/token/', { username, password, dois_fatores: true })
      .then((r) => r.data as TokensLogin | DesafioDoisFatores),
  verificarCodigo: (desafio: string, codigo: string) =>
    axios.post('/api/auth/dois-fatores/', { desafio, codigo }).then((r) => r.data as TokensLogin),
}

// ---------------------------------------------------------------------------
// Etiquetas de volume (ponto 7 da diretoria, 2026-10-07)
// ---------------------------------------------------------------------------

export type EtiquetaItem = { sku: string; descricao: string; ean: string; qtd: number }

export type EtiquetaVolume = {
  volume: { id: number; numero: number; tipo: string; tipo_label: string; identificador: string }
  /** QR: chave do DANFE + id do volume, só dígitos (2026-11-28); vazio sem chave */
  qr?: string
  pagina: number
  total_paginas: number
  /** compacta: 2 ou 3 (3 só com quantidades de até 2 dígitos e SKUs de até 16 caracteres, mesma fonte); padrao: 1 */
  colunas: number
  itens_por_pagina: number
  itens: EtiquetaItem[]
  qtd_unidades: number
  qtd_itens: number
}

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

export type ModeloEtiqueta = 'padrao' | 'compacta'

export type EtiquetasPedido = {
  /** padrao = descrição + SKU (10 por etiqueta); compacta = só SKU em 18 linhas × 2 ou 3 colunas */
  modelo: ModeloEtiqueta
  modelo_label: string
  itens_por_pagina: number   // máximo do modelo; o real é `etiquetas[i].itens_por_pagina`
  colunas: number
  linhas: number
  pedido: {
    id: number; tipo: string; tipo_label: string; numero_externo: string; codfil: string; codsnf: string
    cliente: string; transportadora: string; codtra: string; frete: string; frete_label: string
    conferido_em: string | null; conferente: string | null; sequencia_numero: number | null
    /** NF emitida do pedido (vínculo E140IPV); vazio enquanto não faturado. Em documento NF fica vazio */
    nf_numero: string; nf_codsnf: string
    /** Chave de acesso do DANFE (44 dígitos) e volumes da NF no Senior — 2026-11-09 */
    nf_chave: string; nf_volumes: number | null
  }
  /** O que vai no código de barras: a chave do DANFE quando existe, senão a NF, senão o pedido.
   *  `texto` é o que vai escrito embaixo (chave em grupos de 4). */
  barra: { valor: string; rotulo: 'DANFE' | 'NF' | 'PEDIDO'; texto: string }
  total_volumes: number
  etiquetas: EtiquetaVolume[]
  rodape: { titulo: string; subtitulo: string; responsabilidades: string[] }
  gerado_em: string
  bloqueio: { codigo: string; mensagem: string } | null
  impressoes: ImpressaoEtiqueta[]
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
  /** Volumes da NF no Senior (qtdemb); null = ainda não lido — 2026-11-09 */
  nf_volumes: number | null
  nf_numero: string
  pronta: boolean
  /** Por que não está pronta (sem_transportadora | sem_nf | volumes_divergentes); null = pronta */
  bloqueio: BloqueioEtiqueta | null
  ultimo_erro: string | null
  /** Job esperando o agente USB (2026-11-11); null = nenhum. Não mandar de novo enquanto houver. */
  na_fila: { impressora: string | null; desde: string } | null
}

/** Motivo de a etiqueta não poder sair agora (regra única no backend) */
export type BloqueioEtiqueta = { codigo: string; mensagem: string }

/** Linha de Admin → Impressoras: o conferente e a impressora em que as etiquetas dele saem (2026-11-26) */
export type ConferenteImpressora = {
  id: number
  username: string
  nome: string
  impressora_id: number | null
  impressora: string | null
  impressora_ativa: boolean | null
}

/** Veredito da impressão automática devolvido pelo concluir / fechar sobra */
export type VereditoEtiqueta = {
  resultado: 'enfileirada' | 'sem_transportadora' | 'sem_nf' | 'volumes_divergentes' | 'sem_impressora_padrao' | 'desligada' | 'erro'
    | 'nao_conferido' | 'pedido_cancelado' | 'sem_volumes' | 'em_cotacao'
    // liberada, mas quem corrigiu o documento não é o conferente: sai pelo botão Etiqueta (2026-12-07)
    | 'aguardando_escolha'
    // empresa sem etiqueta de volume (2026-12-18) · etiqueta do marketplace que não serve para a Zebra (2026-12-23)
    | 'empresa_sem_etiqueta' | 'etiqueta_sem_zpl'
  /** a etiqueta deste documento é a do marketplace (2026-12-23): `shopee`… e o nome para a tela */
  marketplace?: string
  marketplace_label?: string
  impressora: string | null
  /** a carta de correção dos volumes foi agendada para sair sozinha (2026-11-26) */
  carta_automatica?: boolean
  impressora_id?: number
  mensagem?: string
  qtd_volumes: number
}

export type ConfigEtiqueta = {
  impressora_padrao: number | null
  impressora_padrao_nome: string | null
  automatica: boolean
  /** Pedido só imprime depois de faturado (NF vinculada) — 2026-10-27 */
  exige_nf: boolean
  /** Só imprime com volumes do Separa iguais aos da NF (qtdemb) — 2026-11-09 */
  exige_volumes: boolean
  modelo: ModeloEtiqueta
  modelos: { valor: ModeloEtiqueta; label: string }[]
}

export const impressaoApi = {
  // `modelo` força um modelo (prévia/comparação); sem ele vale o configurado
  // `volumes` (2026-11-19) = "12-30, 35": só esses volumes (reimpressão); sem ele, todos
  etiquetas: (pedidoId: number, modelo?: ModeloEtiqueta, volumes?: string) =>
    api.get(`/api/impressao/pedidos/${pedidoId}/etiquetas/`, {
      params: { ...(modelo ? { modelo } : {}), ...(volumes ? { volumes } : {}) },
    })
      .then((r) => r.data as EtiquetasPedido),
  zplUrl: (pedidoId: number, modelo?: ModeloEtiqueta, volumes?: string) => {
    const q = new URLSearchParams({ ...(modelo ? { modelo } : {}), ...(volumes ? { volumes } : {}) }).toString()
    return `/api/impressao/pedidos/${pedidoId}/etiquetas/zpl/${q ? `?${q}` : ''}`
  },
  imprimir: (pedidoId: number, body: { impressora_id?: number; canal?: 'navegador'; volumes?: string }) =>
    api.post(`/api/impressao/pedidos/${pedidoId}/imprimir/`, body)
      // `minha_impressora`: esta foi a primeira que o conferente escolheu e ficou como a dele
      .then((r) => r.data as { resultado: string; erro: string | null; impressao: ImpressaoEtiqueta; minha_impressora?: { id: number; nome: string } }),
  pendentes: () =>
    api.get('/api/impressao/pendentes/')
      // `aguardando_transportadora` = aguardando o Senior (transportadora ou, com exige_nf, a NF)
      .then((r) => r.data as { prontas: EtiquetaPendente[]; aguardando_transportadora: EtiquetaPendente[]; exige_nf: boolean; exige_volumes?: boolean }),
  impressoras: () =>
    api.get('/api/impressao/impressoras/')
      // `minha` = impressora do próprio usuário (2026-11-26)
      .then((r) => r.data as { impressoras: ImpressoraEtiqueta[]; impressora_padrao: number | null; automatica: boolean; exige_nf: boolean; minha?: number | null }),
  // Impressora por conferente (2026-11-26): a própria (null = perguntar sempre) e a gestão do admin
  definirMinhaImpressora: (impressoraId: number | null) =>
    api.put('/api/impressao/minha-impressora/', { impressora_id: impressoraId })
      .then((r) => r.data as { impressora: { id: number; nome: string } | null }),
  conferentesImpressoras: () =>
    api.get('/api/impressao/conferentes/').then((r) => r.data as { conferentes: ConferenteImpressora[] }),
  definirImpressoraConferente: (userId: number, impressoraId: number | null) =>
    api.put(`/api/impressao/conferentes/${userId}/`, { impressora_id: impressoraId }).then((r) => r.data as ConferenteImpressora),
  trocarImpressoraConferentes: (de: number, para: number) =>
    api.post('/api/impressao/conferentes/trocar/', { de, para }).then((r) => r.data as { trocados: number }),
  config: () =>
    api.get('/api/impressao/config/').then((r) => r.data as ConfigEtiqueta),
  salvarConfig: (dados: { impressora_padrao?: number | null; automatica?: boolean; exige_nf?: boolean; exige_volumes?: boolean; modelo?: ModeloEtiqueta }) =>
    api.put('/api/impressao/config/', dados).then((r) => r.data as ConfigEtiqueta),
}

// ---------------------------------------------------------------------------
// Saúde do sistema (observabilidade, 2026-10-08) — Admin → Saúde
// ---------------------------------------------------------------------------
export type StatusSaude = 'ok' | 'atencao' | 'erro'

export type ComponenteSaude = {
  chave: string
  nome: string
  status: StatusSaude
  detalhe: string
  latencia_ms: number
  essencial: boolean
}

export type TarefaSaude = {
  tarefa: string
  nome: string
  periodica: boolean
  intervalo_s: number | null
  atrasada: boolean
  ultima_em: string | null
  ultimo_status: 'rodando' | 'ok' | 'erro' | null
  duracao_ms: number | null
  erro: string
  resultado: unknown
  ultima_ok_em: string | null
  idade_ok_s: number | null
  execucoes_24h: number
  erros_24h: number
}

export type SaudeSistema = {
  status: StatusSaude
  gerado_em: string
  problemas: string[]
  componentes: ComponenteSaude[]
  tarefas: TarefaSaude[]
  retencao_dias: number
}

// App do coletor — distribuição do APK pelo Separa (apps/app_mobile, 2026-10-28)
export type VersaoApp = {
  id: number
  versao: string
  version_code: number
  tamanho_bytes: number
  sha256: string
  notas: string
  obrigatoria: boolean
  criado_em: string
  criado_por: string | null
  nome_arquivo: string
  caminho: string  // /apk/separa-X.Y.Z.apk
  url: string      // absoluta (SEPARA_URL_PUBLICA do backend; em prod http://IP:8003/…)
  pagina: string   // http://IP:8003/apk/ — o que se digita no navegador do coletor
}

export type DispositivoApp = {
  id: number
  usuario: string
  perfil: string
  dispositivo: string
  versao: string
  ultimo_acesso_em: string
  desatualizado: boolean
}

export const appApi = {
  listar: () =>
    api.get('/api/app/versoes/').then((r) => r.data as { atual: VersaoApp | null; versoes: VersaoApp[]; dispositivos: DispositivoApp[] }),
  publicar: (form: FormData) =>
    api.post('/api/app/versoes/', form, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data as VersaoApp),
  apagar: (id: number) => api.delete(`/api/app/versoes/${id}/`),
}

// Agente de impressão USB — distribuição do SeparaAgente.exe (apps/impressao/distribuicao.py, 2026-11-12)
export type VersaoAgente = {
  id: number
  versao: string
  tamanho_bytes: number
  sha256: string
  notas: string
  criado_em: string
  criado_por: string | null
  nome_arquivo: string  // SeparaAgente-X.Y.Z.exe
  url: string           // absoluta — /agente/SeparaAgente-X.Y.Z.exe
  ini_url: string       // /agente/agente.ini (gerado com a URL do servidor)
  pagina: string        // http://IP:8003/agente/ — o que se abre no navegador do PC da Zebra
}

export type AgenteRegistrado = {
  id: number
  hostname: string
  versao: string
  ultimo_heartbeat: string | null
  criado_em: string
  online: boolean
  desatualizado: boolean
}

export const agenteApi = {
  listar: () =>
    api.get('/api/impressao/agente/versoes/').then((r) => r.data as {
      atual: VersaoAgente | null; versoes: VersaoAgente[]; agentes: AgenteRegistrado[]; ini: string; pagina: string
    }),
  publicar: (form: FormData) =>
    api.post('/api/impressao/agente/versoes/', form, { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data as VersaoAgente),
  apagar: (id: number) => api.delete(`/api/impressao/agente/versoes/${id}/`),
}

export const saudeApi = {
  completa: () => api.get('/api/saude/').then((r) => r.data as SaudeSistema),
}

// Admin → Desempenho (2026-11-26): atividade e tempos de resposta de um dia
export type DesempenhoAcao = {
  acao: string; rotulo: string; n: number
  mediana_ms: number | null; p95_ms: number | null; max_ms: number; media_ms: number | null
  soma_min: number; ate_300: number; ate_1000: number; acima_2000: number; erros: number
}
export type DesempenhoHora = {
  hora: number; bips: number; ops: number; conclusoes: number; conferentes_bipando: number
  bip_mediana_ms: number | null; bip_p95_ms: number | null; bip_max_ms: number | null
}
export type DesempenhoDia = {
  data: string
  tem_tempos: boolean   // false = dia anterior ao deploy: só a atividade (PedidoLog) existe
  resumo: {
    bips: number; ops: number; conclusoes: number; conferentes: number
    requisicoes: number; erros: number; ate_300_pct: number | null; ate_1000_pct: number | null
    requisicoes_sem_agente: number; ate_300_pct_sem_agente: number | null; acima_2000: number
    bip_mediana_ms: number | null; bip_p95_ms: number | null
  }
  horas: DesempenhoHora[]
  acoes_conferente: DesempenhoAcao[]
  demais: DesempenhoAcao[]
  conferentes: { usuario: string; bips: number; ops: number; conclusoes: number; primeiro: string; ultimo: string }[]
  lentas: { quando: string; acao: string; rotulo: string; metodo: string; caminho: string; status_http: number; duracao_ms: number; usuario: string | null; perfil: string | null }[]
  limites_ms: { lenta_conferente: number; lenta: number }
}
export const desempenhoApi = {
  dia: (data?: string) => api.get('/api/desempenho/', { params: data ? { data } : {} }).then((r) => r.data as DesempenhoDia),
}

// Gestão → Previsão da conferência (2026-12-04) — apps/pedidos/previsao.py; simulação em lib/previsao.ts
export interface PrevisaoCalibracao {
  de: string; ate: string; dias: number; calculado_em: string; conferencias: number
  s_leitura: number | null; s_op: number | null; s_documento: number | null; aproveitamento: number | null
  tempo_bipagem_s: number; presente_s: number
  conferentes_por_dia: number | null; horas_presentes_por_dia?: number | null; sequencias_por_dia?: number | null; inicio_tipico: string | null; fim_tipico: string | null
  // 2026-12-07: operador por operador — quem conferiu em dia de semana nos últimos `dias` dias
  // fechados (`horas` = por dia nos dias em que veio; `dias` = em quantos veio; `dias_uteis` = dias
  // de semana do período com trabalho). Com `usada`, aproveitamento, horas e conferentes por dia
  // saem desse período; `geral` = todos os conferentes em 30 dias (vale quando não há operadores)
  operadores?: {
    dias: number; de: string; ate: string; dias_uteis: number; usada: boolean
    pessoas: { id: number; nome: string; dias: number; horas: number }[]
    horas_equipe_por_dia?: number
  } | null
  geral?: { aproveitamento: number | null; conferentes_por_dia: number | null; horas_presentes_por_dia: number | null } | null
  backtest: {
    documentos: number; previsto: number; real: number; fator: number | null
    erro_mediano_pct: number | null; pontos: [number, number][]
  }
}
export interface PrevisaoSequencia {
  id: number; numero: number; descricao: string; documentos: number; em_conferencia: number; pecas: number
  ops: number; mult: number; unit: number; pecas_op: number; pecas_mult: number; pecas_unit: number
  conferentes: string[]
}
export interface PrevisaoPainel {
  gerado_em: string
  calibracao: PrevisaoCalibracao
  sequencias: PrevisaoSequencia[]
  documentos: import('./previsao').PrevisaoDocumento[]
  a_sequenciar: { documentos: number; pecas: number }
  nao_conformes_em_sequencia: number
  itens_sem_cadastro: number
  espelho_vazio: boolean
  fardos_cadastrados: number
  multiplicadores: number[]
}
export const previsaoApi = {
  painel: (recalibrar = false) =>
    api.get('/api/previsao-conferencia/', { params: recalibrar ? { recalibrar: 1 } : {}, timeout: 60000 })
      .then((r) => r.data as PrevisaoPainel),
}

// Gestão → Previsão → Notas com diferença (2026-12-15) — apps/pedidos/previsao_diferencas.py
export interface DiferencaLeituras { ops: number; mult: number; unit: number; total: number }
export interface DiferencaNota {
  id: number; tipo: string; numero: string; nf_numero: string; cliente: string; conferente: string
  sequencia: number | null; concluida_em: string; pecas: number
  prev: DiferencaLeituras; real: DiferencaLeituras
  dif: number; pct: number; desfeitas: number; sem_mult: number; produtos_com_diferenca: number; causa: string
}
export interface DiferencaProduto {
  sku: string; descricao: string; pecas: number
  cadastro: { caixa: number; qtdemb: number; mult: number; fardo: boolean }
  sem_mult: boolean
  prev: { ops: number; mult: number; unit: number; fardos: number; fracao?: number; total: number }
  real: { ops: number; bips: number; total: number; pecas_op: number; de_uma: number; lancou: [number, number][] }
  removidos: number; dif: number; obs: string
}
export interface PrevisaoDiferencas {
  de: string; ate: string; dias: number; calculado_em: string
  resumo: {
    documentos: number; previsto: number; real: number; fator: number | null; exatas: number; ate_10: number
    previsto_a_mais: { documentos: number; leituras: number }; real_a_mais: { documentos: number; leituras: number }
    erro_total: number; parte_das_20_maiores: number
  }
  total: number; pagina: number; paginas: number; por_pagina: number
  linhas: DiferencaNota[]
}
export type DiferencaSentido = 'diferenca' | 'previsto' | 'real' | 'todas'
export type DiferencaOrdem = 'diferenca' | 'pct' | 'recentes'
export const previsaoDiferencasApi = {
  listar: (p: { dias: number; sentido: DiferencaSentido; ordem: DiferencaOrdem; busca: string; semMult: boolean; pagina: number; atualizar?: boolean }) =>
    api.get('/api/previsao-conferencia/diferencas/', {
      params: { dias: p.dias, sentido: p.sentido, ordem: p.ordem, busca: p.busca || undefined, sem_mult: p.semMult ? 1 : undefined, pagina: p.pagina, atualizar: p.atualizar ? 1 : undefined },
      timeout: 60000,
    }).then((r) => r.data as PrevisaoDiferencas),
  nota: (id: number) =>
    api.get(`/api/previsao-conferencia/diferencas/${id}/`).then((r) => r.data as { id: number; produtos: DiferencaProduto[] }),
  // Excel com as notas do período e os produtos com diferença de cada uma
  exportar: (dias: number) =>
    api.get('/api/previsao-conferencia/diferencas/exportar/', { params: { dias }, responseType: 'blob', timeout: 120000 })
      .then((r) => ({ arquivo: r.data as Blob, nome: /filename="([^"]+)"/.exec(r.headers['content-disposition'] ?? '')?.[1] ?? 'previsao-diferencas.xlsx' })),
}

// Gestão → Desempenho dos conferentes (2026-12-03) — apps/pedidos/desempenho_conferentes.py
/** Resumo de uma lista de tempos, em segundos */
export interface ResumoTempo { n: number; media_s: number | null; mediana_s: number | null; max_s: number | null; total_s: number }
export interface DesempenhoConferenteDia {
  dia: string; bips: number; ops: number; pecas: number; recusas: number; finalizadas: number
  tempo_bipagem_s: number; pecas_por_hora: number | null
}
export interface DesempenhoConferenteLinha {
  bips: number; unidades: number; ops: number; pecas_op: number; pecas: number; leituras: number
  recusas: number; recusas_por_motivo: { motivo: string; rotulo: string; n: number }[]; recusa_pct: number | null
  iniciadas: number; finalizadas: number; com_sobra: number; nao_conformes: number
  documentos: number; dias: number; primeiro: string | null; ultimo: string | null
  tempo_bipagem_s: number; pecas_por_hora: number | null; leituras_por_hora: number | null
  bip: ResumoTempo; op: ResumoTempo; paradas: ResumoTempo; entre_documentos: ResumoTempo
  conferencia: { n: number; viraram_o_dia: number; bipagem: ResumoTempo; total: ResumoTempo }
  esperas: { inicio: ResumoTempo; nao_conforme: ResumoTempo; divergencia: ResumoTempo; sobra: ResumoTempo }
  retrabalho: { itens_removidos: number; unidades_removidas: number; volumes_removidos: number; ops_desfeitas: number; pecas_op_desfeitas: number; volumes_abertos: number }
  por_dia: DesempenhoConferenteDia[]
}
export interface DesempenhoConferente extends DesempenhoConferenteLinha {
  id: number; username: string; nome: string; perfil: string; ativo: boolean
}
export interface ConferenciaFinalizada {
  pedido_id: number; tipo: string | null; numero_externo: string | null; cliente: string | null
  inicio: string; fim: string; com_sobra: boolean; virou_dia: boolean
  total_s: number; ativo_s: number; paradas: number; parado_s: number
  itens: number; pecas_pedidas: number; volumes: number; bips: number; ops: number; pecas: number; recusas: number
  conferentes: number
}
export interface DesempenhoConferentes {
  de: string; ate: string; gerado_em: string; pausa_s: number; periodo_max_dias: number
  recusas_desde: string | null
  total: DesempenhoConferenteLinha & { conferentes: number }
  conferentes: DesempenhoConferente[]
  conferencias?: ConferenciaFinalizada[]
  conferencias_total?: number
}
// Gestão → Relatório geral (2026-12-11): todos os documentos com a situação, 100 por página
export interface RelatorioGeralLinha {
  id: number
  tipo: 'pedido' | 'nota_fiscal'
  sequencia: { id: number; numero: number; descricao: string } | null
  documento: string | null      // a nota (NF documento ou NF do pedido faturado)
  pedidos: string[]             // o pedido (ou os pedidos de origem da NF)
  cliente: string
  conferido_em: string | null
  conferente: string | null
  separador: string | null
  volumes: number
  tipos_volumes: { tipo: string; qtd: number }[]
  embarcado_em: string | null
  status: string
  status_label: string
  tempo_conferencia_s: number | null
}
export interface RelatorioGeral {
  situacao: string
  de: string | null; ate: string | null   // emissão no Senior (AAAA-MM-DD), os dois inclusive
  situacoes: { valor: string; rotulo: string; qtd: number }[]
  total: number; pagina: number; paginas: number; por_pagina: number
  documentos: RelatorioGeralLinha[]
}
export const relatorioGeralApi = {
  listar: (situacao: string, pagina: number, de = '', ate = '') =>
    api.get('/api/relatorio-geral/', { params: { situacao: situacao || undefined, pagina, de: de || undefined, ate: ate || undefined } }).then((r) => r.data as RelatorioGeral),
  // Excel/PDF da situação inteira (todas as páginas); devolve o arquivo e o nome que o servidor deu
  exportar: (situacao: string, formato: 'xlsx' | 'pdf', de = '', ate = '') =>
    api.get('/api/relatorio-geral/exportar/', { params: { situacao: situacao || undefined, formato, de: de || undefined, ate: ate || undefined }, responseType: 'blob', timeout: 120000 })
      .then((r) => ({ arquivo: r.data as Blob, nome: /filename="([^"]+)"/.exec(r.headers['content-disposition'] ?? '')?.[1] ?? `relatorio-geral.${formato}` })),
}

export const desempenhoConferentesApi = {
  periodo: (de: string, ate: string, conferente?: number) =>
    api.get('/api/desempenho-conferentes/', { params: { de, ate, conferente } }).then((r) => r.data as DesempenhoConferentes),
}

export type ErroClienteItem = {
  id: number
  origem: 'web' | 'mobile'
  tela: string
  mensagem: string
  stack: string
  versao: string
  dispositivo: string
  usuario: string | null
  extra: Record<string, unknown> | null
  criado_em: string
}

export const errosClienteApi = {
  listar: (horas = 24, origem?: 'web' | 'mobile') =>
    api.get('/api/erros-cliente/lista/', { params: { horas, ...(origem ? { origem } : {}) } })
      .then((r) => r.data as { horas: number; total: number; erros: ErroClienteItem[] }),
}

// ---------------------------------------------------------------------------
// Histórico do pedido + painel "agora" (observabilidade, 2026-10-08)
// ---------------------------------------------------------------------------
export type EventoHistorico = {
  id: number
  criado_em: string
  usuario: string | null
  acao: string
  titulo: string
  descricao: string
  tipo: 'fluxo' | 'bip' | 'alerta' | 'etiqueta' | 'legado'
  payload: Record<string, unknown>
}

export type HistoricoPedido = {
  pedido: {
    id: number
    tipo: string
    numero_externo: string
    cliente: string
    status: string
    status_label: string
    conferente: string | null
    sequencia: number | null
    transportadora: string
  }
  eventos: EventoHistorico[]
}

export const historicoApi = {
  pedido: (id: number) => api.get(`/api/pedidos/${id}/historico/`).then((r) => r.data as HistoricoPedido),
}

export type AgoraConferente = {
  conferente: string
  genero?: '' | 'f' | 'm'   // figura do cartão: 'f' = feminina; vazio ou 'm' = a de sempre (2026-12-16)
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
// Carta de correção — transportadora, frete e volumes da NF (ponto 6 da diretoria, 2026-10-22)
// ---------------------------------------------------------------------------

export type CceModo = 'desligado' | 'gravar' | 'gravar_e_transmitir'
/** Texto da carta: montado pelo sistema ("ALTERA-SE … PARA:" + complemento) ou digitado inteiro pelo usuário (2026-10-27) */
export type CceTexto = 'montado' | 'livre'

export type CceConfig = {
  modo: CceModo
  tipger: number
  texto: CceTexto
  perfis: string[]   // quem pode corrigir (Configuracao.cce_perfis + admin) — só leitura; muda no Django Admin
  // carta dos volumes gerada sozinha ao concluir (2026-11-26); `_desde` = quando foi ligada (ISO)
  volumes_automatica?: boolean
  volumes_automatica_desde?: string | null
  dry_run: boolean
  wsdl_carta_configurado: boolean
  wsdl_documento_configurado: boolean
}

export type CceCartaAnterior = {
  sequencia: number | null; texto: string; sitcce: number | null; sitcce_label: string
  data: string; hora: string; protocolo: string
}

export type CceCarta = {
  id: number
  criado_em: string
  usuario: string | null
  automatica?: boolean   // gerada sozinha pelo sistema (volumes)
  pedido_id: number
  numero_externo: string
  tipo: string
  nf_numero: string; nf_codsnf: string
  cliente: string
  modo: 'dry_run' | 'gravar' | 'gravar_e_transmitir'; modo_label: string
  status: 'simulada' | 'gravada' | 'aguardando_sde' | 'transmitida' | 'erro_gravar' | 'erro_transmitir'; status_label: string
  efetiva: boolean
  // o Separa chamou a transmissão (a SEFAZ pode ter a carta mesmo com retorno de erro) — 2026-11-19
  transmissao_tentada: boolean
  // o que a E140CCE dizia na última verificação: sequência, situação (1..5) e quando o Separa olhou
  seqeve: number | null; sitcce_senior: number | null; verificada_em: string | null
  codtra_anterior: string; transportadora_anterior: string
  codtra_novo: string; transportadora_nova: string
  frete_anterior: string; frete_novo: string
  volumes_anterior: number | null; volumes_novo: number | null
  texto: string; complemento: string
  cartas_anteriores: CceCartaAnterior[]
  payload_gravar: Record<string, unknown>; retorno_gravar: Record<string, unknown>
  payload_transmitir: Record<string, unknown>; retorno_transmitir: Record<string, unknown>
  erro: string
  sitdoe: number | null; protocolo: string; autorizada_em: string
}

export type CcePreparar = {
  pedido: {
    id: number; numero_externo: string; codfil: string; codsnf: string; tipo: string; status: string; cliente: string
    codtra: string; transportadora: string; frete: string; frete_label: string
  }
  // NF alvo: a própria (documento NF) ou a emitida a partir do pedido (Pedido.nf_*); null = pedido sem nota
  nf: { codfil: string; codsnf: string; numero: string } | null
  // Bloqueio do botão Etiqueta depois do vínculo sob demanda (a lista de Conferidos atualiza a linha sem recarregar)
  etiqueta_bloqueio: BloqueioEtiqueta | null
  // Conferido que ainda não teve etiqueta: a carta pode soltá-la → o modal pergunta a impressora (2026-12-02)
  etiqueta_aguardando?: boolean
  // quantidade de volumes: na nota (E140NFV.qtdemb) e montados no Separa
  volumes: { nf: number | null; separa: number }
  // "onde se lê": valores atuais da nota, desfazendo cartas do Separa que foram apagadas no Senior
  baseline: { codtra: string; transportadora: string; frete: string; volumes: number | null }
  // carta do Separa mais recente que o fiscal apagou no Senior (a nota ficou com os valores novos) — para refazer
  refazer: CceCarta | null
  // carta_pendente_senior / carta_rejeitada_senior (sequencia) / carta_sumiu_senior (carta_id, reimportavel) — 2026-11-19
  // carta_sem_retorno_senior (sequencia): autorizada na SEFAZ, o Senior ainda não registrou — 2026-11-24
  // carta_sobra_senior (sequencia): sobra de transmissão com erro na nota; o Senior a transmitiria no lugar da nova — 2026-11-24
  bloqueio: { codigo: string; mensagem: string; sequencia?: number | null; carta_id?: number; reimportavel?: boolean } | null
  // nova carta repetindo o que a nota tem hoje (SEFAZ ficou com carta incompleta) — 2026-11-19
  pode_reenviar: boolean
  situacao: {
    disponivel: boolean; encontrada?: boolean; sitnfv?: number | null; sitdoe?: number | null
    sitdoe_label?: string; autorizada: boolean | null; codtra?: string; nomtra?: string; ciffob?: string
    qtdemb?: number | null; erro: string
  }
  cartas_anteriores: { disponivel: boolean; cartas: CceCartaAnterior[]; erro: string }
  cartas_separa: CceCarta[]
  config: CceConfig
  limite_texto: number
}

export type CceTransportadora = { codtra: string; nome: string }

export type CceCorpo = { codtra?: string; frete?: string; volumes?: string; complemento?: string }

export type CceDocumento = {
  id: number; numero_externo: string; tipo: string; status: string; frete: string; cliente: string
  codtra: string; transportadora: string; codfil: string; codsnf: string; nf_codsnf: string; nf_numero: string
}

export const cartaCorrecaoApi = {
  preparar: (pedidoId: number) =>
    api.get(`/api/carta-correcao/pedidos/${pedidoId}/preparar/`).then((r) => r.data as CcePreparar),
  previa: (pedidoId: number, body: CceCorpo) =>
    api.post(`/api/carta-correcao/pedidos/${pedidoId}/previa/`, body)
      .then((r) => r.data as {
        // `sugestao` = frases montadas pelo sistema para as escolhas atuais (texto livre parte daí)
        texto: string; tamanho: number; limite: number; sugestao: string; transportadora_nova: CceTransportadora | null
        volumes_anterior: number | null; volumes_novo: number | null
      }),
  // `etiqueta_impressora_id` (2026-12-02): onde a etiqueta liberada pela carta sai — id | 'nao_imprimir';
  // ausente = impressora do conferente
  executar: (pedidoId: number, body: CceCorpo & { etiqueta_impressora_id?: number | 'nao_imprimir' }) =>
    api.post(`/api/carta-correcao/pedidos/${pedidoId}/`, body)
      .then((r) => r.data as {
        carta: CceCarta
        pedido: { id: number; codtra: string; transportadora: string; frete: string; nf_numero: string }
        // veredito da etiqueta disparada junto (null = nada disparado agora)
        etiqueta: { resultado: string; impressora: string | null; mensagem?: string } | null
      }),
  // carta completa repetindo o que a nota tem hoje (2026-11-19)
  reenviar: (pedidoId: number, complemento = '') =>
    api.post(`/api/carta-correcao/pedidos/${pedidoId}/reenviar/`, { complemento })
      .then((r) => r.data as {
        carta: CceCarta
        pedido: { id: number; codtra: string; transportadora: string; frete: string; nf_numero: string }
      }),
  // relê a E140CCE agora (autorizada? rejeitada?) — o beat faz a cada 10 min
  verificar: (pedidoId: number) =>
    api.post(`/api/carta-correcao/pedidos/${pedidoId}/verificar/`).then((r) => r.data as { atualizadas: CceCarta[]; cartas: CceCarta[] }),
  // carta do Separa autorizada na SEFAZ que sumiu da E140CCE → grava de volta no Senior como autorizada
  reimportar: (cartaId: number) =>
    api.post(`/api/carta-correcao/cartas/${cartaId}/reimportar/`)
      .then((r) => r.data as { ok?: boolean; ja_estava?: boolean; simulada?: boolean; na_e140cce?: boolean; carta: CceCarta }),
  transportadoras: (q: string) =>
    api.get('/api/carta-correcao/transportadoras/', { params: { q } })
      .then((r) => r.data as { transportadoras: CceTransportadora[] }),
  // busca do documento: nº do pedido, nº da NF (própria ou vinculada) ou cliente; nº desconhecido → pergunta ao Senior
  documentos: (q: string) =>
    api.get('/api/carta-correcao/documentos/', { params: { q } })
      .then((r) => r.data as { documentos: CceDocumento[]; origem_senior: boolean; aviso: string }),
  listar: (params: { status?: string; search?: string; pedido?: number } = {}) =>
    api.get('/api/carta-correcao/', { params }).then((r) => r.data as { cartas: CceCarta[]; config: CceConfig }),
  config: () => api.get('/api/carta-correcao/config/').then((r) => r.data as CceConfig),
  // o usuário logado pode corrigir NF? (esconde menu e botão; a regra de verdade é o 403 do backend)
  permissao: () => api.get('/api/carta-correcao/permissao/').then((r) => r.data as { pode: boolean; perfis: string[] }),
  salvarConfig: (dados: { modo?: CceModo; tipger?: '1' | '2' ; texto?: CceTexto; volumes_automatica?: boolean }) =>
    api.put('/api/carta-correcao/config/', dados).then((r) => r.data as CceConfig),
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
