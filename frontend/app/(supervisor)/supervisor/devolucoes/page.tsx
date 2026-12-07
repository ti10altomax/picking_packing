'use client'
import { useCallback, useEffect, useState } from 'react'
import { supervisorApi, type Localizacao } from '@/lib/api'
import { useDialog } from '@/components/Dialog'
import { useToast } from '@/components/Toast'
import { HistoricoBotao } from '@/components/pedidos/HistoricoPedido'
import { DocBadges, nomeDoc } from '@/components/ui/DocBadges'
import { COR_STATUS } from '@/components/pedidos/OndeEsta'

// Devolução (2026-12-01): nota que vai ser devolvida — a conferência não continua. A situação
// existe só no Separa (o Senior não tem). Marcar tira o documento das filas e bloqueia a
// tela do conferente; volumes e quantidades ficam. "Desfazer" volta para onde estava.
// 2026-12-07: a devolução libera as OPs da nota para outra nota; nota Embarcada (saiu e voltou)
// também pode ser marcada; o Desfazer é recusado pelo servidor se alguma OP já foi relida.

type Devolucao = {
  id: number
  tipo: string
  numero_externo: string
  cliente: string
  frete?: string
  pedidos_origem?: string[]
  nf_numero?: string
  transportadora?: string
  qtd_itens: number
  conferente_username: string | null
  sequencia_numero: number | null
  status_anterior: string
  devolucao_em: string | null
  devolucao_motivo: string
  devolucao_por_username: string | null
}

// Situações de onde pode ir para Devolução (apps/pedidos/devolucao.py STATUS_PERMITIDOS)
const PODE_DEVOLVER = new Set([
  'pendente', 'selecionado', 'atribuido', 'conferindo', 'aguardando_fechamento', 'conferido', 'nao_conforme',
  'embarcado',
])

const ROTULO_STATUS: Record<string, string> = {
  pendente: 'Pendente', selecionado: 'Selecionado', atribuido: 'Atribuído', conferindo: 'Em conferência',
  aguardando_fechamento: 'Aguardando fechamento', conferido: 'Conferido', nao_conforme: 'Não conforme',
  embarcado: 'Embarcado',
}

function fmtData(iso: string | null) {
  if (!iso) return ''
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function DevolucoesPage() {
  const dialog = useDialog()
  const toast = useToast()

  const [lista, setLista] = useState<Devolucao[]>([])
  const [total, setTotal] = useState(0)
  const [carregando, setCarregando] = useState(true)
  const [filtro, setFiltro] = useState('')

  // Marcar: procura pelo número (mesmo localizar das outras telas) e marca com motivo
  const [numero, setNumero] = useState('')
  const [achados, setAchados] = useState<Localizacao[] | null>(null)
  const [buscando, setBuscando] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [enviando, setEnviando] = useState<number | null>(null)

  const carregar = useCallback(async () => {
    setCarregando(true)
    try {
      const r = await supervisorApi.listarDevolucoes(filtro.trim() ? { search: filtro.trim() } : {})
      setLista(r.results ?? r)
      setTotal(r.count ?? (r.results ?? r).length)
    } finally {
      setCarregando(false)
    }
  }, [filtro])

  useEffect(() => {
    const t = setTimeout(carregar, filtro ? 300 : 0)
    return () => clearTimeout(t)
  }, [carregar, filtro])

  async function procurar(e?: React.FormEvent) {
    e?.preventDefault()
    const q = numero.replace(/\D/g, '')
    if (!q) return
    setBuscando(true)
    try {
      setAchados(await supervisorApi.localizar(q))
    } catch {
      toast.erro('Não deu para procurar agora')
    } finally {
      setBuscando(false)
    }
  }

  async function marcar(d: Localizacao) {
    const ok = await dialog.confirm({
      title: `Marcar ${nomeDoc(d.tipo)} ${d.numero_externo} para devolução?`,
      message: (
        <>
          {d.status === 'embarcado'
            ? 'A nota sai de Embarcados e fica aqui, com os dados do embarque guardados.'
            : `A conferência para${d.conferente ? ` — ${d.conferente} vê a tela bloqueada` : ''} e o documento sai das filas.`}
          {' '}Volumes e quantidades ficam guardados.
          <br /><br />
          As caixas e fardos de OP desta nota ficam <strong>livres para outra nota</strong>. Dá para desfazer nesta
          tela enquanto nenhuma dessas OPs for lida em outra nota.
          {motivo.trim() && <><br /><br />Motivo: <strong>{motivo.trim()}</strong></>}
        </>
      ),
      confirmText: 'Marcar devolução',
      variant: 'warning',
    })
    if (!ok) return
    setEnviando(d.id)
    try {
      await supervisorApi.marcarDevolucao(d.id, motivo.trim())
      toast.ok(`Devolução marcada: ${nomeDoc(d.tipo)} ${d.numero_externo}`)
      setAchados(null)
      setNumero('')
      setMotivo('')
      carregar()
    } catch (e: any) {
      toast.erro(e?.response?.data?.erro || 'Não deu para marcar')
    } finally {
      setEnviando(null)
    }
  }

  async function desfazer(d: Devolucao) {
    const volta = ROTULO_STATUS[d.status_anterior] || 'Pendente'
    const ok = await dialog.confirm({
      title: `Desfazer a devolução de ${nomeDoc(d.tipo)} ${d.numero_externo}?`,
      message: `O documento volta para "${volta}", como estava antes.`,
      confirmText: 'Desfazer',
      variant: 'question',
    })
    if (!ok) return
    setEnviando(d.id)
    try {
      await supervisorApi.desfazerDevolucao(d.id)
      toast.ok(`${nomeDoc(d.tipo)} ${d.numero_externo} voltou para ${volta}`)
      carregar()
    } catch (e: any) {
      // o servidor recusa quando uma OP desta nota já foi lida em outra — o motivo vem no `erro`
      const erro: string | undefined = e?.response?.data?.erro
      if (erro) toast.erro('Não deu para desfazer', { detalhe: erro })
      else toast.erro('Não deu para desfazer')
    } finally {
      setEnviando(null)
    }
  }

  return (
    <div className="p-4">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">Devoluções</h1>
          <p className="text-sm text-ink-muted">
            Notas que vão ser devolvidas — a conferência para e as OPs dela ficam livres para outra nota.
            Situação só do Separa (não existe no Senior).
          </p>
        </div>
        <button onClick={carregar} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2 shrink-0">
          Atualizar
        </button>
      </div>

      {/* Marcar */}
      <section className="bg-surface-card border border-surface-border rounded-xl p-4 mb-6">
        <h2 className="text-sm font-semibold text-ink mb-3">Marcar uma nota para devolução</h2>
        <form onSubmit={procurar} className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col text-xs text-ink-muted gap-1">
            Número da NF ou do pedido
            <input
              value={numero}
              onChange={(e) => { setNumero(e.target.value); setAchados(null) }}
              inputMode="numeric"
              placeholder="ex.: 152700"
              className="w-44 min-h-[44px] px-3 rounded-lg border border-surface-border bg-surface-bg text-ink"
            />
          </label>
          <label className="flex flex-col text-xs text-ink-muted gap-1 flex-1 min-w-[220px]">
            Motivo (opcional)
            <input
              value={motivo}
              onChange={(e) => setMotivo(e.target.value)}
              maxLength={255}
              placeholder="ex.: cliente recusou"
              className="min-h-[44px] px-3 rounded-lg border border-surface-border bg-surface-bg text-ink"
            />
          </label>
          <button
            type="submit"
            disabled={buscando || !numero.replace(/\D/g, '')}
            className="min-h-[44px] px-4 rounded-lg bg-ink text-surface-card text-sm font-semibold disabled:opacity-40"
          >
            {buscando ? 'Procurando…' : 'Procurar'}
          </button>
        </form>

        {achados && (
          <div className="mt-3 space-y-2">
            {achados.length === 0 && <p className="text-sm text-ink-subtle">Nenhum documento com esse número no Separa.</p>}
            {achados.map((d) => {
              const pode = PODE_DEVOLVER.has(d.status)
              return (
                <div key={d.id} className="flex flex-wrap items-center gap-3 border border-surface-border rounded-lg px-3 py-2">
                  <div className="flex-1 min-w-[200px]">
                    <p className="text-sm text-ink font-semibold">
                      {nomeDoc(d.tipo)} {d.numero_externo}{' '}
                      <span className={`ml-1 text-xs font-medium px-2 py-0.5 rounded-full ${COR_STATUS[d.status] ?? 'bg-surface-elev text-ink-muted'}`}>
                        {d.status_label}
                      </span>
                    </p>
                    <p className="text-xs text-ink-muted">{d.via ? `${d.via} · ` : ''}{d.descricao}</p>
                  </div>
                  {pode ? (
                    <button
                      onClick={() => marcar(d)}
                      disabled={enviando === d.id}
                      className="min-h-[44px] px-4 rounded-lg bg-fuchsia-600 text-white text-sm font-semibold disabled:opacity-40"
                    >
                      Marcar devolução
                    </button>
                  ) : (
                    <span className="text-xs text-ink-subtle">
                      {d.status === 'devolucao' ? 'já está em devolução' : 'não pode ir para devolução'}
                    </span>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* Lista */}
      <div className="flex items-center justify-between gap-2 mb-3">
        <h2 className="text-sm font-semibold text-ink">
          Em devolução {!carregando && <span className="text-ink-muted font-normal">({total})</span>}
        </h2>
        <input
          value={filtro}
          onChange={(e) => setFiltro(e.target.value)}
          placeholder="Filtrar por número ou cliente"
          className="w-64 min-h-[40px] px-3 rounded-lg border border-surface-border bg-surface-card text-ink text-sm"
        />
      </div>

      {carregando ? (
        <p className="text-ink-muted">Carregando…</p>
      ) : lista.length === 0 ? (
        <p className="text-ink-subtle text-center py-12">Nenhuma nota em devolução.</p>
      ) : (
        <div className="space-y-2">
          {lista.map((d) => (
            <div key={d.id} className="bg-surface-card border border-surface-border rounded-xl p-3 flex flex-wrap items-center gap-3">
              <div className="flex-1 min-w-[240px]">
                <p className="text-ink font-semibold flex flex-wrap items-center gap-2">
                  <span className="font-mono">{d.numero_externo}</span>
                  <DocBadges tipo={d.tipo} frete={d.frete} origem={d.pedidos_origem} />
                  <span className="text-sm font-normal text-ink-muted truncate">{d.cliente}</span>
                </p>
                <p className="text-xs text-ink-muted mt-0.5">
                  marcada {fmtData(d.devolucao_em)}{d.devolucao_por_username ? ` por ${d.devolucao_por_username}` : ''}
                  {' · '}estava <strong className="text-ink">{ROTULO_STATUS[d.status_anterior] || d.status_anterior || '—'}</strong>
                  {d.conferente_username && <> · conferente {d.conferente_username}</>}
                  {d.sequencia_numero != null && <> · sequência {d.sequencia_numero}</>}
                  {' · '}{d.qtd_itens} {d.qtd_itens === 1 ? 'item' : 'itens'}
                </p>
                {d.devolucao_motivo && (
                  <p className="text-sm text-fuchsia-800 dark:text-fuchsia-300 mt-1">Motivo: {d.devolucao_motivo}</p>
                )}
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <HistoricoBotao pedidoId={d.id} />
                <button
                  onClick={() => desfazer(d)}
                  disabled={enviando === d.id}
                  className="min-h-[40px] px-3 rounded-lg border border-surface-border text-sm text-ink hover:bg-surface-elev disabled:opacity-40"
                >
                  Desfazer
                </button>
              </div>
            </div>
          ))}
          {total > lista.length && (
            <p className="text-xs text-ink-subtle text-center py-2">
              Mostrando {lista.length} de {total} — use o filtro para achar as outras.
            </p>
          )}
        </div>
      )}
    </div>
  )
}
