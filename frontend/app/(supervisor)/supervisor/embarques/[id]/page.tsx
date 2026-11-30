'use client'
import { useCallback, useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { embarquesApi, type EmbarqueNotaResumo, type EmbarqueResumo } from '@/lib/api'
import { useToast } from '@/components/Toast'
import { useDialog } from '@/components/Dialog'
import { useAuthStore } from '@/stores/authStore'

/**
 * Um embarque (2026-11-28): bipagem das caixas (leitor USB no campo), nota a nota com falta e
 * sobra, notas conferidas da transportadora que ficaram de fora, fechar e romaneio.
 */

type Ultimo = { ok: boolean; titulo: string; detalhe?: string; avisos?: string[] }

const SITUACAO: Record<string, { cls: string; rotulo: (n: EmbarqueNotaResumo) => string }> = {
  ok: { cls: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300', rotulo: () => 'completa' },
  falta: { cls: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300', rotulo: (n) => `faltam ${(n.esperados ?? 0) - n.lidos}` },
  sobra: { cls: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300', rotulo: (n) => `sobram ${n.lidos - (n.esperados ?? 0)}` },
  sem_referencia: { cls: 'bg-surface-elev text-ink-muted', rotulo: () => 'sem referência' },
}

function rotuloNota(n: { tipo: string; numero_externo: string; nf_numero?: string }) {
  return n.tipo === 'nota_fiscal' ? `NF ${n.numero_externo}` : `Pedido ${n.numero_externo}${n.nf_numero ? ` · NF ${n.nf_numero}` : ''}`
}

function hora(iso: string) {
  return new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
}

export default function EmbarquePage() {
  const { id } = useParams<{ id: string }>()
  const embId = Number(id)
  const toast = useToast()
  const dialog = useDialog()
  const { user } = useAuthStore()
  const [dados, setDados] = useState<EmbarqueResumo | null>(null)
  const [codigo, setCodigo] = useState('')
  const [ultimo, setUltimo] = useState<Ultimo | null>(null)
  const [aberta, setAberta] = useState<number | null>(null)
  const scanRef = useRef<HTMLInputElement>(null)
  const fila = useRef<Promise<void>>(Promise.resolve())

  const carregar = useCallback(async () => {
    try {
      setDados(await embarquesApi.detalhe(embId))
    } catch {
      toast.erro('Não deu para carregar o embarque')
    }
  }, [embId, toast])

  useEffect(() => { carregar() }, [carregar])

  function bipar(cod: string) {
    if (!cod.trim()) return
    fila.current = fila.current.then(async () => {
      try {
        const r = await embarquesApi.bipar(embId, cod.trim())
        const n = r.nota
        const vol = r.volume_numero ? `volume ${r.volume_numero}${n.esperados ? `/${n.esperados}` : ''}` : `${n.lidos} volume(s)`
        setUltimo({ ok: true, titulo: `${rotuloNota(n)} · ${vol}`, detalhe: `${n.lidos} de ${n.esperados ?? '?'} — ${SITUACAO[n.situacao].rotulo(n)}`, avisos: r.avisos })
        await carregar()
      } catch (e: unknown) {
        const d = (e as { response?: { data?: { erro?: string; documento?: { numero_externo: string } } } })?.response?.data
        setUltimo({ ok: false, titulo: d?.documento ? `Documento ${d.documento.numero_externo}` : 'Leitura recusada', detalhe: d?.erro ?? 'Sem resposta do servidor.' })
      }
    })
  }

  async function acao<T>(fn: () => Promise<T>, erro: string) {
    try {
      return await fn()
    } catch (e: unknown) {
      toast.erro(erro, { detalhe: (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro })
      return null
    }
  }

  async function contar(n: EmbarqueNotaResumo) {
    const resp = window.prompt(`${rotuloNota(n)}: quantas caixas subiram além das já bipadas?`, '1')
    const q = Number(resp)
    if (!resp || !q) return
    if (await acao(() => embarquesApi.confirmar(embId, n.id, q), 'Não deu para contar')) carregar()
  }

  async function tirar(n: EmbarqueNotaResumo) {
    const ok = await dialog.confirm({ title: `Tirar ${rotuloNota(n)}?`, message: 'A nota e as leituras dela saem deste embarque.', variant: 'warning', confirmText: 'Tirar' })
    if (!ok) return
    const r = await acao(() => embarquesApi.removerNota(embId, n.id), 'Não deu para tirar a nota')
    if (r) setDados(r)
  }

  async function fechar() {
    let r = await acao(() => embarquesApi.fechar(embId), 'Não deu para fechar')
    if (!r) return
    if (r.precisa_confirmar) {
      const ok = await dialog.confirm({
        title: 'Fechar com divergência?', variant: 'warning', confirmText: 'Fechar assim', cancelText: 'Voltar',
        message: (r.divergencias ?? []).map((d, i) => <span key={i} className="block">• {d}</span>),
      })
      if (!ok) return
      r = await acao(() => embarquesApi.fechar(embId, true), 'Não deu para fechar')
      if (!r) return
    }
    setDados(r)
    toast.ok(`Embarque ${r.embarque.numero} fechado`)
  }

  async function cancelar() {
    const ok = await dialog.confirm({ title: 'Cancelar o embarque?', message: 'As notas ficam livres para outro embarque.', variant: 'danger', confirmText: 'Cancelar embarque', cancelText: 'Voltar' })
    if (!ok) return
    const r = await acao(() => embarquesApi.cancelar(embId), 'Não deu para cancelar')
    if (r) setDados(r)
  }

  if (!dados) return <p className="p-4 text-ink-muted">Carregando…</p>
  const emb = dados.embarque
  const t = dados.totais
  const aberto = emb.status === 'aberto'
  const podeReabrir = user?.perfil === 'admin' || user?.perfil === 'supervisor_patio'

  return (
    <div className="p-4">
      <div className="flex items-start justify-between gap-3 flex-wrap mb-4">
        <div>
          <p className="text-sm"><Link href="/supervisor/embarques" className="text-blue-600 dark:text-blue-400">← Embarques</Link></p>
          <h1 className="text-2xl font-semibold text-ink">Embarque {emb.numero} · {emb.transportadora || emb.codtra}</h1>
          <p className="text-sm text-ink-muted">
            {emb.status_label}{emb.placa ? ` · placa ${emb.placa}` : ''}{emb.motorista ? ` · ${emb.motorista}` : ''}
            {dados.embarques_senior.length ? ` · no Senior: embarque ${dados.embarques_senior.join(', ')}` : ''}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <Link href={`/supervisor/embarques/${emb.id}/romaneio`} className="h-11 px-4 inline-flex items-center rounded-lg border border-surface-border bg-surface-card text-sm font-medium hover:bg-surface-elev">Romaneio</Link>
          {aberto && <button onClick={cancelar} className="h-11 px-3 text-sm text-red-600 dark:text-red-400">Cancelar</button>}
          {aberto && <button onClick={fechar} className="h-11 px-4 rounded-lg bg-blue-600 text-white text-sm font-semibold">Fechar embarque</button>}
          {emb.status === 'fechado' && podeReabrir && (
            <button onClick={async () => { const r = await acao(() => embarquesApi.reabrir(embId), 'Não deu para reabrir'); if (r) setDados(r) }}
              className="h-11 px-4 rounded-lg border border-surface-border text-sm">Reabrir</button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 mb-4">
        <Total rotulo="Volumes bipados" valor={`${t.volumes_lidos} / ${t.volumes_esperados}`} />
        <Total rotulo="Notas completas" valor={String(t.ok)} cls="text-emerald-700 dark:text-emerald-300" />
        <Total rotulo="Com falta" valor={String(t.falta)} cls={t.falta ? 'text-amber-700 dark:text-amber-300' : ''} />
        <Total rotulo="Com sobra" valor={String(t.sobra)} cls={t.sobra ? 'text-red-700 dark:text-red-300' : ''} />
        <Total rotulo="Conferidas fora do embarque" valor={String(dados.pendentes_total)} cls={dados.pendentes_total ? 'text-amber-700 dark:text-amber-300' : ''} />
      </div>

      {aberto && (
        <form onSubmit={(e) => { e.preventDefault(); bipar(codigo); setCodigo('') }} className="mb-3">
          <input
            ref={scanRef} autoFocus value={codigo} onChange={(e) => setCodigo(e.target.value)}
            placeholder="Bipe o QR da etiqueta (ou digite o número da nota e Enter)"
            className="w-full h-12 px-4 rounded-xl border-2 border-zinc-300 dark:border-zinc-700 bg-surface-card font-mono text-ink outline-none focus:border-blue-500"
          />
        </form>
      )}
      {ultimo && (
        <div className={`mb-4 rounded-xl border px-4 py-2.5 ${ultimo.ok ? 'border-emerald-300 bg-emerald-50 dark:border-emerald-500/40 dark:bg-emerald-500/10' : 'border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-500/10'}`}>
          <p className={`font-semibold ${ultimo.ok ? 'text-emerald-800 dark:text-emerald-300' : 'text-red-800 dark:text-red-300'}`}>{ultimo.ok ? '✓' : '✕'} {ultimo.titulo}</p>
          {ultimo.detalhe && <p className="text-sm text-ink">{ultimo.detalhe}</p>}
          {(ultimo.avisos ?? []).map((a, i) => <p key={i} className="text-xs text-amber-700 dark:text-amber-300">⚠ {a}</p>)}
        </div>
      )}
      {emb.divergencias_no_fechamento.length > 0 && !aberto && (
        <div className="mb-4 rounded-xl border border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10 px-4 py-2.5 text-sm">
          <p className="font-semibold text-amber-900 dark:text-amber-200">Fechado com divergência</p>
          <ul className="list-disc pl-5 text-amber-900 dark:text-amber-200">{emb.divergencias_no_fechamento.map((d, i) => <li key={i}>{d}</li>)}</ul>
        </div>
      )}

      <section className="bg-surface-card border border-surface-border rounded-xl mb-4 overflow-hidden">
        <h2 className="px-4 py-2 text-sm font-semibold border-b border-surface-border bg-surface-elev/50">No caminhão ({t.notas})</h2>
        {dados.notas.length === 0 ? <p className="px-4 py-6 text-ink-subtle text-center text-sm">Nenhuma caixa bipada ainda.</p> : (
          <ul>
            {[...dados.notas].reverse().map((n) => {
              const s = SITUACAO[n.situacao]
              const exp = aberta === n.id
              return (
                <li key={n.id} className="border-b border-surface-border last:border-b-0">
                  <button onClick={() => setAberta(exp ? null : n.id)} className="w-full text-left px-4 py-2.5 hover:bg-surface-elev/40 flex items-center gap-3">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-ink">{rotuloNota(n)} <span className="font-normal text-ink-muted">· {n.cliente || '—'}</span></p>
                      {n.sem_conferencia && <p className="text-xs text-amber-700 dark:text-amber-300">⚠ Sem conferência no Separa</p>}
                      {n.volumes_faltando.length > 0 && <p className="text-xs text-amber-700 dark:text-amber-300">Falta: volume {n.volumes_faltando.join(', ')}</p>}
                    </div>
                    <span className="tabular-nums text-sm">{n.lidos}/{n.esperados ?? '?'}</span>
                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${s.cls}`}>{s.rotulo(n)}</span>
                  </button>
                  {exp && (
                    <div className="px-4 pb-3 text-sm">
                      {n.avisos.map((a, i) => <p key={i} className="text-xs text-amber-700 dark:text-amber-300">⚠ {a}</p>)}
                      <ul className="mt-1 space-y-0.5">
                        {n.leituras.map((l) => (
                          <li key={l.id} className="flex items-center gap-3 text-xs text-ink-muted">
                            <span className="flex-1">{l.volume_numero ? `Volume ${l.volume_numero}` : l.origem_label} · {hora(l.lido_em)}{l.lido_por ? ` · ${l.lido_por}` : ''}</span>
                            {aberto && <button onClick={async () => { const r = await acao(() => embarquesApi.apagarLeitura(embId, l.id), 'Não deu para desfazer'); if (r) setDados(r) }} className="text-red-600 dark:text-red-400">desfazer</button>}
                          </li>
                        ))}
                      </ul>
                      {aberto && (
                        <div className="flex gap-2 mt-2">
                          <button onClick={() => contar(n)} className="h-9 px-3 rounded-lg border border-surface-border text-xs">Contar à mão</button>
                          <button onClick={() => tirar(n)} className="h-9 px-3 rounded-lg border border-red-300 dark:border-red-500/40 text-xs text-red-600 dark:text-red-400">Tirar do embarque</button>
                        </div>
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </section>

      {aberto && (
        <section className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
          <h2 className="px-4 py-2 text-sm font-semibold border-b border-surface-border bg-surface-elev/50">
            Conferidas desta transportadora fora do embarque ({dados.pendentes_total})
          </h2>
          {dados.pendentes.length === 0 ? <p className="px-4 py-6 text-ink-subtle text-center text-sm">Nenhuma.</p> : (
            <table className="w-full text-sm">
              <tbody>
                {dados.pendentes.map((p) => (
                  <tr key={p.pedido_id} className="border-b border-surface-border last:border-b-0">
                    <td className="px-4 py-2 font-medium">{rotuloNota(p)}</td>
                    <td className="px-3 py-2 text-ink-muted">{p.cliente || '—'}{p.em_cotacao ? ' · em cotação' : ''}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{p.volumes} vol.</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </div>
  )
}

function Total({ rotulo, valor, cls = '' }: { rotulo: string; valor: string; cls?: string }) {
  return (
    <div className="bg-surface-card border border-surface-border rounded-xl px-3 py-2.5">
      <p className="text-xs text-ink-muted">{rotulo}</p>
      <p className={`text-2xl font-semibold tabular-nums ${cls || 'text-ink'}`}>{valor}</p>
    </div>
  )
}
