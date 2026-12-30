'use client'

/**
 * Notas do e-commerce para o conferente escolher na tela (2026-12-30).
 *
 * Na empresa do e-commerce o conferente não tem a nota na mão: filtra por marketplace →
 * família → marca (ex.: Shopee → Cueca → Reebok) e toca na nota. O servidor manda as notas
 * livres de todas as sequências já na ordem de trabalho (um tipo só de mercadoria primeiro,
 * depois as misturadas) e a contagem de cada botão — `GET /api/conferencia/marketplace/`.
 * O filtro fica guardado no navegador (`localStorage`): ao voltar de uma conferência a lista
 * continua no mesmo filtro.
 */
export type FiltroMarketplace = { canal: string; familia: string; marca: string }
export const FILTRO_VAZIO: FiltroMarketplace = { canal: '', familia: '', marca: '' }
// 'carregando' = o filtro mudou e a resposta ainda não chegou; 'erro' = não chegou. Nos dois a
// lista do filtro ANTERIOR não é mostrada — os botões já dizem o filtro novo.
export type EstadoMarketplace = 'ok' | 'carregando' | 'erro'
const CHAVE = 'conferente_filtro_marketplace'

export function lerFiltroGuardado(): FiltroMarketplace {
  try {
    const bruto = JSON.parse(localStorage.getItem(CHAVE) || 'null')
    if (bruto && typeof bruto === 'object') {
      return { canal: String(bruto.canal || ''), familia: String(bruto.familia || ''), marca: String(bruto.marca || '') }
    }
  } catch { /* localStorage indisponível ou valor estragado: começa sem filtro */ }
  return FILTRO_VAZIO
}

export function guardarFiltro(f: FiltroMarketplace) {
  try { localStorage.setItem(CHAVE, JSON.stringify(f)) } catch { /* sem localStorage: vale só nesta visita */ }
}

type Opcao = { codigo: string; nome: string; qtd: number }
export type NotaMarketplace = {
  id: number
  numero_externo: string
  cliente: string
  canal: string
  canal_label: string
  pedido_marketplace: string
  sequencia: { id: number; numero: number; descricao?: string }
  qtd_itens: number
  qtd_pecas: number
  mista: boolean
  familia: string
  marca: string
  itens: { sku: string; descricao: string; qtd: number; familia: string; marca: string }[]
  itens_a_mais: number
}
export type RespostaMarketplace = {
  ativo: boolean
  total?: number
  encontradas?: number
  filtros?: { canais: Opcao[]; familias: Opcao[]; marcas: Opcao[] }
  notas?: NotaMarketplace[]
  classes_pendentes?: boolean
}

function Fileira({ titulo, opcoes, escolhido, onEscolher }: {
  titulo: string; opcoes: Opcao[]; escolhido: string; onEscolher: (codigo: string) => void
}) {
  if (!opcoes.length) return null
  return (
    <div className="flex items-center gap-2 mb-2">
      <span className="text-[11px] font-semibold uppercase tracking-wide text-ink-subtle w-[78px] shrink-0">{titulo}</span>
      <div className="flex gap-1.5 overflow-x-auto pb-1 sm:flex-wrap sm:overflow-visible sm:pb-0">
        {opcoes.map((o) => {
          const marcado = escolhido === o.codigo
          return (
            <button
              key={o.codigo}
              type="button"
              // não tira o foco da barra de bipagem
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => onEscolher(marcado ? '' : o.codigo)}
              aria-pressed={marcado}
              className={`shrink-0 min-h-[44px] px-3 rounded-lg border-2 text-sm font-semibold whitespace-nowrap transition-colors ${
                marcado
                  ? 'border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300'
                  : 'border-surface-border text-ink-muted hover:bg-surface-elev'
              }`}
            >
              {o.nome} <span className={`text-xs font-medium ${marcado ? '' : 'text-ink-subtle'}`}>{o.qtd}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

export function NotasMarketplace({ dados, filtro, estado, onFiltro, onPegar, onTentar, pegando }: {
  dados: RespostaMarketplace
  filtro: FiltroMarketplace
  estado: EstadoMarketplace
  onFiltro: (f: FiltroMarketplace) => void
  onPegar: (n: NotaMarketplace) => void
  onTentar: () => void
  pegando: boolean
}) {
  const pronto = estado === 'ok'
  const notas = pronto ? dados.notas ?? [] : []
  const encontradas = dados.encontradas ?? notas.length
  const total = dados.total ?? 0
  const filtrando = !!(filtro.canal || filtro.familia || filtro.marca)

  return (
    <div className="pt-3">
      <div className="flex items-center justify-between gap-2 mb-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
          Notas do e-commerce · {!pronto ? '…' : filtrando ? `${encontradas} de ${total}` : total} · toque para pegar
        </p>
        {filtrando && (
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => onFiltro(FILTRO_VAZIO)}
            className="min-h-[36px] px-2 text-xs font-semibold text-blue-600 dark:text-blue-300 hover:underline"
          >
            Limpar filtro
          </button>
        )}
      </div>

      {/* escolher em cima limpa o de baixo: as opções de baixo dependem da de cima */}
      <Fileira titulo="Marketplace" opcoes={dados.filtros?.canais ?? []} escolhido={filtro.canal}
        onEscolher={(c) => onFiltro({ canal: c, familia: '', marca: '' })} />
      <Fileira titulo="Família" opcoes={dados.filtros?.familias ?? []} escolhido={filtro.familia}
        onEscolher={(c) => onFiltro({ ...filtro, familia: c, marca: '' })} />
      <Fileira titulo="Marca" opcoes={dados.filtros?.marcas ?? []} escolhido={filtro.marca}
        onEscolher={(c) => onFiltro({ ...filtro, marca: c })} />

      {estado === 'carregando' && <p className="text-sm text-ink-subtle py-6 text-center">Carregando as notas…</p>}
      {estado === 'erro' && (
        <div className="py-6 text-center">
          <p className="text-sm text-ink">Não foi possível carregar as notas deste filtro.</p>
          <button
            type="button"
            onClick={onTentar}
            className="min-h-[44px] px-3 text-sm font-semibold text-blue-600 dark:text-blue-300 hover:underline"
          >
            Tentar de novo
          </button>
        </div>
      )}
      {pronto && notas.length === 0 && (
        <p className="text-sm text-ink-subtle py-6 text-center">
          {total === 0
            ? 'Nenhuma nota do e-commerce liberada agora. Elas aparecem aqui quando a etiqueta do marketplace é baixada.'
            : 'Nenhuma nota livre neste filtro.'}
        </p>
      )}
      {pronto && encontradas > notas.length && (
        <p className="text-xs text-ink-subtle mb-2">Mostrando as {notas.length} primeiras de {encontradas}.</p>
      )}

      <div className="space-y-2">
        {notas.map((n) => (
          <button
            key={`m-${n.id}`}
            type="button"
            onClick={() => onPegar(n)}
            disabled={pegando}
            className="w-full bg-surface-card border border-dashed border-surface-border rounded-xl p-3 text-left hover:border-amber-400 dark:hover:border-amber-500/60 disabled:opacity-50 transition-all"
          >
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-semibold text-ink">{n.numero_externo}</span>
              <span className="text-[11px] px-2 py-0.5 rounded-full font-semibold bg-indigo-100 text-indigo-800 dark:bg-indigo-500/15 dark:text-indigo-300">
                {n.canal_label}
              </span>
              {n.mista && (
                <span
                  className="text-[11px] px-2 py-0.5 rounded-full font-semibold bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300"
                  title="Esta nota tem mais de um tipo de mercadoria (família ou marca diferentes)"
                >
                  MISTURADA
                </span>
              )}
              <span className="text-xs text-ink-subtle">
                {n.qtd_pecas} {n.qtd_pecas === 1 ? 'peça' : 'peças'} · seq. {n.sequencia.numero}
              </span>
            </div>
            {n.itens.map((i, k) => (
              <div key={k} className="mt-1.5 min-w-0">
                <p className="text-sm font-bold text-ink font-mono">
                  {i.sku} <span className="font-sans font-semibold text-ink-muted">× {i.qtd}</span>
                </p>
                <p className="text-xs text-ink-muted truncate">{i.descricao}</p>
              </div>
            ))}
            {n.itens_a_mais > 0 && (
              <p className="text-xs text-ink-subtle mt-1">
                + {n.itens_a_mais} {n.itens_a_mais === 1 ? 'outro produto' : 'outros produtos'}
              </p>
            )}
          </button>
        ))}
      </div>
      {pronto && dados.classes_pendentes && (
        <p className="text-xs text-ink-subtle mt-2">Algum produto ainda está sem família e marca; aparece em instantes.</p>
      )}
    </div>
  )
}
