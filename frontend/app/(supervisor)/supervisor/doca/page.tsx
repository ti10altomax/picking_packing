'use client'
import { useCallback, useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { codtraUrl, docaApi, type DocaTotais, type DocaTransportadora } from '@/lib/api'
import { useToast } from '@/components/Toast'
import { useDialog } from '@/components/Dialog'
import { m3 } from '@/components/doca/Ocupacao'

/**
 * Doca (2026-12-02): quem leva a mercadoria da separação para a frente bipa o QR da etiqueta de
 * cada caixa. A tela diz, por transportadora, quantas caixas já estão na doca e quantas ainda
 * estão lá atrás, e quantos m³ — o detalhe tem o caminhão, o gráfico de ocupação e o 3D.
 * No embarque bipa-se de novo, como sempre.
 */

type Ultimo = { ok: boolean; titulo: string; detalhe?: string; avisos?: string[]; notaInteira?: { codigo: string; rotulo: string } }

function rotuloNota(n: { tipo: string; numero_externo: string; nf_numero?: string }) {
  return n.tipo === 'nota_fiscal' ? `NF ${n.numero_externo}` : `Pedido ${n.numero_externo}${n.nf_numero ? ` · NF ${n.nf_numero}` : ''}`
}

export default function DocaPage() {
  const toast = useToast()
  const dialog = useDialog()
  const [lista, setLista] = useState<DocaTransportadora[] | null>(null)
  const [totais, setTotais] = useState<DocaTotais | null>(null)
  const [codigo, setCodigo] = useState('')
  const [ultimo, setUltimo] = useState<Ultimo | null>(null)
  const [busca, setBusca] = useState('')
  const fila = useRef<Promise<void>>(Promise.resolve())
  // leitor USB digita onde estiver o foco: a barra volta a ter o foco depois de diálogo e botões
  const scanRef = useRef<HTMLInputElement>(null)
  const focarBarra = () => setTimeout(() => scanRef.current?.focus(), 50)

  const carregar = useCallback(async () => {
    try {
      const r = await docaApi.painel()
      setLista(r.transportadoras)
      setTotais(r.totais)
    } catch {
      setLista((l) => l ?? [])
      toast.erro('Não deu para carregar a doca')
    }
  }, [toast])

  useEffect(() => {
    carregar()
    // outro coletor também bipa: atualiza a cada 30 s só com a aba visível
    const t = setInterval(() => { if (document.visibilityState === 'visible') carregar() }, 30_000)
    return () => clearInterval(t)
  }, [carregar])

  function bipar(cod: string, notaInteira = false) {
    if (!cod.trim()) return
    fila.current = fila.current.then(async () => {
      try {
        const r = await docaApi.bipar(cod.trim(), notaInteira)
        const n = r.nota
        setUltimo({
          ok: true,
          titulo: `${rotuloNota(n)}${r.volume_numero ? ` · volume ${r.volume_numero}/${n.total}` : ` · ${r.marcados ?? 0} caixa(s) marcadas`}`,
          detalhe: `${n.transportadora || 'sem transportadora'} — ${n.na_doca} de ${n.total} na doca${n.faltam.length ? ` · faltam ${n.faltam.join(', ')}` : ' · completa'}`,
          avisos: r.avisos,
        })
        await carregar()
      } catch (e: unknown) {
        const d = (e as { response?: { data?: { erro?: string; codigo?: string; documento?: { numero_externo: string; tipo: string } } } })?.response?.data
        setUltimo({
          ok: false,
          titulo: d?.documento ? rotuloNota(d.documento) : 'Leitura recusada',
          detalhe: d?.erro ?? 'Sem resposta do servidor. Bipe de novo.',
          notaInteira: d?.codigo === 'sem_qr' && d.documento ? { codigo: cod.trim(), rotulo: rotuloNota(d.documento) } : undefined,
        })
      }
    })
  }

  async function marcarNotaInteira(n: { codigo: string; rotulo: string }) {
    const ok = await dialog.confirm({
      title: `Marcar todas as caixas de ${n.rotulo} na doca?`,
      message: 'Todas as caixas desta nota contam como na doca. Use só para etiqueta antiga (sem o QR do volume) e quando você viu todas as caixas aqui.',
      variant: 'warning', confirmText: 'Marcar todas',
    })
    focarBarra()
    if (ok) bipar(n.codigo, true)
  }

  const q = busca.trim().toLowerCase()
  const visiveis = (lista ?? []).filter((t) => !q || (t.transportadora || 'sem transportadora').toLowerCase().includes(q) || t.codtra.includes(q))

  return (
    <div className="p-4">
      <div className="flex items-start justify-between gap-3 flex-wrap mb-3">
        <div>
          <h1 className="text-2xl font-semibold text-ink">Doca</h1>
          <p className="text-sm text-ink-muted">Caixas conferidas que já chegaram na frente para embarcar, por transportadora</p>
        </div>
        <button onClick={() => { carregar(); focarBarra() }} className="h-11 px-4 rounded-lg border border-surface-border bg-surface-card text-sm hover:bg-surface-elev">Atualizar</button>
      </div>

      <form onSubmit={(e) => { e.preventDefault(); bipar(codigo); setCodigo('') }} className="mb-3">
        <input
          ref={scanRef} autoFocus value={codigo} onChange={(e) => setCodigo(e.target.value)}
          placeholder="Bipe o QR da etiqueta da caixa"
          className="w-full h-12 px-4 rounded-xl border-2 border-zinc-300 dark:border-zinc-700 bg-surface-card font-mono text-ink outline-none focus:border-emerald-500"
        />
      </form>
      {ultimo && (
        <div className={`mb-4 rounded-xl border px-4 py-2.5 ${ultimo.ok ? 'border-emerald-300 bg-emerald-50 dark:border-emerald-500/40 dark:bg-emerald-500/10' : 'border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-500/10'}`}>
          <p className={`font-semibold ${ultimo.ok ? 'text-emerald-800 dark:text-emerald-300' : 'text-red-800 dark:text-red-300'}`}>{ultimo.ok ? '✓' : '✕'} {ultimo.titulo}</p>
          {ultimo.detalhe && <p className="text-sm text-ink">{ultimo.detalhe}</p>}
          {(ultimo.avisos ?? []).map((a, i) => <p key={i} className="text-xs text-amber-700 dark:text-amber-300">⚠ {a}</p>)}
          {ultimo.notaInteira && (
            <button onClick={() => marcarNotaInteira(ultimo.notaInteira!)} className="mt-2 h-9 px-3 rounded-lg border border-surface-border bg-surface-card text-xs font-medium hover:bg-surface-elev">
              Nota inteira na doca
            </button>
          )}
        </div>
      )}

      {totais && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mb-4">
          <Total rotulo="Caixas na doca" valor={`${totais.volumes_na_doca} / ${totais.volumes}`} />
          <Total rotulo="Notas completas na doca" valor={`${totais.notas_completas} / ${totais.notas}`} />
          <Total rotulo="m³ na doca" valor={m3(totais.m3_na_doca)} />
          <Total rotulo="Caixas sem medida" valor={String(totais.sem_medida)} cls={totais.sem_medida ? 'text-amber-700 dark:text-amber-300' : ''} />
        </div>
      )}

      <section className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
        <div className="px-4 py-2 border-b border-surface-border bg-surface-elev/50 flex items-center gap-3">
          <h2 className="text-sm font-semibold flex-1">Transportadoras ({lista?.length ?? 0})</h2>
          <input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Filtrar"
            className="h-9 w-44 px-3 rounded-lg border border-surface-border bg-surface-card text-sm outline-none" />
        </div>
        {lista === null ? <p className="px-4 py-6 text-ink-muted text-sm">Carregando…</p> :
          visiveis.length === 0 ? <p className="px-4 py-6 text-ink-subtle text-center text-sm">Nenhuma nota conferida esperando embarque.</p> : (
            <ul>
              {visiveis.map((t) => {
                const pct = t.volumes ? (t.volumes_na_doca / t.volumes) * 100 : 0
                return (
                  <li key={t.codtra || '_'} className="border-b border-surface-border last:border-b-0">
                    <Link href={`/supervisor/doca/${codtraUrl(t.codtra)}`} className="flex items-center gap-4 px-4 py-3 hover:bg-surface-elev/40">
                      <div className="flex-1 min-w-0">
                        <p className="font-semibold text-ink truncate">{t.transportadora || 'Sem transportadora'}</p>
                        <p className="text-xs text-ink-muted">
                          {t.notas} nota(s) · {t.notas_completas} completa(s) na doca · {m3(t.m3_na_doca)} de {m3(t.m3)} m³
                          {t.sem_medida ? <span className="text-amber-700 dark:text-amber-300"> · {t.sem_medida} sem medida</span> : null}
                        </p>
                      </div>
                      <div className="w-40 hidden sm:block">
                        <div className="h-2.5 rounded-full bg-surface-elev overflow-hidden">
                          <div className="h-full bg-emerald-500" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                      <span className="tabular-nums text-sm w-20 text-right">{t.volumes_na_doca}/{t.volumes} cx.</span>
                    </Link>
                  </li>
                )
              })}
            </ul>
          )}
      </section>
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
