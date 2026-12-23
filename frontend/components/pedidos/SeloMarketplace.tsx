import type { MarketplaceResumo } from '@/lib/api'

/**
 * Nota do e-commerce na sequência (2026-12-23): enquanto a etiqueta do marketplace não foi
 * baixada, a nota não pode ser conferida. O selo diz isso; a linha de baixo diz de qual
 * marketplace é, o pedido lá e o que está acontecendo. Vermelho = parou e alguém precisa olhar.
 */
export function SeloAguardandoEtiqueta({ parada }: { parada?: boolean }) {
  return (
    <span
      className={`text-xs px-2 py-0.5 rounded-full font-semibold tracking-wide ${
        parada
          ? 'bg-red-100 text-red-700 dark:bg-red-500/20 dark:text-red-300'
          : 'bg-indigo-100 text-indigo-800 dark:bg-indigo-500/15 dark:text-indigo-300'
      }`}
      title={
        parada
          ? 'A nota espera a etiqueta do marketplace e parou: alguém precisa olhar o motivo'
          : 'A nota só pode ser conferida depois que a etiqueta do marketplace for baixada'
      }
    >
      {parada ? '⚠ ETIQUETA PARADA' : 'AGUARDANDO ETIQUETA'}
    </span>
  )
}

export function LinhaMarketplace({ m, aguardando }: { m: MarketplaceResumo; aguardando?: boolean }) {
  const partes = [m.canal_label, m.pedido ? `pedido ${m.pedido}` : ''].filter(Boolean)
  const situacao = m.parada
    ? m.detalhe || m.parada_label
    : aguardando
      ? m.detalhe || m.etapa_label
      : m.liberada_em
        ? `etiqueta baixada${m.rastreio ? ` · rastreio ${m.rastreio}` : ''}`
        : ''
  return (
    <p className={`text-xs truncate ${m.parada && aguardando ? 'text-red-600 dark:text-red-400' : 'text-ink-subtle'}`}>
      {partes.join(' · ')}
      {situacao && <> — {situacao}</>}
    </p>
  )
}
