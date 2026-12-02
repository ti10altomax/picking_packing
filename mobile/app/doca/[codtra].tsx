import { useCallback, useRef, useState } from 'react'
import { View, Text, Pressable, ScrollView, TextInput, ActivityIndicator } from 'react-native'
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context'
import { useLocalSearchParams, useRouter, useFocusEffect } from 'expo-router'
import { useToast } from '@/components/Toast'
import { useDialog } from '@/components/Dialog'
import { OcupacaoDoca, m3 } from '@/components/OcupacaoDoca'
import { docaApi, type DocaDetalhe, type DocaNota, type Veiculo } from '@/lib/api'

/**
 * Doca de uma transportadora no coletor (2026-12-02): o caminhão (placa + medidas do baú, lembradas
 * pela placa), o gráfico de ocupação e as notas com as caixas que chegaram e as que faltam.
 * O 3D fica só no web.
 */

function rotuloNota(n: { tipo: string; numero_externo: string; nf_numero?: string }) {
  return n.tipo === 'nota_fiscal' ? `NF ${n.numero_externo}` : `Pedido ${n.numero_externo}${n.nf_numero ? ` · NF ${n.nf_numero}` : ''}`
}

const INPUT = 'h-11 px-3 rounded-lg bg-surface-elev border border-surface-border text-ink'

// atalhos de tamanho (mesmos do web, frontend/lib/arrumacao.ts): medidas típicas, conferir antes de gravar
const TAMANHOS_CAMINHAO = [
  { nome: 'VUC', c: 320, l: 180, a: 190, peso: 1500 },
  { nome: 'Toco', c: 650, l: 240, a: 250, peso: 6000 },
  { nome: 'Truck', c: 850, l: 245, a: 260, peso: 12000 },
  { nome: 'Carreta', c: 1450, l: 250, a: 270, peso: 25000 },
]

export default function DocaTransportadora() {
  const { codtra } = useLocalSearchParams<{ codtra: string }>()
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const toast = useToast()
  const dialog = useDialog()
  const [dados, setDados] = useState<DocaDetalhe | null>(null)
  const [aberta, setAberta] = useState<number | null>(null)
  const [veiculo, setVeiculo] = useState<Veiculo | null>(null)

  const carregar = useCallback(async () => {
    try {
      setDados(await docaApi.transportadora(decodeURIComponent(codtra ?? '_')))
    } catch {
      toast.erro('Não deu para carregar a transportadora')
    }
  }, [codtra, toast])

  useFocusEffect(useCallback(() => {
    carregar()
    const t = setInterval(carregar, 30_000)
    return () => clearInterval(t)
  }, [carregar]))

  async function tirarVolume(id: number) {
    try {
      await docaApi.tirarVolume(id)
      carregar()
    } catch {
      toast.erro('Não deu para tirar a caixa da doca')
    }
  }

  async function tirarNota(n: DocaNota) {
    const ok = await dialog.confirm({ variant: 'warning', title: `Tirar ${rotuloNota(n)} da doca?`, message: 'Todas as caixas desta nota voltam a contar como na separação.', confirmText: 'Tirar' })
    if (!ok) return
    try {
      await docaApi.tirarNota(n.pedido_id)
      carregar()
    } catch {
      toast.erro('Não deu para tirar a nota da doca')
    }
  }

  if (!dados) {
    return <SafeAreaView className="flex-1 bg-surface-bg items-center justify-center"><ActivityIndicator /></SafeAreaView>
  }
  const t = dados.totais

  return (
    <SafeAreaView edges={['top']} className="flex-1 bg-surface-bg">
      <View className="flex-row items-center px-2 pt-2 pb-1">
        <Pressable onPress={() => router.back()} className="w-11 h-11 items-center justify-center"><Text className="text-ink text-2xl">←</Text></Pressable>
        <View className="flex-1">
          <Text className="font-bold text-ink text-base" numberOfLines={1}>{dados.transportadora || 'Sem transportadora'}</Text>
          <Text className="text-xs text-ink-subtle">{t.notas} nota(s) · {t.volumes_na_doca} de {t.volumes} caixa(s) na doca</Text>
        </View>
      </View>

      <ScrollView contentContainerStyle={{ paddingHorizontal: 12, paddingBottom: Math.max(insets.bottom, 12) + 24, gap: 8 }} keyboardShouldPersistTaps="handled">
        <Caminhao veiculo={veiculo} onVeiculo={setVeiculo} />
        <OcupacaoDoca totais={t} veiculo={veiculo} />

        <Text className="text-xs font-semibold text-ink-subtle uppercase mt-2">Notas ({dados.notas.length})</Text>
        {dados.notas.length === 0 ? <Text className="text-ink-subtle text-center mt-4">Nenhuma nota conferida desta transportadora.</Text> : null}
        {dados.notas.map((n) => {
          const exp = aberta === n.pedido_id
          const cor = n.completa ? 'bg-emerald-500/15 text-emerald-300' : n.na_doca ? 'bg-amber-500/15 text-amber-300' : 'bg-zinc-500/20 text-zinc-300'
          return (
            <View key={n.pedido_id} className="bg-surface-card border border-surface-border rounded-xl">
              <Pressable onPress={() => setAberta(exp ? null : n.pedido_id)} className="px-3 py-2.5">
                <View className="flex-row items-center gap-2">
                  <Text className="flex-1 font-semibold text-ink" numberOfLines={1}>{rotuloNota(n)}</Text>
                  <Text className="text-sm text-ink tabular-nums">{n.na_doca}/{n.total}</Text>
                  <Text className={`text-xs px-2 py-0.5 rounded-full ${cor}`}>{n.completa ? 'completa' : n.na_doca ? `faltam ${n.faltam.length}` : 'na separação'}</Text>
                </View>
                <Text className="text-xs text-ink-subtle" numberOfLines={1}>{n.cliente || '—'}</Text>
                <View className="flex-row flex-wrap gap-1 mt-1.5">
                  {n.volumes.map((v) => (
                    <View key={v.id} className={`w-7 h-7 rounded items-center justify-center ${v.na_doca ? 'bg-emerald-500' : 'bg-surface-elev border border-surface-border'}`}>
                      <Text className={`text-xs ${v.na_doca ? 'text-white font-bold' : 'text-ink-muted'}`}>{v.numero}</Text>
                    </View>
                  ))}
                </View>
              </Pressable>
              {exp ? (
                <View className="border-t border-surface-border px-3 py-2 gap-1">
                  {n.volumes.map((v) => (
                    <View key={v.id} className="flex-row items-center gap-2">
                      <Text className="flex-1 text-xs text-ink-muted">
                        Volume {v.numero} · {v.embalagem}{v.medidas ? ` ${v.medidas.comprimento}×${v.medidas.largura}×${v.medidas.altura}` : ' · sem medida'} · {v.na_doca ? `na doca${v.lido_por ? ` (${v.lido_por})` : ''}` : 'na separação'}
                      </Text>
                      {v.na_doca ? <Pressable onPress={() => tirarVolume(v.id)} className="px-2 h-8 justify-center"><Text className="text-xs text-red-400">tirar</Text></Pressable> : null}
                    </View>
                  ))}
                  {n.na_doca > 0 ? (
                    <Pressable onPress={() => tirarNota(n)} className="mt-1 h-10 rounded-lg border border-red-500/40 items-center justify-center">
                      <Text className="text-sm text-red-400">Tirar a nota inteira da doca</Text>
                    </Pressable>
                  ) : null}
                </View>
              ) : null}
            </View>
          )
        })}
      </ScrollView>
    </SafeAreaView>
  )
}

/** Placa + medidas internas do baú (cm). Placa já informada traz as medidas; nova pede e grava. */
function Caminhao({ veiculo, onVeiculo }: { veiculo: Veiculo | null; onVeiculo: (v: Veiculo | null) => void }) {
  const toast = useToast()
  const [placa, setPlaca] = useState(veiculo?.placa ?? '')
  const [editando, setEditando] = useState(false)
  const [form, setForm] = useState({ c: '', l: '', a: '', peso: '' })
  const [salvando, setSalvando] = useState(false)
  const buscada = useRef('')

  async function buscar() {
    const limpa = placa.toUpperCase().replace(/[^A-Z0-9]/g, '')
    if (limpa === buscada.current) return
    buscada.current = limpa
    if (limpa.length < 5) { onVeiculo(null); setEditando(false); return }
    try {
      const v = await docaApi.veiculo(limpa)
      onVeiculo(v); setEditando(false)
    } catch {
      onVeiculo(null); setForm({ c: '', l: '', a: '', peso: '' }); setEditando(true)
    }
  }

  async function salvar() {
    setSalvando(true)
    try {
      const v = await docaApi.salvarVeiculo(placa, {
        comprimento_cm: Number(form.c), largura_cm: Number(form.l), altura_cm: Number(form.a),
        peso_max_kg: form.peso ? Number(form.peso) : null,
      })
      onVeiculo(v); setEditando(false); setPlaca(v.placa); buscada.current = v.placa
      toast.ok(`Medidas do ${v.placa} gravadas`)
    } catch (e: unknown) {
      toast.erro('Não deu para gravar', { detalhe: (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro })
    } finally {
      setSalvando(false)
    }
  }

  const num = (k: keyof typeof form, rotulo: string) => (
    <View className="flex-1">
      <Text className="text-[11px] text-ink-subtle mb-0.5">{rotulo}</Text>
      <TextInput value={form[k]} onChangeText={(v) => setForm((f) => ({ ...f, [k]: v.replace(/\D/g, '') }))} keyboardType="number-pad" className={INPUT} />
    </View>
  )

  return (
    <View className="bg-surface-card border border-surface-border rounded-xl p-3">
      <Text className="font-semibold text-ink mb-2">Caminhão</Text>
      <View className="flex-row gap-2 items-center">
        <TextInput
          value={placa} onChangeText={(v) => setPlaca(v.toUpperCase())} onSubmitEditing={buscar} onBlur={buscar}
          placeholder="Placa" placeholderTextColor="#71717a" autoCapitalize="characters" autoCorrect={false}
          className={`${INPUT} w-32 font-mono`}
        />
        {veiculo && !editando ? (
          <View className="flex-1">
            <Text className="text-sm text-ink">Baú {veiculo.comprimento_cm}×{veiculo.largura_cm}×{veiculo.altura_cm} cm · {m3(veiculo.m3)} m³</Text>
            <Pressable onPress={() => { setForm({ c: String(veiculo.comprimento_cm), l: String(veiculo.largura_cm), a: String(veiculo.altura_cm), peso: veiculo.peso_max_kg ? String(veiculo.peso_max_kg) : '' }); setEditando(true) }}>
              <Text className="text-xs text-blue-400">corrigir medidas</Text>
            </Pressable>
          </View>
        ) : !editando ? <Text className="flex-1 text-xs text-ink-subtle">Placa nova pede as medidas do baú.</Text> : null}
      </View>
      {editando ? (
        <>
          <View className="flex-row flex-wrap gap-1.5 mt-2">
            {TAMANHOS_CAMINHAO.map((t) => (
              <Pressable key={t.nome} onPress={() => setForm({ c: String(t.c), l: String(t.l), a: String(t.a), peso: String(t.peso) })}
                className="px-2.5 h-9 rounded-lg border border-surface-border justify-center active:bg-surface-elev">
                <Text className="text-xs text-ink">{t.nome} <Text className="text-ink-subtle">{t.c}×{t.l}×{t.a}</Text></Text>
              </Pressable>
            ))}
          </View>
          <Text className="text-[11px] text-ink-subtle mt-1">Atalhos com medidas típicas — confira no caminhão antes de gravar.</Text>
          <View className="flex-row gap-2 mt-2">
            {num('c', 'Compr. (cm)')}
            {num('l', 'Largura (cm)')}
            {num('a', 'Altura (cm)')}
            {num('peso', 'Peso máx. kg')}
          </View>
          <Pressable
            onPress={salvar}
            disabled={salvando || !form.c || !form.l || !form.a}
            className={`mt-2 h-12 rounded-xl items-center justify-center ${form.c && form.l && form.a && !salvando ? 'bg-blue-500 active:bg-blue-400' : 'bg-surface-elev'}`}
          >
            <Text className={`font-bold ${form.c && form.l && form.a && !salvando ? 'text-white' : 'text-ink-subtle'}`}>{salvando ? 'Gravando…' : 'Gravar medidas'}</Text>
          </Pressable>
        </>
      ) : null}
    </View>
  )
}
