'use client'
import { useEffect, useState } from 'react'
import { impressaoApi, type ImpressoraEtiqueta } from '@/lib/api'
import { useToast } from '@/components/Toast'
import { IconeEtiqueta } from './ImprimirEtiqueta'

/**
 * Janela "Onde imprimir?" da etiqueta do marketplace (2026-12-23), aberta ao concluir a
 * conferência de uma nota do e-commerce quando o conferente não tem impressora própria.
 * Só impressoras de etiqueta: a etiqueta do marketplace não tem página do navegador.
 * A impressora escolhida aqui NÃO fica gravada como a do conferente — a pergunta volta na
 * próxima nota (decisão de 23/12, enquanto o e-commerce não tem impressora).
 */
export function EscolherImpressoraEtiqueta({
  pedidoId, marketplace, onFechar,
}: {
  pedidoId: number
  /** Nome do marketplace para o título ("Shopee") */
  marketplace?: string
  /** `impressa` = saiu (ou entrou na fila do agente) */
  onFechar: (impressa: boolean) => void
}) {
  const [impressoras, setImpressoras] = useState<ImpressoraEtiqueta[] | null>(null)
  const [escolhida, setEscolhida] = useState<number | null>(null)
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const toast = useToast()

  useEffect(() => {
    impressaoApi.impressoras()
      .then((d) => {
        setImpressoras(d.impressoras)
        // a última usada neste navegador, se ainda existe; senão nenhuma marcada
        const salva = Number(typeof window !== 'undefined' ? window.localStorage.getItem('etiqueta_impressora_marketplace') : NaN)
        setEscolhida(d.impressoras.some((i) => i.id === salva) ? salva : d.impressoras.length === 1 ? d.impressoras[0].id : null)
      })
      .catch(() => setImpressoras([]))
  }, [])

  async function imprimir() {
    if (escolhida === null || enviando) return
    setEnviando(true)
    setErro(null)
    try {
      const r = await impressaoApi.imprimir(pedidoId, { impressora_id: escolhida })
      window.localStorage.setItem('etiqueta_impressora_marketplace', String(escolhida))
      toast.ok(r.impressao.canal === 'agente' ? 'Etiqueta na fila do agente' : 'Etiqueta enviada à impressora', {
        detalhe: `Etiqueta do marketplace → ${r.impressao.impressora}. Cole na embalagem.`, duracao: 5000,
      })
      onFechar(true)
    } catch (e: unknown) {
      const d = (e as { response?: { data?: { erro?: string } } })?.response?.data
      setErro(d?.erro ?? 'Não foi possível imprimir. Tente de novo ou escolha outra impressora.')
    } finally {
      setEnviando(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/50 p-0 sm:p-4" role="dialog" aria-modal="true">
      <div className="w-full sm:max-w-md bg-surface-card border border-surface-border rounded-t-2xl sm:rounded-2xl shadow-xl p-4 max-h-[90vh] flex flex-col">
        <div className="flex items-center gap-2 text-ink">
          <IconeEtiqueta />
          <h2 className="text-base font-semibold">Onde imprimir a etiqueta{marketplace ? ` da ${marketplace}` : ' do marketplace'}?</h2>
        </div>
        <p className="mt-1 text-sm text-ink-muted">Conferência concluída. Escolha a impressora e cole a etiqueta na embalagem.</p>

        <div className="mt-3 overflow-y-auto">
          {impressoras === null ? (
            <p className="text-sm text-ink-muted py-3">Carregando impressoras…</p>
          ) : impressoras.length === 0 ? (
            <p className="text-sm text-red-600 dark:text-red-400 py-3">
              Nenhuma impressora de etiquetas cadastrada. O supervisor imprime depois em Gestão → Conferidos.
            </p>
          ) : (
            <ul className="space-y-1">
              {impressoras.map((i) => (
                <li key={i.id}>
                  <label className={`flex items-center gap-3 px-3 py-2 rounded-xl border-2 cursor-pointer min-h-[52px] ${
                    escolhida === i.id ? 'border-emerald-500 bg-emerald-50 dark:bg-emerald-500/10' : 'border-surface-border hover:bg-surface-elev'
                  }`}>
                    <input type="radio" name="imp-mkt" checked={escolhida === i.id} onChange={() => setEscolhida(i.id)} />
                    <span className="flex-1 min-w-0">
                      <span className="block text-sm font-medium text-ink truncate">{i.nome}</span>
                      <span className="block text-xs text-ink-subtle truncate">
                        {i.tipo_conexao === 'rede' ? `rede ${i.ip ?? ''}` : 'USB via agente'}{i.mesa ? ` · ${i.mesa}` : ''}
                      </span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </div>

        {erro && <p className="mt-2 text-sm text-red-600 dark:text-red-400">{erro}</p>}

        <div className="mt-4 flex gap-2">
          <button
            type="button"
            onClick={() => onFechar(false)}
            disabled={enviando}
            className="flex-1 min-h-[48px] rounded-xl border border-surface-border text-sm font-medium text-ink-muted hover:bg-surface-elev disabled:opacity-50"
          >
            Depois
          </button>
          <button
            type="button"
            onClick={imprimir}
            disabled={escolhida === null || enviando}
            className="flex-[2] min-h-[48px] rounded-xl bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 text-sm font-semibold disabled:opacity-50"
          >
            {enviando ? 'Enviando…' : 'Imprimir'}
          </button>
        </div>
      </div>
    </div>
  )
}
