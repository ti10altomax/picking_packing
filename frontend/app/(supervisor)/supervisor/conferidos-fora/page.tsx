'use client'
import { useCallback, useEffect, useState } from 'react'
import { supervisorApi, type Localizacao } from '@/lib/api'
import { useDialog } from '@/components/Dialog'
import { useToast } from '@/components/Toast'
import { HistoricoBotao } from '@/components/pedidos/HistoricoPedido'
import { DocBadges, nomeDoc } from '@/components/ui/DocBadges'
import { COR_STATUS } from '@/components/pedidos/OndeEsta'
import { ListaNotasModal } from '@/components/pedidos/ListaNotas'
import { useMarcarConferidoFora } from '@/components/pedidos/ConferidoFora'

// Conferido fora do Separa (2026-12-03): nota que o galpão conferiu sem o Separa. A situação existe
// só no Separa; o documento sai de Vendas e do Pátio e conta como finalizado na sequência.
// Quando a nota embarca no Senior vira Embarcado como as outras. "Desfazer" volta para onde estava.
// Sup. Pátio e admin.

type ConferidoFora = {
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
  conferido_fora_em: string | null
  conferido_fora_motivo: string
  conferido_fora_por_username: string | null
}

// apps/pedidos/conferido_fora.py STATUS_PERMITIDOS
const PODE_MARCAR = new Set(['pendente', 'selecionado', 'atribuido'])

const ROTULO_STATUS: Record<string, string> = {
  pendente: 'Pendente', selecionado: 'Selecionado', atribuido: 'Atribuído',
}

function fmtData(iso: string | null) {
  if (!iso) return ''
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export default function ConferidosForaPage() {
  const dialog = useDialog()
  const toast = useToast()
  const marcarConferidoFora = useMarcarConferidoFora()

  const [lista, setLista] = useState<ConferidoFora[]>([])
  const [total, setTotal] = useState(0)
  const [carregando, setCarregando] = useState(true)
  const [filtro, setFiltro] = useState('')

  const [numero, setNumero] = useState('')
  const [achados, setAchados] = useState<Localizacao[] | null>(null)
  const [buscando, setBuscando] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [enviando, setEnviando] = useState<number | null>(null)
  const [listaAberta, setListaAberta] = useState(false)

  const carregar = useCallback(async () => {
    setCarregando(true)
    try {
      const r = await supervisorApi.listarConferidosFora(filtro.trim() ? { search: filtro.trim() } : {})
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
    setEnviando(d.id)
    try {
      if (await marcarConferidoFora([d.id], motivo)) {
        setAchados(null)
        setNumero('')
        setMotivo('')
        carregar()
      }
    } finally {
      setEnviando(null)
    }
  }

  async function desfazer(d: ConferidoFora) {
    const volta = ROTULO_STATUS[d.status_anterior] || 'Pendente'
    const ok = await dialog.confirm({
      title: `Desfazer "conferido fora" de ${nomeDoc(d.tipo)} ${d.numero_externo}?`,
      message: `O documento volta para "${volta}", como estava antes.`,
      confirmText: 'Desfazer',
      variant: 'question',
    })
    if (!ok) return
    setEnviando(d.id)
    try {
      await supervisorApi.desfazerConferidoFora(d.id)
      toast.ok(`${nomeDoc(d.tipo)} ${d.numero_externo} voltou para ${volta}`)
      carregar()
    } catch (e: any) {
      toast.erro(e?.response?.data?.erro || 'Não deu para desfazer')
    } finally {
      setEnviando(null)
    }
  }

  return (
    <div className="p-4">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">Conferidos fora do Separa</h1>
          <p className="text-sm text-ink-muted">
            Notas que o galpão conferiu sem o Separa — saem de Vendas e do Pátio. Situação só do Separa (não existe no Senior).
          </p>
        </div>
        <button onClick={carregar} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2 shrink-0">
          Atualizar
        </button>
      </div>

      {/* Marcar */}
      <section className="bg-surface-card border border-surface-border rounded-xl p-4 mb-6">
        <h2 className="text-sm font-semibold text-ink mb-3">Marcar como conferido fora do Separa</h2>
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
              placeholder="ex.: conferida no papel pela expedição"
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
          <button
            type="button"
            onClick={() => setListaAberta(true)}
            className="min-h-[44px] px-4 rounded-lg border border-surface-border text-sm text-ink hover:bg-surface-elev"
          >
            Colar lista
          </button>
        </form>
        <p className="text-xs text-ink-subtle mt-2">
          Na fila do Pátio e na tela da sequência, marque os documentos e use o botão "Conferido fora do Separa" da barra de baixo.
        </p>

        {achados && (
          <div className="mt-3 space-y-2">
            {achados.length === 0 && <p className="text-sm text-ink-subtle">Nenhum documento com esse número no Separa.</p>}
            {achados.map((d) => {
              const pode = PODE_MARCAR.has(d.status)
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
                      className="min-h-[44px] px-4 rounded-lg bg-slate-600 hover:bg-slate-500 text-white text-sm font-semibold disabled:opacity-40"
                    >
                      Marcar conferido fora
                    </button>
                  ) : (
                    <span className="text-xs text-ink-subtle">
                      {d.status === 'conferido_fora' ? 'já está como conferido fora' : 'só Pendente, Selecionado ou Atribuído'}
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
          Conferidos fora {!carregando && <span className="text-ink-muted font-normal">({total})</span>}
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
        <p className="text-ink-subtle text-center py-12">Nenhum documento conferido fora do Separa.</p>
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
                  marcado {fmtData(d.conferido_fora_em)}{d.conferido_fora_por_username ? ` por ${d.conferido_fora_por_username}` : ''}
                  {' · '}estava <strong className="text-ink">{ROTULO_STATUS[d.status_anterior] || d.status_anterior || '—'}</strong>
                  {d.conferente_username && <> · conferente {d.conferente_username}</>}
                  {d.sequencia_numero != null && <> · sequência {d.sequencia_numero}</>}
                  {d.transportadora && <> · {d.transportadora}</>}
                  {' · '}{d.qtd_itens} {d.qtd_itens === 1 ? 'item' : 'itens'}
                </p>
                {d.conferido_fora_motivo && (
                  <p className="text-sm text-slate-700 dark:text-slate-300 mt-1">Motivo: {d.conferido_fora_motivo}</p>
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
              Mostrando {lista.length} de {total} — use o filtro para achar os outros.
            </p>
          )}
        </div>
      )}

      {listaAberta && (
        <ListaNotasModal
          modo="conferido_fora"
          onClose={() => setListaAberta(false)}
          onEnviar={async (ids) => {
            const ok = await marcarConferidoFora(ids, motivo)
            if (ok) { setMotivo(''); carregar() }
            return ok
          }}
        />
      )}
    </div>
  )
}
