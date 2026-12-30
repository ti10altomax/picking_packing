import { View, Text, Pressable, ScrollView } from 'react-native'

/**
 * Notas do e-commerce para o conferente escolher na tela (2026-12-30).
 *
 * Na empresa do e-commerce o conferente não tem a nota na mão: filtra por marketplace →
 * família → marca (ex.: Shopee → Cueca → Reebok) e toca na nota. O servidor manda as notas
 * livres de todas as sequências já na ordem de trabalho (um tipo só de mercadoria primeiro,
 * depois as misturadas) e as contagens de cada botão — `GET /api/conferencia/marketplace/`.
 * O filtro fica guardado em quem usa este componente: ao voltar de uma conferência a lista
 * continua no mesmo filtro.
 */
export type FiltroMarketplace = { canal: string; familia: string; marca: string }
export const FILTRO_VAZIO: FiltroMarketplace = { canal: '', familia: '', marca: '' }
// 'carregando' = o filtro mudou e a resposta ainda não chegou; 'erro' = não chegou. Nos dois a
// lista do filtro ANTERIOR não é mostrada — os botões já dizem o filtro novo.
export type EstadoMarketplace = 'ok' | 'carregando' | 'erro'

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
    <View className="flex-row items-center mb-2">
      <Text className="text-[10px] font-semibold uppercase text-ink-subtle w-[84px]" numberOfLines={1}>{titulo}</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 6, paddingRight: 8 }} keyboardShouldPersistTaps="always">
        {opcoes.map((o) => {
          const marcado = escolhido === o.codigo
          return (
            <Pressable
              key={o.codigo}
              onPress={() => onEscolher(marcado ? '' : o.codigo)}
              className={`px-3 h-11 rounded-lg border-2 flex-row items-center ${
                marcado ? 'border-blue-500 bg-blue-500/15' : 'border-surface-border'
              }`}
            >
              <Text className={`text-sm font-semibold ${marcado ? 'text-blue-300' : 'text-ink-muted'}`}>{o.nome}</Text>
              <Text className={`text-xs ml-1.5 ${marcado ? 'text-blue-300' : 'text-ink-subtle'}`}>{o.qtd}</Text>
            </Pressable>
          )
        })}
      </ScrollView>
    </View>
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
    <View className="pt-3">
      <View className="flex-row items-center justify-between mb-2">
        <Text className="text-xs font-semibold uppercase tracking-wide text-ink-muted flex-1" numberOfLines={1}>
          Notas do e-commerce · {!pronto ? '…' : filtrando ? `${encontradas} de ${total}` : `${total} · toque para pegar`}
        </Text>
        {filtrando ? (
          <Pressable onPress={() => onFiltro(FILTRO_VAZIO)} hitSlop={8} className="h-8 px-2 justify-center">
            <Text className="text-xs font-semibold text-blue-300">Limpar filtro</Text>
          </Pressable>
        ) : null}
      </View>

      {/* escolher em cima limpa o de baixo: as opções de baixo dependem da de cima */}
      <Fileira titulo="Marketplace" opcoes={dados.filtros?.canais ?? []} escolhido={filtro.canal}
        onEscolher={(c) => onFiltro({ canal: c, familia: '', marca: '' })} />
      <Fileira titulo="Família" opcoes={dados.filtros?.familias ?? []} escolhido={filtro.familia}
        onEscolher={(c) => onFiltro({ ...filtro, familia: c, marca: '' })} />
      <Fileira titulo="Marca" opcoes={dados.filtros?.marcas ?? []} escolhido={filtro.marca}
        onEscolher={(c) => onFiltro({ ...filtro, marca: c })} />

      {estado === 'carregando' ? (
        <Text className="text-sm text-ink-subtle py-4 text-center">Carregando as notas…</Text>
      ) : null}
      {estado === 'erro' ? (
        <Pressable onPress={onTentar} className="py-4 items-center">
          <Text className="text-sm text-ink text-center">Não foi possível carregar as notas deste filtro.</Text>
          <Text className="text-sm font-semibold text-blue-300 mt-1">Tentar de novo</Text>
        </Pressable>
      ) : null}
      {pronto && notas.length === 0 ? (
        <Text className="text-sm text-ink-subtle py-4 text-center">
          {total === 0
            ? 'Nenhuma nota do e-commerce liberada agora. Elas aparecem aqui quando a etiqueta do marketplace é baixada.'
            : 'Nenhuma nota livre neste filtro.'}
        </Text>
      ) : null}
      {pronto && encontradas > notas.length ? (
        <Text className="text-xs text-ink-subtle mb-2">Mostrando as {notas.length} primeiras de {encontradas}.</Text>
      ) : null}

      {notas.map((n) => (
        <Pressable
          key={`m-${n.id}`}
          onPress={() => onPegar(n)}
          disabled={pegando}
          className="bg-surface-card border border-dashed border-surface-border rounded-xl p-3 mb-2 active:border-amber-400"
        >
          <View className="flex-row items-center gap-2 flex-wrap">
            <Text className="font-semibold text-ink">{n.numero_externo}</Text>
            <View className="px-2 py-0.5 rounded-full bg-indigo-500/15">
              <Text className="text-[11px] font-semibold text-indigo-300">{n.canal_label}</Text>
            </View>
            {n.mista ? (
              <View className="px-2 py-0.5 rounded-full bg-amber-500/15">
                <Text className="text-[11px] font-semibold text-amber-300">MISTURADA</Text>
              </View>
            ) : null}
            <Text className="text-xs text-ink-subtle">
              {n.qtd_pecas} {n.qtd_pecas === 1 ? 'peça' : 'peças'} · seq. {n.sequencia.numero}
            </Text>
          </View>
          {n.itens.map((i, k) => (
            <View key={k} className="mt-1.5">
              <Text className="text-sm font-bold text-ink">{i.sku} <Text className="font-semibold text-ink-muted">× {i.qtd}</Text></Text>
              <Text className="text-xs text-ink-muted" numberOfLines={1}>{i.descricao}</Text>
            </View>
          ))}
          {n.itens_a_mais > 0 ? (
            <Text className="text-xs text-ink-subtle mt-1">+ {n.itens_a_mais} {n.itens_a_mais === 1 ? 'outro produto' : 'outros produtos'}</Text>
          ) : null}
        </Pressable>
      ))}
      {pronto && dados.classes_pendentes ? (
        <Text className="text-xs text-ink-subtle mb-2">Algum produto ainda está sem família e marca; aparece em instantes.</Text>
      ) : null}
    </View>
  )
}
