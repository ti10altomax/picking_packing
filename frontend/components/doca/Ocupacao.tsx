'use client'
import type { DocaTotais, Veiculo } from '@/lib/api'

/**
 * Medidor de ocupação do caminhão (2026-12-02, tela da doca): m³ das caixas já na doca (verde)
 * + das que ainda estão na separação (cinza) contra o m³ do baú. Sem caminhão informado, mostra
 * só os m³. Caixa sem medida (volume sem embalagem do Senior) não entra na conta e aparece contada.
 * Peso: ainda não existe no Separa — a linha aparece quando o veículo tem peso máximo, como aviso.
 */

/** m³ com 1 casa; abaixo de 10, 2 casas (uma caixa pequena tem 0,03 m³ e não pode virar "0,0") */
export function m3(v: number) {
  const casas = Math.abs(v) < 10 ? 2 : 1
  return v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas })
}

export function Ocupacao({ totais, veiculo }: { totais: DocaTotais; veiculo: Veiculo | null }) {
  const cap = veiculo?.m3 ?? 0
  const doca = totais.m3_na_doca
  const separacao = Math.max(totais.m3 - totais.m3_na_doca, 0)
  const escala = Math.max(cap, totais.m3, 0.001)
  const pct = (v: number) => `${Math.min((v / escala) * 100, 100)}%`
  const ocupaDoca = cap ? (doca / cap) * 100 : null
  const ocupaTudo = cap ? (totais.m3 / cap) * 100 : null
  const passou = cap > 0 && totais.m3 > cap

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-4">
      <div className="flex items-baseline justify-between gap-3 flex-wrap">
        <p className="text-sm font-semibold text-ink">Ocupação do caminhão</p>
        {cap > 0 ? (
          <p className="text-sm text-ink-muted tabular-nums">
            na doca <strong className="text-ink">{m3(doca)} m³</strong> de {m3(cap)} m³
            {ocupaDoca !== null && <> — <strong className="text-ink">{Math.round(ocupaDoca)}%</strong></>}
          </p>
        ) : (
          <p className="text-sm text-ink-muted">Informe o caminhão para ver a porcentagem</p>
        )}
      </div>

      <div className="relative mt-3 h-7 rounded-lg bg-surface-elev overflow-hidden">
        <div className="absolute inset-y-0 left-0 bg-emerald-500" style={{ width: pct(doca) }} />
        <div className="absolute inset-y-0 bg-zinc-400/70 dark:bg-zinc-500/70" style={{ left: pct(doca), width: pct(separacao) }} />
        {cap > 0 && (
          <div className="absolute inset-y-0 w-0.5 bg-ink" style={{ left: `calc(${pct(cap)} - 1px)` }} title={`baú: ${m3(cap)} m³`} />
        )}
      </div>

      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-muted">
        <span><span className="inline-block w-2.5 h-2.5 rounded-sm bg-emerald-500 mr-1 align-middle" />na doca {m3(doca)} m³ ({totais.volumes_na_doca} cx.)</span>
        <span><span className="inline-block w-2.5 h-2.5 rounded-sm bg-zinc-400 mr-1 align-middle" />ainda na separação {m3(separacao)} m³ ({totais.volumes - totais.volumes_na_doca} cx.)</span>
        {cap > 0 && <span><span className="inline-block w-0.5 h-3 bg-ink mr-1 align-middle" />baú {m3(cap)} m³</span>}
        {ocupaTudo !== null && <span>com tudo: <strong className={passou ? 'text-red-600 dark:text-red-400' : 'text-ink'}>{Math.round(ocupaTudo)}%</strong></span>}
      </div>

      {passou && (
        <p className="mt-2 text-sm font-medium text-red-700 dark:text-red-300">
          Não cabe num caminhão só: faltam {m3(totais.m3 - cap)} m³.
        </p>
      )}
      {totais.sem_medida > 0 && (
        <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">
          ⚠ {totais.sem_medida} caixa(s) sem medida ({totais.sem_medida_na_doca} na doca) — volume sem embalagem do Senior
          (conferido antes de 01/12 ou produto sem código de embalagem). Não entram na conta.
        </p>
      )}
      {veiculo?.peso_max_kg ? (
        <p className="mt-1 text-xs text-ink-subtle">Peso máximo do caminhão: {veiculo.peso_max_kg.toLocaleString('pt-BR')} kg — o peso das caixas ainda não existe no Separa.</p>
      ) : null}
    </div>
  )
}
