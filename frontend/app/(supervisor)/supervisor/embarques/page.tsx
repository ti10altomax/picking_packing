'use client'
import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { embarquesApi, type EmbarqueSepara } from '@/lib/api'
import { useToast } from '@/components/Toast'

/**
 * Embarques (2026-11-28): o embarque conferido por volume. Quem embarca abre um embarque para a
 * transportadora e bipa a etiqueta de cada caixa (no coletor, ou aqui com um leitor USB). A tela
 * lista os abertos e os fechados dos últimos 7 dias e abre um novo.
 */

function fmt(iso: string | null) {
  return iso ? new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : ''
}

export default function EmbarquesPage() {
  const router = useRouter()
  const toast = useToast()
  const [lista, setLista] = useState<EmbarqueSepara[] | null>(null)
  const [opcoes, setOpcoes] = useState<{ codtra: string; transportadora: string; notas: number }[]>([])
  const [codtra, setCodtra] = useState('')
  const [placa, setPlaca] = useState('')
  const [motorista, setMotorista] = useState('')
  const [criando, setCriando] = useState(false)

  const carregar = useCallback(async () => {
    try {
      const [l, t] = await Promise.all([embarquesApi.listar(), embarquesApi.transportadoras()])
      setLista(l.embarques)
      setOpcoes(t.transportadoras)
    } catch {
      setLista([])
      toast.erro('Não deu para carregar os embarques')
    }
  }, [toast])

  useEffect(() => { carregar() }, [carregar])

  async function criar(e: React.FormEvent) {
    e.preventDefault()
    const t = opcoes.find((o) => o.codtra === codtra)
    if (!t) return
    setCriando(true)
    try {
      const emb = await embarquesApi.criar({ codtra: t.codtra, transportadora: t.transportadora, placa, motorista })
      router.push(`/supervisor/embarques/${emb.id}`)
    } catch {
      toast.erro('Não deu para abrir o embarque')
      setCriando(false)
    }
  }

  const campo = 'h-11 px-3 rounded-lg bg-surface-elev border border-surface-border text-ink text-sm outline-none focus:border-blue-400'

  return (
    <div className="p-4">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">Embarques</h1>
          <p className="text-sm text-ink-muted">Conferência dos volumes que sobem no caminhão, caixa a caixa</p>
        </div>
        <button onClick={carregar} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2">Atualizar</button>
      </div>

      <form onSubmit={criar} className="bg-surface-card border border-surface-border rounded-xl p-3 mb-4 flex flex-wrap gap-2 items-end">
        <div className="flex-1 min-w-[220px]">
          <label className="text-xs text-ink-subtle block mb-1">Transportadora (notas conferidas esperando)</label>
          <select value={codtra} onChange={(e) => setCodtra(e.target.value)} className={`w-full ${campo}`}>
            <option value="">Escolha…</option>
            {opcoes.map((o) => <option key={o.codtra} value={o.codtra}>{o.transportadora || o.codtra} ({o.notas})</option>)}
          </select>
        </div>
        <div className="w-32">
          <label className="text-xs text-ink-subtle block mb-1">Placa</label>
          <input value={placa} onChange={(e) => setPlaca(e.target.value.toUpperCase())} className={`w-full ${campo}`} />
        </div>
        <div className="flex-1 min-w-[160px]">
          <label className="text-xs text-ink-subtle block mb-1">Motorista</label>
          <input value={motorista} onChange={(e) => setMotorista(e.target.value)} className={`w-full ${campo}`} />
        </div>
        <button type="submit" disabled={!codtra || criando}
          className="h-11 px-4 bg-blue-600 text-white rounded-lg text-sm font-semibold disabled:opacity-40">
          {criando ? 'Abrindo…' : 'Abrir embarque'}
        </button>
      </form>

      {lista === null ? <p className="text-ink-muted">Carregando…</p> : lista.length === 0 ? (
        <p className="text-ink-subtle text-center py-12">Nenhum embarque aberto nem fechado nos últimos 7 dias.</p>
      ) : (
        <div className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-ink-muted border-b border-surface-border bg-surface-elev/50">
              <th className="px-4 py-2 font-medium">Embarque</th><th className="px-3 py-2 font-medium">Transportadora</th>
              <th className="px-3 py-2 font-medium">Placa</th><th className="px-3 py-2 font-medium text-right">Notas</th>
              <th className="px-3 py-2 font-medium text-right">Volumes</th><th className="px-3 py-2 font-medium">Situação</th>
            </tr></thead>
            <tbody>
              {lista.map((e) => (
                <tr key={e.id} className="border-b border-surface-border last:border-b-0 hover:bg-surface-elev/40">
                  <td className="px-4 py-2.5"><Link href={`/supervisor/embarques/${e.id}`} className="font-semibold text-blue-700 dark:text-blue-300 hover:underline">{e.numero}</Link>
                    <span className="block text-xs text-ink-subtle">{fmt(e.criado_em)}{e.criado_por ? ` · ${e.criado_por}` : ''}</span></td>
                  <td className="px-3 py-2.5">{e.transportadora || e.codtra}</td>
                  <td className="px-3 py-2.5">{e.placa || '—'}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{e.notas ?? 0}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{e.volumes_lidos ?? 0}</td>
                  <td className="px-3 py-2.5">
                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${e.status === 'aberto'
                      ? 'bg-blue-100 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300'
                      : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300'}`}>{e.status_label}</span>
                    {e.fechado_em && <span className="block text-xs text-ink-subtle">{fmt(e.fechado_em)}</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
