'use client'
import { useEffect, useState } from 'react'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { embarquesApi, type EmbarqueResumo } from '@/lib/api'

/**
 * Romaneio do embarque (2026-11-28) — o do Separa, enquanto o relatório oficial do Senior não
 * sai por web service (fase 2). Uma linha por nota com os volumes bipados × esperados.
 */

function fmt(iso: string | null) {
  return iso ? new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—'
}

const SIT: Record<string, string> = { ok: 'OK', falta: 'FALTA', sobra: 'SOBRA', sem_referencia: 'sem ref.' }

export default function RomaneioPage() {
  const { id } = useParams<{ id: string }>()
  const [dados, setDados] = useState<EmbarqueResumo | null>(null)

  useEffect(() => { embarquesApi.detalhe(Number(id)).then(setDados).catch(() => setDados(null)) }, [id])

  if (!dados) return <p className="p-4 text-ink-muted">Carregando…</p>
  const e = dados.embarque
  const t = dados.totais

  return (
    <div className="p-4 print:p-0 max-w-[1000px]">
      <div className="flex items-center justify-between mb-4 print:hidden">
        <Link href={`/supervisor/embarques/${e.id}`} className="text-sm text-blue-600 dark:text-blue-400">← Embarque {e.numero}</Link>
        <button onClick={() => window.print()} className="h-11 px-4 rounded-lg bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 text-sm font-semibold">Imprimir</button>
      </div>

      <h1 className="text-xl font-bold">Romaneio de embarque nº {e.numero}</h1>
      <p className="text-sm mb-3">Separa · Altomax{e.status !== 'fechado' ? ` · ${e.status_label.toUpperCase()}` : ''}</p>
      <table className="text-sm mb-4">
        <tbody>
          <tr><td className="pr-4 text-ink-muted">Transportadora</td><td className="font-semibold">{e.transportadora || e.codtra}</td></tr>
          <tr><td className="pr-4 text-ink-muted">Placa / motorista</td><td>{e.placa || '—'} · {e.motorista || '—'}</td></tr>
          <tr><td className="pr-4 text-ink-muted">Aberto</td><td>{fmt(e.criado_em)}{e.criado_por ? ` por ${e.criado_por}` : ''}</td></tr>
          <tr><td className="pr-4 text-ink-muted">Fechado</td><td>{fmt(e.fechado_em)}{e.fechado_por ? ` por ${e.fechado_por}` : ''}</td></tr>
          {dados.embarques_senior.length > 0 && <tr><td className="pr-4 text-ink-muted">Embarque no Senior</td><td>{dados.embarques_senior.join(', ')}</td></tr>}
        </tbody>
      </table>

      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="border-b-2 border-ink text-left">
            <th className="py-1.5 pr-2">#</th><th className="py-1.5 pr-2">Nota / pedido</th><th className="py-1.5 pr-2">Cliente</th>
            <th className="py-1.5 pr-2 text-right">Volumes</th><th className="py-1.5 pr-2 text-right">Esperados</th><th className="py-1.5">Situação</th>
          </tr>
        </thead>
        <tbody>
          {dados.notas.map((n, i) => (
            <tr key={n.id} className="border-b border-surface-border break-inside-avoid">
              <td className="py-1.5 pr-2 tabular-nums">{i + 1}</td>
              <td className="py-1.5 pr-2 font-medium">{n.tipo === 'nota_fiscal' ? `NF ${n.numero_externo}` : `Ped. ${n.numero_externo}${n.nf_numero ? ` / NF ${n.nf_numero}` : ''}`}</td>
              <td className="py-1.5 pr-2">{n.cliente}</td>
              <td className="py-1.5 pr-2 text-right tabular-nums">{n.lidos}</td>
              <td className="py-1.5 pr-2 text-right tabular-nums">{n.esperados ?? '—'}</td>
              <td className="py-1.5">{SIT[n.situacao]}{n.sem_conferencia ? ' · sem conferência' : ''}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t-2 border-ink font-semibold">
            <td colSpan={3} className="py-1.5">{t.notas} nota(s)</td>
            <td className="py-1.5 pr-2 text-right tabular-nums">{t.volumes_lidos}</td>
            <td className="py-1.5 pr-2 text-right tabular-nums">{t.volumes_esperados}</td>
            <td />
          </tr>
        </tfoot>
      </table>

      {e.divergencias_no_fechamento.length > 0 && (
        <div className="mt-4 text-sm">
          <p className="font-semibold">Divergências no fechamento</p>
          <ul className="list-disc pl-5">{e.divergencias_no_fechamento.map((d, i) => <li key={i}>{d}</li>)}</ul>
        </div>
      )}

      <div className="mt-12 grid grid-cols-2 gap-10 text-sm text-center">
        <div><div className="border-t border-ink pt-1">Responsável pelo embarque</div></div>
        <div><div className="border-t border-ink pt-1">Motorista</div></div>
      </div>
    </div>
  )
}
