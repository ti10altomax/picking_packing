import { useCallback, useState } from 'react'
import { View, Text, Pressable, ScrollView, TextInput, Modal, ActivityIndicator, RefreshControl } from 'react-native'
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context'
import { useRouter, useFocusEffect } from 'expo-router'
import { Header } from '@/components/Header'
import { SupervisorNav } from '@/components/SupervisorNav'
import { useToast } from '@/components/Toast'
import { useAuthStore } from '@/stores/authStore'
import { embarquesApi, type EmbarqueSepara } from '@/lib/api'

/**
 * Embarques (2026-11-28): quem embarca abre um embarque para a transportadora e bipa a etiqueta
 * de cada volume. Esta tela lista os abertos (e os fechados dos últimos dias) e abre um novo.
 */
export default function EmbarquesLista() {
  const router = useRouter()
  const toast = useToast()
  const { user } = useAuthStore()
  const [lista, setLista] = useState<EmbarqueSepara[] | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [novo, setNovo] = useState(false)

  const carregar = useCallback(async () => {
    try {
      setLista((await embarquesApi.listar()).embarques)
    } catch {
      setLista([])
      toast.erro('Não deu para carregar os embarques')
    } finally {
      setRefreshing(false)
    }
  }, [toast])

  useFocusEffect(useCallback(() => { carregar() }, [carregar]))

  const abertos = (lista ?? []).filter((e) => e.status === 'aberto')
  const fechados = (lista ?? []).filter((e) => e.status !== 'aberto')

  return (
    <SafeAreaView edges={['top']} className="flex-1 bg-surface-bg">
      <Header title="Embarque" />
      {user?.perfil !== 'embarcador' ? <SupervisorNav /> : null}
      <ScrollView
        contentContainerStyle={{ padding: 16, paddingBottom: 40, gap: 10 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); carregar() }} />}
      >
        <Pressable onPress={() => setNovo(true)} className="h-14 rounded-xl bg-blue-500 active:bg-blue-400 items-center justify-center">
          <Text className="text-white font-bold text-base">+ Novo embarque</Text>
        </Pressable>

        {lista === null ? <ActivityIndicator className="mt-8" /> : null}
        {lista !== null && abertos.length === 0 ? (
          <Text className="text-ink-subtle text-center mt-6">Nenhum embarque aberto.</Text>
        ) : null}
        {abertos.map((e) => <Cartao key={e.id} e={e} onPress={() => router.push(`/embarque/${e.id}` as never)} />)}

        {fechados.length > 0 ? <Text className="text-xs font-semibold text-ink-subtle uppercase mt-4">Fechados (7 dias)</Text> : null}
        {fechados.map((e) => <Cartao key={e.id} e={e} onPress={() => router.push(`/embarque/${e.id}` as never)} />)}
      </ScrollView>

      <NovoEmbarque
        visivel={novo}
        onFechar={() => setNovo(false)}
        onCriado={(e) => { setNovo(false); router.push(`/embarque/${e.id}` as never) }}
      />
    </SafeAreaView>
  )
}

function Cartao({ e, onPress }: { e: EmbarqueSepara; onPress: () => void }) {
  const aberto = e.status === 'aberto'
  return (
    <Pressable onPress={onPress} className="bg-surface-card border border-surface-border rounded-xl p-4 active:bg-surface-elev">
      <View className="flex-row items-center gap-2">
        <Text className="font-bold text-ink text-base">Embarque {e.numero}</Text>
        <Text className={`text-xs px-2 py-0.5 rounded-full ${aberto ? 'bg-blue-500/15 text-blue-300' : 'bg-emerald-500/15 text-emerald-300'}`}>
          {e.status_label}
        </Text>
      </View>
      <Text className="text-ink mt-1" numberOfLines={1}>{e.transportadora || e.codtra}</Text>
      <Text className="text-xs text-ink-subtle mt-0.5">
        {e.notas ?? 0} nota(s) · {e.volumes_lidos ?? 0} volume(s){e.placa ? ` · ${e.placa}` : ''}
      </Text>
    </Pressable>
  )
}

function NovoEmbarque({ visivel, onFechar, onCriado }: {
  visivel: boolean; onFechar: () => void; onCriado: (e: EmbarqueSepara) => void
}) {
  const insets = useSafeAreaInsets()
  const toast = useToast()
  const [opcoes, setOpcoes] = useState<{ codtra: string; transportadora: string; notas: number }[] | null>(null)
  const [escolhida, setEscolhida] = useState<{ codtra: string; transportadora: string } | null>(null)
  const [placa, setPlaca] = useState('')
  const [motorista, setMotorista] = useState('')
  const [salvando, setSalvando] = useState(false)

  async function carregarOpcoes() {
    try {
      setOpcoes((await embarquesApi.transportadoras()).transportadoras)
    } catch {
      setOpcoes([])
    }
  }

  async function criar() {
    if (!escolhida) return
    setSalvando(true)
    try {
      const e = await embarquesApi.criar({ ...escolhida, placa, motorista })
      setEscolhida(null); setPlaca(''); setMotorista('')
      onCriado(e)
    } catch {
      toast.erro('Não deu para abrir o embarque')
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Modal visible={visivel} animationType="slide" transparent onShow={carregarOpcoes} onRequestClose={onFechar}>
      <Pressable className="flex-1 bg-black/60 justify-end" onPress={onFechar}>
        <Pressable
          className="bg-surface-card border-t border-surface-border rounded-t-2xl px-5 pt-5"
          style={{ paddingBottom: Math.max(insets.bottom, 16) + 16, maxHeight: '92%' }}
          onPress={(ev) => ev.stopPropagation()}
        >
          <Text className="font-bold text-lg text-ink mb-1">Novo embarque</Text>
          <Text className="text-sm text-ink-muted mb-3">Escolha a transportadora. Entre parênteses, quantas notas conferidas estão esperando.</Text>
          {opcoes === null ? <ActivityIndicator className="my-6" /> : (
            <ScrollView style={{ maxHeight: 300 }} contentContainerStyle={{ gap: 6 }}>
              {opcoes.length === 0 ? <Text className="text-ink-subtle">Nenhuma nota conferida esperando embarque.</Text> : null}
              {opcoes.map((o) => {
                const ativa = escolhida?.codtra === o.codtra
                return (
                  <Pressable
                    key={o.codtra}
                    onPress={() => setEscolhida({ codtra: o.codtra, transportadora: o.transportadora })}
                    className={`border rounded-xl px-3 min-h-[48px] justify-center ${ativa ? 'border-emerald-500 bg-emerald-500/10' : 'border-surface-border'}`}
                  >
                    <Text className="text-ink font-medium" numberOfLines={1}>{o.transportadora || o.codtra} <Text className="text-ink-subtle">({o.notas})</Text></Text>
                  </Pressable>
                )
              })}
            </ScrollView>
          )}
          <View className="flex-row gap-2 mt-3">
            <TextInput value={placa} onChangeText={setPlaca} placeholder="Placa" placeholderTextColor="#71717a" autoCapitalize="characters"
              className="flex-1 h-12 px-3 rounded-lg bg-surface-elev border border-surface-border text-ink" />
            <TextInput value={motorista} onChangeText={setMotorista} placeholder="Motorista" placeholderTextColor="#71717a"
              className="flex-1 h-12 px-3 rounded-lg bg-surface-elev border border-surface-border text-ink" />
          </View>
          <Pressable
            onPress={criar}
            disabled={!escolhida || salvando}
            className={`mt-4 h-14 rounded-xl items-center justify-center ${escolhida && !salvando ? 'bg-blue-500 active:bg-blue-400' : 'bg-surface-elev'}`}
          >
            <Text className={`font-bold text-base ${escolhida && !salvando ? 'text-white' : 'text-ink-subtle'}`}>
              {salvando ? 'Abrindo…' : 'Abrir embarque'}
            </Text>
          </Pressable>
        </Pressable>
      </Pressable>
    </Modal>
  )
}
