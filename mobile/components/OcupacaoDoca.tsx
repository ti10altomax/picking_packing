import { View, Text } from 'react-native'
import type { DocaTotais, Veiculo } from '@/lib/api'

/**
 * Medidor de ocupação do caminhão na doca (2026-12-02) — mesma conta do web
 * (`frontend/components/doca/Ocupacao.tsx`): m³ na doca (verde) + ainda na separação (cinza)
 * contra o m³ do baú. O 3D fica só no web.
 */

export function m3(v: number) {
  const casas = Math.abs(v) < 10 ? 2 : 1
  return v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas })
}

export function OcupacaoDoca({ totais, veiculo }: { totais: DocaTotais; veiculo: Veiculo | null }) {
  const cap = veiculo?.m3 ?? 0
  const doca = totais.m3_na_doca
  const separacao = Math.max(totais.m3 - doca, 0)
  const escala = Math.max(cap, totais.m3, 0.001)
  const pct = (v: number) => `${Math.min((v / escala) * 100, 100)}%` as const
  const passou = cap > 0 && totais.m3 > cap
  return (
    <View className="bg-surface-card border border-surface-border rounded-xl p-3">
      <Text className="font-semibold text-ink">Ocupação do caminhão</Text>
      <Text className="text-sm text-ink-muted mt-0.5">
        {cap > 0
          ? `Na doca ${m3(doca)} m³ de ${m3(cap)} m³ — ${Math.round((doca / cap) * 100)}% · com tudo ${Math.round((totais.m3 / cap) * 100)}%`
          : `Na doca ${m3(doca)} m³ · informe o caminhão para ver a porcentagem`}
      </Text>
      <View className="h-6 rounded-md bg-surface-elev overflow-hidden mt-2 flex-row">
        <View className="h-full bg-emerald-500" style={{ width: pct(doca) }} />
        <View className="h-full bg-zinc-500" style={{ width: pct(separacao) }} />
        {cap > 0 ? <View className="absolute top-0 bottom-0 w-0.5 bg-ink" style={{ left: pct(cap) }} /> : null}
      </View>
      <Text className="text-xs text-ink-subtle mt-1.5">
        verde: na doca ({totais.volumes_na_doca} cx.) · cinza: na separação ({totais.volumes - totais.volumes_na_doca} cx.){cap > 0 ? ' · traço: baú' : ''}
      </Text>
      {passou ? <Text className="text-sm font-semibold text-red-400 mt-1">Não cabe num caminhão só: faltam {m3(totais.m3 - cap)} m³.</Text> : null}
      {totais.sem_medida > 0 ? (
        <Text className="text-xs text-amber-300 mt-1">⚠ {totais.sem_medida} caixa(s) sem medida — volume sem embalagem do Senior. Não entram na conta.</Text>
      ) : null}
    </View>
  )
}
