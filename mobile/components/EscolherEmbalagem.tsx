import { View, Text, Pressable } from 'react-native'
import { medidasEmbalagem, type Embalagem } from '@/lib/embalagem'

/**
 * Lista de embalagens para abrir um volume (2026-12-01) — paridade com
 * `frontend/components/pedidos/EscolherEmbalagem.tsx`. A sugerida (embalagem do produto no
 * Senior) vem primeiro, marcada e com o selo "do produto"; o conferente confirma ou troca.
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
      <Pressable onPress={onRecarregar} className="py-3">
        <Text className="text-sm text-red-400">Não foi possível carregar as embalagens — toque para tentar de novo.</Text>
      </Pressable>
    ) : (
      <Text className="text-sm text-ink-muted py-3">Carregando embalagens…</Text>
    )
  }
  const ordenadas = sugerida
    ? [...embalagens].sort((a, b) => Number(b.codigo === sugerida) - Number(a.codigo === sugerida))
    : embalagens
  return (
    <View className="flex-row flex-wrap" style={{ gap: 8 }}>
      {ordenadas.map((e) => {
        const marcada = valor === e.codigo
        return (
          <Pressable
            key={e.codigo}
            onPress={() => onEscolher(e.codigo)}
            style={{ width: '48%' }}
            className={`min-h-[56px] rounded-xl border-2 px-3 py-2 justify-center ${
              marcada ? 'border-blue-500 bg-blue-500/15' : 'border-surface-border bg-surface-card'
            }`}
          >
            <Text className={`text-sm font-semibold ${marcada ? 'text-blue-300' : 'text-ink'}`} numberOfLines={2}>
              {e.descricao}
            </Text>
            <Text className="text-[11px] text-ink-muted" numberOfLines={1}>
              {medidasEmbalagem(e) || (e.tipo === 'fardo' ? 'fardo' : 'caixa')}
              {e.codigo === sugerida ? <Text className="font-semibold text-emerald-400"> · do produto</Text> : null}
            </Text>
          </Pressable>
        )
      })}
    </View>
  )
}
