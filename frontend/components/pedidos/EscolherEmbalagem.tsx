'use client'
import { medidasEmbalagem, type Embalagem } from '@/lib/embalagem'

/**
 * Lista de embalagens para abrir um volume (2026-12-01). A sugerida (embalagem do produto no
 * Senior) vem marcada e com o selo "do produto"; o conferente confirma ou troca.
 */
export function EscolherEmbalagem({
  embalagens, valor, sugerida, onEscolher, erro, onRecarregar,
}: {
  embalagens: Embalagem[]
  valor: number | null
  sugerida: number | null
  onEscolher: (codigo: number) => void
  erro?: boolean
  onRecarregar?: () => void
}) {
  if (!embalagens.length) {
    return erro ? (
      <button type="button" onClick={onRecarregar} className="text-sm text-red-600 dark:text-red-400 py-3 text-left underline">
        Não foi possível carregar as embalagens — toque para tentar de novo.
      </button>
    ) : (
      <p className="text-sm text-ink-muted py-3">Carregando embalagens…</p>
    )
  }
  // A sugerida primeiro, para não precisar rolar no coletor
  const ordenadas = sugerida
    ? [...embalagens].sort((a, b) => Number(b.codigo === sugerida) - Number(a.codigo === sugerida))
    : embalagens
  return (
    <div className="grid grid-cols-2 gap-2">
      {ordenadas.map((e) => {
        const marcada = valor === e.codigo
        return (
          <button
            key={e.codigo}
            type="button"
            onClick={() => onEscolher(e.codigo)}
            className={`min-h-[56px] rounded-xl border-2 px-3 py-2 text-left transition-all ${
              marcada
                ? 'border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300 dark:border-blue-500/60'
                : 'border-surface-border bg-surface-card text-ink hover:border-ink-subtle'
            }`}
          >
            <span className="block text-sm font-semibold leading-tight">{e.descricao}</span>
            <span className="block text-[11px] text-ink-muted leading-tight mt-0.5">
              {medidasEmbalagem(e) || (e.tipo === 'fardo' ? 'fardo' : 'caixa')}
              {e.codigo === sugerida && (
                <span className="ml-1 font-semibold text-emerald-600 dark:text-emerald-400">· do produto</span>
              )}
            </span>
          </button>
        )
      })}
    </div>
  )
}
