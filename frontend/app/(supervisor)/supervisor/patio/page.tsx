'use client'
import { DocBadges } from '@/components/ui/DocBadges'
import { OndeEsta } from '@/components/pedidos/OndeEsta'
import { useEffect, useState, useCallback, useRef } from 'react'
import { useRouter } from 'next/navigation'
import { supervisorApi, sequenciasApi, type Paginado, type SequenciaResumo } from '@/lib/api'
import { useToast } from '@/components/Toast'
import { ListaNotasModal } from '@/components/pedidos/ListaNotas'
import { ConferidoForaBotao } from '@/components/pedidos/ConferidoFora'
import { DevolverVendasBotao } from '@/components/pedidos/DevolverVendas'
import { rotuloSequencia } from '@/lib/sequencia'

type Pedido = {
  id: number
  numero_externo: string
  tipo?: string
  frete?: string
  pedidos_origem?: string[]
  nfs_documento?: string[]
  transportadora?: string
  qtd_transportadora?: number
  cliente: string
  criado_em: string
  selecionado_em: string | null
  qtd_itens: number
  tempo_espera: string
}

// Ponto 3 da diretoria: a fila vem do servidor ordenada pela transportadora com mais
// pedidos; aqui só abrimos um cabeçalho quando a transportadora muda de uma linha para a outra.
type Linha = { kind: 'grupo'; chave: string; nome: string; qtd: number } | { kind: 'pedido'; pedido: Pedido }

function agruparPorTransportadora(pedidos: Pedido[]): Linha[] {
  const linhas: Linha[] = []
  let atual: string | null = null
  for (const p of pedidos) {
    const chave = p.transportadora || ''
    if (chave !== atual) {
      atual = chave
      linhas.push({ kind: 'grupo', chave, nome: chave || 'Sem transportadora', qtd: p.qtd_transportadora ?? 0 })
    }
    linhas.push({ kind: 'pedido', pedido: p })
  }
  return linhas
}

const STATUS_SEQ: Record<string, { label: string; cor: string }> = {
  aberta: { label: 'Aberta', cor: 'bg-orange-100 text-orange-700 dark:bg-orange-500/15 dark:text-orange-300' },
  em_andamento: { label: 'Em andamento', cor: 'bg-blue-100 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300' },
  concluida: { label: 'Concluída', cor: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300' },
}

/** "2 d 3 h", "5 h 10 min", "12 min" — há quanto tempo o não conforme mais antigo está parado. */
function tempoDesde(iso: string, agora: number): string {
  const min = Math.max(0, Math.floor((agora - new Date(iso).getTime()) / 60000))
  const d = Math.floor(min / 1440)
  const h = Math.floor((min % 1440) / 60)
  if (d > 0) return h > 0 ? `${d} d ${h} h` : `${d} d`
  if (h > 0) return `${h} h ${min % 60} min`
  return `${min} min`
}

export default function SupervisorPatioPage() {
  const router = useRouter()
  const [sequencias, setSequencias] = useState<SequenciaResumo[]>([])
  const [pedidos, setPedidos] = useState<Pedido[]>([])
  const [count, setCount] = useState(0)
  const [proximaPagina, setProximaPagina] = useState<number | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [carregandoMais, setCarregandoMais] = useState(false)
  const [selecionados, setSelecionados] = useState<Set<number>>(new Set())
  const [destino, setDestino] = useState<'nova' | number>('nova')
  // Nome da nova sequência (2026-11-17): o Pátio põe a aba da planilha que usa em paralelo
  const [descricaoNova, setDescricaoNova] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [busca, setBusca] = useState('')
  const [buscaAtiva, setBuscaAtiva] = useState('')
  // "Colar lista" (2026-11-16): a relação de notas vira sequência de uma vez
  const [listaAberta, setListaAberta] = useState(false)
  const toast = useToast()
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const inicializadoRef = useRef(false)

  const carregarSequencias = useCallback(async () => {
    try {
      setSequencias(await sequenciasApi.listar(undefined, true))
    } catch {
      /* lista de sequências é secundária — não bloqueia a página */
    }
  }, [])

  const carregar = useCallback(async (search: string, page = 1, append = false) => {
    if (page === 1) setCarregando(true)
    else setCarregandoMais(true)
    try {
      const data: Paginado<Pedido> | Pedido[] = await supervisorApi.listarSelecionados({
        search, page, sem_sequencia: '1', ordem: 'transportadora',
      })
      if (Array.isArray(data)) {
        setPedidos(data)
        setCount(data.length)
        setProximaPagina(null)
      } else {
        setPedidos((prev) => append ? [...prev, ...data.results] : data.results)
        setCount(data.count)
        setProximaPagina(data.next ? page + 1 : null)
      }
    } finally {
      setCarregando(false)
      setCarregandoMais(false)
    }
  }, [])

  useEffect(() => {
    (async () => {
      inicializadoRef.current = true
      await Promise.all([carregarSequencias(), carregar('', 1, false)])
    })()
  }, [carregar, carregarSequencias])

  useEffect(() => {
    if (!inicializadoRef.current) return
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      setBuscaAtiva(busca)
      carregar(busca, 1, false)
    }, 300)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [busca, carregar])

  function toggle(id: number) {
    setSelecionados((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  function selecionarTodosVisiveis() {
    if (selecionados.size === pedidos.length) setSelecionados(new Set())
    else setSelecionados(new Set(pedidos.map((p) => p.id)))
  }

  async function carregarMais() {
    if (proximaPagina) await carregar(buscaAtiva, proximaPagina, true)
  }

  /** Manda `ids` (da seleção da lista ou do modal "Colar lista") para `destino`:
   * nova sequência (abre a tela dela) ou uma aberta. Devolve se deu certo. */
  async function enviarIdsParaSequencia(ids: number[]): Promise<boolean> {
    if (ids.length === 0) return false
    setEnviando(true)
    try {
      if (destino === 'nova') {
        const seq = await sequenciasApi.criar(ids, descricaoNova.trim())
        setSelecionados(new Set())
        setDescricaoNova('')
        router.push(`/supervisor/patio/${seq.id}`)
        return true
      }
      const res = await sequenciasApi.adicionar(destino, ids)
      setSelecionados(new Set())
      toast.ok(`${res.adicionados.length} pedido(s) adicionados à sequência${
          res.ignorados.length ? ` · ${res.ignorados.length} ignorado(s)` : ''
        }`)
      await Promise.all([carregarSequencias(), carregar(buscaAtiva, 1, false)])
      return true
    } catch {
      toast.erro('Erro ao montar a sequência')
      return false
    } finally {
      setEnviando(false)
    }
  }

  function enviarParaSequencia() {
    return enviarIdsParaSequencia(Array.from(selecionados))
  }

  const todosMarcadosNaPagina = pedidos.length > 0 && selecionados.size >= pedidos.length
  const linhas = agruparPorTransportadora(pedidos)
  const sequenciasAbertas = sequencias.filter((s) => s.status !== 'concluida')
  // Cartões: as abertas + as concluídas que ainda têm Não conforme parado (2026-12-17).
  // O seletor de destino continua só com as abertas (concluída não recebe documento).
  const sequenciasCartao = sequencias.filter(
    (s) => s.status !== 'concluida' || (s.qtd_nao_conforme ?? 0) > 0,
  )
  const agora = Date.now()

  // O mesmo seletor de destino da barra inferior, reaproveitado no rodapé do modal.
  // Em "Nova sequência" aparece o campo do nome (opcional).
  const seletorDestino = (
    <>
      <select
        value={destino === 'nova' ? 'nova' : String(destino)}
        onChange={(e) => setDestino(e.target.value === 'nova' ? 'nova' : Number(e.target.value))}
        className="bg-surface-elev border border-surface-border text-ink rounded-lg px-2 py-2 text-sm min-h-[40px] max-w-[260px]"
      >
        <option value="nova">Nova sequência</option>
        {sequenciasAbertas.map((s) => (
          <option key={s.id} value={s.id}>{rotuloSequencia(s)}</option>
        ))}
      </select>
      {destino === 'nova' && (
        <input
          type="text"
          value={descricaoNova}
          onChange={(e) => setDescricaoNova(e.target.value)}
          maxLength={120}
          placeholder="Nome (aba da planilha)"
          title="Nome livre da sequência — opcional. Dá para mudar depois na tela da sequência."
          className="bg-surface-elev border border-surface-border text-ink placeholder:text-ink-subtle rounded-lg px-2 py-2 text-sm min-h-[40px] w-56"
        />
      )}
    </>
  )

  return (
    <div className="p-4 pb-32">
      {/* ------------------------------------------------------------ */}
      {/* Sequências em aberto                                          */}
      {/* ------------------------------------------------------------ */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div>
          <h1 className="text-2xl font-semibold text-ink">Sequências</h1>
          <p className="text-sm text-ink-muted">Monte sequências e atribua os pedidos dentro delas</p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          {/* Só para quem enxerga a empresa do e-commerce (a sequência automática é dela) */}
          {sequencias.some((s) => s.automatica) && (
            <button
              onClick={() => router.push('/supervisor/patio/ecommerce')}
              className="bg-surface-card hover:bg-surface-elev border border-surface-border text-ink rounded-lg px-4 min-h-[44px] text-sm font-medium transition-colors"
              title="As notas livres do e-commerce por produto, para imprimir e entregar ao conferente"
            >
              Relatório do e-commerce
            </button>
          )}
          <button
            onClick={() => setListaAberta(true)}
            className="bg-surface-card hover:bg-surface-elev border border-surface-border text-ink rounded-lg px-4 min-h-[44px] text-sm font-medium transition-colors"
            title="Colar a relação de notas (ou abrir um .txt) e mandar tudo para uma sequência"
          >
            Colar lista
          </button>
          <button
            onClick={() => { carregarSequencias(); carregar(buscaAtiva, 1, false) }}
            className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2"
          >
            Atualizar
          </button>
        </div>
      </div>

      {sequenciasCartao.length === 0 ? (
        <p className="text-sm text-ink-subtle bg-surface-card border border-surface-border rounded-xl p-4 mb-6">
          Nenhuma sequência em aberto — selecione pedidos abaixo e crie a primeira.
        </p>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-6">
          {sequenciasCartao.map((s) => {
            const nc = s.qtd_nao_conforme ?? 0
            const concluidaComPendencia = s.status === 'concluida' && nc > 0
            const st = concluidaComPendencia
              ? { label: 'Concluída com pendência', cor: 'bg-red-100 text-red-700 dark:bg-red-500/20 dark:text-red-300' }
              : STATUS_SEQ[s.status] ?? STATUS_SEQ.aberta
            return (
              <button
                key={s.id}
                onClick={() => router.push(`/supervisor/patio/${s.id}`)}
                className={`rounded-xl p-4 text-left hover:shadow-md transition-all border ${
                  concluidaComPendencia
                    ? 'bg-red-50 border-red-300 hover:border-red-400 dark:bg-red-500/10 dark:border-red-500/40 dark:hover:border-red-500/70'
                    : 'bg-surface-card border-surface-border hover:border-amber-400 dark:hover:border-amber-500/60'
                }`}
              >
                <div className="flex items-center gap-2 mb-1 flex-wrap">
                  <span className="font-bold text-ink">Sequência {s.numero}</span>
                  {s.descricao && <span className="text-sm text-ink truncate max-w-full">· {s.descricao}</span>}
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${st.cor}`}>{st.label}</span>
                </div>
                <p className="text-sm text-ink-muted">
                  {s.qtd_pedidos} pedido(s) · {s.qtd_sem_conferente} sem conferente · {s.qtd_finalizados} finalizado(s)
                </p>
                {(s.qtd_aguardando_etiqueta ?? 0) > 0 && (
                  <p className="text-sm mt-1 text-indigo-700 dark:text-indigo-300">
                    {s.qtd_aguardando_etiqueta} aguardando a etiqueta do marketplace
                  </p>
                )}
                {nc > 0 && (
                  <p className={`text-sm mt-1 ${concluidaComPendencia ? 'font-semibold text-red-700 dark:text-red-300' : 'text-red-600 dark:text-red-400'}`}>
                    {nc} não conforme{nc === 1 ? '' : 's'}
                    {s.nao_conforme_desde && <> · pendente há {tempoDesde(s.nao_conforme_desde, agora)}</>}
                    {concluidaComPendencia && <span className="font-normal"> · resolva em Gestão → Não conformes</span>}
                  </p>
                )}
              </button>
            )
          })}
        </div>
      )}

      {/* ------------------------------------------------------------ */}
      {/* Selecionados sem sequência                                    */}
      {/* ------------------------------------------------------------ */}
      <h2 className="text-lg font-bold text-ink mb-2">Pedidos aguardando sequência</h2>

      <input
        type="text"
        placeholder="Buscar por pedido, NF ou cliente"
        value={busca}
        onChange={(e) => setBusca(e.target.value)}
        className="w-full bg-surface-card border border-surface-border text-ink placeholder:text-ink-subtle rounded-lg px-3 py-2 text-sm min-h-[44px] mb-3 focus:outline-none focus:ring-2 focus:ring-zinc-900 dark:focus:ring-zinc-300"
      />

      {carregando ? (
        <p className="text-ink-muted">Carregando…</p>
      ) : pedidos.length === 0 ? (
        buscaAtiva ? (
          <div className="py-6 space-y-4">
            <p className="text-ink-subtle text-center">Nada encontrado para “{buscaAtiva}” nesta lista.</p>
            <OndeEsta busca={buscaAtiva} lista="patio" />
          </div>
        ) : (
          <p className="text-ink-subtle text-center py-12">Nenhum pedido aguardando sequência.</p>
        )
      ) : (
        <>
          <div className="bg-surface-card rounded-xl border border-surface-border overflow-hidden">
            <div className="px-4 py-2 border-b border-surface-border bg-surface-elev/50 flex items-center gap-3 text-xs text-ink-muted font-medium">
              <input
                type="checkbox"
                checked={todosMarcadosNaPagina}
                onChange={selecionarTodosVisiveis}
                className="w-5 h-5 accent-amber-500"
              />
              <span>Pedido</span>
              <span className="ml-auto">{pedidos.length} de {count}</span>
            </div>
            <ul>
              {linhas.map((l) => {
                if (l.kind === 'grupo') {
                  return (
                    <li
                      key={`g-${l.chave}`}
                      className={`flex items-center gap-2 px-4 py-1.5 border-b border-surface-border bg-surface-elev/40 text-xs font-semibold uppercase tracking-wide ${l.chave ? 'text-ink' : 'text-ink-subtle'}`}
                    >
                      <span className="truncate">{l.nome}</span>
                      {l.qtd > 0 && (
                        <span className="ml-auto font-normal normal-case tracking-normal text-ink-muted whitespace-nowrap">
                          {l.qtd} {l.qtd === 1 ? 'pedido' : 'pedidos'}
                        </span>
                      )}
                    </li>
                  )
                }
                const p = l.pedido
                const marcado = selecionados.has(p.id)
                return (
                  <li
                    key={p.id}
                    onClick={() => toggle(p.id)}
                    className={`flex items-center gap-3 px-4 py-3 border-b border-surface-border last:border-b-0 cursor-pointer transition-colors ${
                      marcado ? 'bg-amber-50 dark:bg-amber-500/10' : 'hover:bg-surface-elev/60'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={marcado}
                      onChange={() => toggle(p.id)}
                      onClick={(e) => e.stopPropagation()}
                      className="w-5 h-5 accent-amber-500"
                    />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-semibold text-ink">{p.numero_externo}</span>
                        <DocBadges tipo={p.tipo} frete={p.frete} origem={p.pedidos_origem} nfs={p.nfs_documento} />
                        <span className="text-xs text-ink-subtle">{p.tempo_espera}</span>
                      </div>
                      <p className="text-sm text-ink-muted truncate">{p.cliente || '—'}</p>
                    </div>
                    <span className="text-xs text-ink-muted whitespace-nowrap">
                      {p.qtd_itens} {p.qtd_itens === 1 ? 'item' : 'itens'}
                    </span>
                  </li>
                )
              })}
            </ul>
          </div>

          {proximaPagina && (
            <div className="text-center mt-4">
              <button
                onClick={carregarMais}
                disabled={carregandoMais}
                className="bg-surface-card hover:bg-surface-elev border border-surface-border text-ink rounded-xl px-6 py-3 text-sm font-medium min-h-[44px] disabled:opacity-50 transition-colors"
              >
                {carregandoMais ? 'Carregando…' : `Carregar mais (${count - pedidos.length} restantes)`}
              </button>
            </div>
          )}
        </>
      )}

      {selecionados.size > 0 && (
        <div className="fixed bottom-0 left-0 right-0 bg-surface-card border-t border-surface-border shadow-lg dark:shadow-2xl dark:shadow-black/40 px-4 py-3 z-20">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div className="flex items-center gap-2">
              <span className="text-sm text-ink-muted">{selecionados.size} pedido(s) →</span>
              {seletorDestino}
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                onClick={() => setSelecionados(new Set())}
                className="text-sm text-ink-muted hover:text-ink px-3 py-2 min-h-[44px] transition-colors"
              >
                Limpar
              </button>
              <ConferidoForaBotao
                ids={Array.from(selecionados)}
                onFeito={() => { setSelecionados(new Set()); carregarSequencias(); carregar(buscaAtiva, 1, false) }}
              />
              <DevolverVendasBotao
                ids={Array.from(selecionados)}
                onFeito={() => { setSelecionados(new Set()); carregarSequencias(); carregar(buscaAtiva, 1, false) }}
              />
              <button
                onClick={enviarParaSequencia}
                disabled={enviando}
                className="bg-amber-500 hover:bg-amber-400 text-white px-5 py-2 rounded-lg text-sm font-semibold min-h-[44px] disabled:opacity-50 shadow-lg shadow-amber-500/30 transition-all"
              >
                {enviando
                  ? 'Enviando…'
                  : destino === 'nova' ? 'Criar sequência' : 'Adicionar à sequência'}
              </button>
            </div>
          </div>
        </div>
      )}

      {listaAberta && (
        <ListaNotasModal
          modo="patio"
          onClose={() => setListaAberta(false)}
          onEnviar={enviarIdsParaSequencia}
          rodape={<><span className="text-sm text-ink-muted">→</span>{seletorDestino}</>}
        />
      )}
    </div>
  )
}
