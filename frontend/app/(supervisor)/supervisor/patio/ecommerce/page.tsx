'use client'
import { useCallback, useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { supervisorApi, type ProdutoRelatorioEcommerce, type RelatorioEcommerce } from '@/lib/api'

/**
 * Relatório do e-commerce (Pátio, 2026-12-30).
 * O conferente do e-commerce não tem a nota na mão: este é o papel que ele leva. As notas livres
 * (as mesmas da tela dele, de todas as sequências) agrupadas por produto — código + tamanho —,
 * do que tem mais peças para o que tem menos, com as notas que pedem cada um. É a mesma ordem
 * da tela do conferente. A nota com dois produtos aparece no bloco de cada um, marcada com *.
 */

function fmtCompleto(iso: string) {
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export default function RelatorioEcommercePage() {
  const router = useRouter()
  const [dados, setDados] = useState<RelatorioEcommerce | null>(null)
  const [erro, setErro] = useState('')
  const [carregando, setCarregando] = useState(true)

  const carregar = useCallback(async () => {
    setCarregando(true)
    setErro('')
    try {
      setDados(await supervisorApi.relatorioEcommerce())
    } catch {
      setErro('Erro ao carregar o relatório')
    } finally {
      setCarregando(false)
    }
  }, [])

  useEffect(() => { carregar() }, [carregar])

  if (erro && !dados) return <p className="text-red-500 p-6">{erro}</p>
  if (!dados) return <p className="text-ink-muted p-6">Carregando…</p>

  const voltar = (
    <button
      onClick={() => router.push('/supervisor/patio')}
      className="text-ink-muted hover:text-ink min-h-[44px] px-2 -ml-2"
      aria-label="Voltar para o Pátio"
    >
      ←
    </button>
  )

  if (!dados.ativo) {
    return (
      <div className="p-4">
        <div className="flex items-center gap-2 mb-2">
          {voltar}
          <h1 className="text-2xl font-semibold text-ink">Relatório do e-commerce</h1>
        </div>
        <p className="text-sm text-ink-muted">
          Este relatório é das notas do e-commerce, e o seu usuário não enxerga a empresa do e-commerce.
        </p>
      </div>
    )
  }

  // Com mais de um marketplace, só a nota que NÃO é do principal leva o nome (o papel fica limpo)
  const principal = dados.canais.length > 1 ? dados.canais[0].nome : ''
  const temAsterisco = dados.produtos.some((p) => p.notas.some((n) => n.outros_produtos > 0))

  return (
    <div className="p-4 print:p-0">
      {/* flex-wrap: a 360px o título ocupa a linha e os botões descem para a de baixo */}
      <div className="flex flex-wrap items-center justify-between gap-x-2 mb-1 print:hidden">
        <div className="flex items-center gap-2 min-w-0">
          {voltar}
          <h1 className="text-2xl font-semibold text-ink">Relatório do e-commerce</h1>
        </div>
        <div className="flex items-center gap-1 shrink-0 ml-auto">
          <button
            onClick={carregar}
            disabled={carregando}
            className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2 disabled:opacity-50"
          >
            {carregando ? 'Atualizando…' : 'Atualizar'}
          </button>
          <button
            onClick={() => window.print()}
            className="bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 px-4 h-11 rounded-lg text-sm font-semibold"
          >
            Imprimir
          </button>
        </div>
      </div>

      {/* Cabeçalho de impressão */}
      <div className="hidden print:block mb-2">
        <h1 className="text-xl font-bold">Separa — Notas do e-commerce por produto</h1>
      </div>

      <p className="text-sm text-ink-muted print:text-black mb-1">
        <strong className="text-ink print:text-black">{dados.total_notas}</strong>{' '}
        {dados.total_notas === 1 ? 'nota livre' : 'notas livres'}
        {' · '}<strong className="text-ink print:text-black">{dados.total_pecas}</strong> {dados.total_pecas === 1 ? 'peça' : 'peças'}
        {' · '}{dados.total_produtos} {dados.total_produtos === 1 ? 'produto' : 'produtos'}
        {dados.canais.length > 0 && <> · {dados.canais.map((c) => `${c.nome} ${c.qtd}`).join(', ')}</>}
        {' · '}gerado em {fmtCompleto(dados.gerado_em)}
      </p>
      <p className="text-xs text-ink-subtle print:text-black mb-3">
        Um bloco por produto (código e tamanho), do que tem mais peças para o que tem menos: a mesma ordem da tela do conferente.
        {temAsterisco && <> Nota com * pede também outro produto e aparece no bloco de cada um.</>}
        {principal && <> Nota sem o nome do marketplace ao lado é da {principal}.</>}
        {' '}A lista vale para a hora em que foi gerada: a cada nota conferida as quantidades mudam.
      </p>

      {(dados.aguardando_etiqueta > 0 || dados.paradas > 0) && (
        <p className="mb-3 text-sm text-ink-muted print:text-black">
          Fora desta lista:
          {dados.aguardando_etiqueta > 0 && (
            <> {dados.aguardando_etiqueta === 1
              ? '1 nota esperando a etiqueta do marketplace (entra quando a etiqueta chegar)'
              : `${dados.aguardando_etiqueta} notas esperando a etiqueta do marketplace (entram quando a etiqueta chegar)`}</>
          )}
          {dados.aguardando_etiqueta > 0 && dados.paradas > 0 && ' ·'}
          {dados.paradas > 0 && (
            <> {dados.paradas === 1
              ? '1 nota parada, de marketplace que o Separa ainda não atende ou com pendência (não entra sozinha)'
              : `${dados.paradas} notas paradas, de marketplace que o Separa ainda não atende ou com pendência (não entram sozinhas)`}</>
          )}
          .
        </p>
      )}
      {dados.classes_pendentes && (
        <p className="mb-3 rounded-lg border border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 px-3 py-2 text-sm text-amber-800 dark:text-amber-300 print:hidden">
          Algum produto ainda está sem família e marca: a cópia do cadastro do Senior foi pedida. Toque em Atualizar em instantes.
        </p>
      )}
      {dados.cortado && (
        <p className="mb-3 rounded-lg border border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 px-3 py-2 text-sm text-amber-800 dark:text-amber-300 print:border-black print:bg-transparent print:text-black">
          Há mais notas livres do que o relatório lê de uma vez: a lista está incompleta. Avise a TI.
        </p>
      )}

      {dados.produtos.length === 0 ? (
        <p className="text-ink-subtle text-sm">Nenhuma nota do e-commerce livre agora.</p>
      ) : (
        <Tabela produtos={dados.produtos} principal={principal} totalNotas={dados.total_notas} totalPecas={dados.total_pecas} />
      )}
    </div>
  )
}

function Tabela({ produtos, principal, totalNotas, totalPecas }: {
  produtos: ProdutoRelatorioEcommerce[]; principal: string; totalNotas: number; totalPecas: number
}) {
  return (
    <div className="overflow-x-auto bg-surface-card border border-surface-border rounded-xl print:border-black print:rounded-none mb-6">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-surface-border bg-surface-elev/50 text-left text-xs text-ink-muted print:text-black">
            <th className="px-3 py-2 font-semibold">Produto</th>
            <th className="px-3 py-2 font-semibold text-right">Peças</th>
            <th className="px-3 py-2 font-semibold">Notas</th>
          </tr>
        </thead>
        <tbody>
          {produtos.map((p) => (
            <tr key={p.sku} className="border-b border-surface-border last:border-b-0 print:border-black/40 break-inside-avoid">
              <td className="px-3 py-2 align-top min-w-[190px] print:min-w-0">
                <p className="font-mono font-bold text-ink print:text-black whitespace-nowrap">{p.sku}</p>
                <p className="text-xs text-ink-muted print:text-black">{p.descricao}</p>
                <p className="text-xs text-ink-subtle print:text-black">{p.familia} · {p.marca}</p>
              </td>
              <td className="px-3 py-2 text-right align-top whitespace-nowrap tabular-nums">
                <span className="text-lg font-bold text-ink print:text-black">{p.pecas}</span>
                <p className="text-xs text-ink-subtle print:text-black">{p.qtd_notas} {p.qtd_notas === 1 ? 'nota' : 'notas'}</p>
              </td>
              <td className="px-3 py-2 align-top min-w-[200px] print:min-w-0">
                <div className="flex flex-wrap gap-x-3 gap-y-1">
                  {p.notas.map((n) => (
                    <span
                      key={n.id}
                      className="whitespace-nowrap tabular-nums text-ink print:text-black"
                      title={[n.canal_label, n.pedido_marketplace && `pedido ${n.pedido_marketplace}`, n.sequencia && `sequência ${n.sequencia}`].filter(Boolean).join(' · ')}
                    >
                      <span className="font-semibold">{n.numero_externo}</span>
                      {n.outros_produtos > 0 && <span className="font-bold">*</span>}
                      {n.qtd > 1 && <span className="ml-1 font-bold">×{n.qtd}</span>}
                      {principal && n.canal_label !== principal && <span className="ml-1 text-xs text-ink-subtle print:text-black">({n.canal_label})</span>}
                    </span>
                  ))}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="bg-surface-elev/50 font-bold text-ink print:text-black">
            <td className="px-3 py-2">{produtos.length} {produtos.length === 1 ? 'produto' : 'produtos'}</td>
            <td className="px-3 py-2 text-right tabular-nums">{totalPecas}</td>
            <td className="px-3 py-2">{totalNotas} {totalNotas === 1 ? 'nota' : 'notas'}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  )
}
