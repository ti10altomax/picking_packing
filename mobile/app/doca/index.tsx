import { useCallback, useRef, useState } from 'react'
import { View, Text, Pressable, ScrollView, TextInput, ActivityIndicator, Vibration, RefreshControl } from 'react-native'
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context'
import { useRouter, useFocusEffect } from 'expo-router'
import { Header } from '@/components/Header'
import { SupervisorNav } from '@/components/SupervisorNav'
import { useToast } from '@/components/Toast'
import { useDialog } from '@/components/Dialog'
import { CameraScanner } from '@/components/CameraScanner'
import { m3 } from '@/components/OcupacaoDoca'
import { codtraUrl, docaApi, type DocaTotais, type DocaTransportadora } from '@/lib/api'

/**
 * Doca (2026-12-02): quem leva a mercadoria da separação para a frente bipa o QR da etiqueta de
 * cada caixa. A tela mostra, por transportadora, quantas caixas já chegaram e os m³. A barra fica
 * sempre focada (o DataWedge digita o código + Enter). No embarque bipa-se de novo.
 */

type Ultimo = { ok: boolean; titulo: string; detalhe?: string; avisos?: string[]; notaInteira?: { codigo: string; rotulo: string } }

function rotuloNota(n: { tipo: string; numero_externo: string; nf_numero?: string }) {
  return n.tipo === 'nota_fiscal' ? `NF ${n.numero_externo}` : `Pedido ${n.numero_externo}${n.nf_numero ? ` · NF ${n.nf_numero}` : ''}`
}

export default function DocaTela() {
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const toast = useToast()
  const dialog = useDialog()
  const [lista, setLista] = useState<DocaTransportadora[] | null>(null)
  const [totais, setTotais] = useState<DocaTotais | null>(null)
  const [ultimo, setUltimo] = useState<Ultimo | null>(null)
  const [scan, setScan] = useState('')
  const [teclado, setTeclado] = useState(false)
  const [camera, setCamera] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const scanRef = useRef<TextInput>(null)
  const fila = useRef<Promise<void>>(Promise.resolve())
  const modal = useRef(false)
  // esta tela fica montada embaixo do detalhe da transportadora: só devolve o foco à barra com ela
  // em foco, senão roubaria o cursor da placa e das medidas do caminhão
  const focada = useRef(false)

  const carregar = useCallback(async () => {
    try {
      const r = await docaApi.painel()
      setLista(r.transportadoras)
      setTotais(r.totais)
    } catch {
      setLista((l) => l ?? [])
      toast.erro('Não deu para carregar a doca')
    } finally {
      setRefreshing(false)
    }
  }, [toast])

  // polling só com a tela em foco (regra do app desde 0.15.16)
  useFocusEffect(useCallback(() => {
    focada.current = true
    carregar()
    const foco = setTimeout(() => scanRef.current?.focus(), 300)
    const t = setInterval(carregar, 30_000)
    return () => { focada.current = false; clearTimeout(foco); clearInterval(t) }
  }, [carregar]))

  function bipar(codigo: string, notaInteira = false) {
    const cod = codigo.trim()
    if (!cod) return
    fila.current = fila.current.then(async () => {
      try {
        const r = await docaApi.bipar(cod, notaInteira)
        const n = r.nota
        setUltimo({
          ok: true,
          titulo: `${rotuloNota(n)}${r.volume_numero ? ` · volume ${r.volume_numero}/${n.total}` : ` · ${r.marcados ?? 0} caixa(s)`}`,
          detalhe: `${n.transportadora || 'sem transportadora'} — ${n.na_doca} de ${n.total} na doca${n.faltam.length ? ` · faltam ${n.faltam.join(', ')}` : ' · completa'}`,
          avisos: r.avisos,
        })
        Vibration.vibrate(r.avisos.length ? [0, 60, 80, 60] : 40)
        carregar()
      } catch (e: unknown) {
        const d = (e as { response?: { data?: { erro?: string; codigo?: string; documento?: { numero_externo: string; tipo: string } } } })?.response?.data
        setUltimo({
          ok: false,
          titulo: d?.documento ? rotuloNota(d.documento) : 'Leitura recusada',
          detalhe: d?.erro ?? 'Sem resposta do servidor. Bipe de novo.',
          notaInteira: d?.codigo === 'sem_qr' && d.documento ? { codigo: cod, rotulo: rotuloNota(d.documento) } : undefined,
        })
        Vibration.vibrate([0, 250, 100, 250])
      }
    })
  }

  async function marcarNotaInteira(n: { codigo: string; rotulo: string }) {
    modal.current = true
    const ok = await dialog.confirm({
      variant: 'warning',
      title: `Marcar todas as caixas de ${n.rotulo} na doca?`,
      message: 'Use só para etiqueta antiga (sem o QR do volume) e quando você viu todas as caixas aqui.',
      confirmText: 'Marcar todas',
    })
    modal.current = false
    setTimeout(() => scanRef.current?.focus(), 150)
    if (ok) bipar(n.codigo, true)
  }

  return (
    <SafeAreaView edges={['top']} className="flex-1 bg-surface-bg">
      <Header title="Doca" />
      <SupervisorNav />

      <View className="mx-3 mt-2 mb-2 rounded-xl border-2 border-zinc-700 bg-zinc-900 h-14 flex-row items-center pl-3 pr-1">
        <Text className="text-lg mr-2 text-zinc-400">⌥</Text>
        <TextInput
          ref={scanRef}
          value={scan}
          onChangeText={setScan}
          onSubmitEditing={() => { const c = scan; setScan(''); setTeclado(false); bipar(c) }}
          submitBehavior="submit"
          showSoftInputOnFocus={teclado}
          keyboardType="number-pad"
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
          importantForAutofill="no"
          placeholder={teclado ? 'Código da etiqueta…' : 'Bipe o QR da caixa'}
          placeholderTextColor="#71717a"
          onBlur={() => { if (!teclado && !camera && !modal.current) setTimeout(() => { if (focada.current) scanRef.current?.focus() }, 80) }}
          className="flex-1 h-14 text-base font-mono text-white"
        />
        <Pressable
          onPress={() => { setTeclado(true); setTimeout(() => { scanRef.current?.blur(); setTimeout(() => scanRef.current?.focus(), 50) }, 0) }}
          className="w-11 h-12 items-center justify-center rounded-lg active:bg-zinc-800"
        >
          <Text className={`text-xl ${teclado ? 'text-white' : 'text-zinc-400'}`}>⌨</Text>
        </Pressable>
        <Pressable onPress={() => { setTeclado(false); setCamera(true) }} className="w-12 h-12 items-center justify-center rounded-lg active:bg-zinc-800">
          <Text className="text-xl text-emerald-400">📷</Text>
        </Pressable>
      </View>

      {ultimo ? (
        <View className={`mx-3 mb-2 rounded-xl px-3 py-2 border ${ultimo.ok ? 'border-emerald-500/40 bg-emerald-500/10' : 'border-red-500/50 bg-red-500/15'}`}>
          <Text className={`font-bold ${ultimo.ok ? 'text-emerald-300' : 'text-red-300'}`} numberOfLines={1}>{ultimo.ok ? '✓ ' : '✕ '}{ultimo.titulo}</Text>
          {ultimo.detalhe ? <Text className="text-sm text-ink">{ultimo.detalhe}</Text> : null}
          {(ultimo.avisos ?? []).map((a, i) => <Text key={i} className="text-xs text-amber-300 mt-0.5">⚠ {a}</Text>)}
          {ultimo.notaInteira ? (
            <Pressable onPress={() => marcarNotaInteira(ultimo.notaInteira!)} className="mt-2 h-10 rounded-lg border border-surface-border bg-surface-card items-center justify-center">
              <Text className="text-sm text-ink">Nota inteira na doca</Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}

      {totais ? (
        <View className="flex-row px-3 gap-2 mb-2">
          <Total rotulo="Caixas na doca" valor={`${totais.volumes_na_doca}/${totais.volumes}`} />
          <Total rotulo="Notas completas" valor={`${totais.notas_completas}/${totais.notas}`} />
          <Total rotulo="m³ na doca" valor={m3(totais.m3_na_doca)} />
        </View>
      ) : null}

      <ScrollView
        contentContainerStyle={{ paddingHorizontal: 12, paddingBottom: Math.max(insets.bottom, 12) + 24, gap: 6 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); carregar() }} />}
      >
        {lista === null ? <ActivityIndicator className="mt-6" /> : null}
        {lista !== null && lista.length === 0 ? <Text className="text-ink-subtle text-center mt-6">Nenhuma nota conferida esperando embarque.</Text> : null}
        {(lista ?? []).map((t) => {
          const pct = t.volumes ? (t.volumes_na_doca / t.volumes) * 100 : 0
          return (
            <Pressable
              key={t.codtra || '_'}
              onPress={() => router.push(`/doca/${codtraUrl(t.codtra)}` as never)}
              className="bg-surface-card border border-surface-border rounded-xl px-3 py-2.5 active:bg-surface-elev"
            >
              <View className="flex-row items-center gap-2">
                <Text className="flex-1 font-semibold text-ink" numberOfLines={1}>{t.transportadora || 'Sem transportadora'}</Text>
                <Text className="text-sm text-ink tabular-nums">{t.volumes_na_doca}/{t.volumes} cx.</Text>
              </View>
              <View className="h-2 rounded-full bg-surface-elev overflow-hidden mt-1.5">
                <View className="h-full bg-emerald-500" style={{ width: `${pct}%` }} />
              </View>
              <Text className="text-xs text-ink-subtle mt-1">
                {t.notas} nota(s) · {t.notas_completas} completa(s) · {m3(t.m3_na_doca)} de {m3(t.m3)} m³{t.sem_medida ? ` · ${t.sem_medida} sem medida` : ''}
              </Text>
            </Pressable>
          )
        })}
      </ScrollView>

      {camera ? (
        <CameraScanner
          continuo
          lerQr
          onResultado={(c) => bipar(c)}
          onFechar={() => { setCamera(false); setTimeout(() => scanRef.current?.focus(), 150) }}
        />
      ) : null}
    </SafeAreaView>
  )
}

function Total({ rotulo, valor }: { rotulo: string; valor: string }) {
  return (
    <View className="flex-1 bg-surface-card border border-surface-border rounded-lg px-2 py-1.5">
      <Text className="text-[10px] text-ink-subtle" numberOfLines={1}>{rotulo}</Text>
      <Text className="text-base font-bold tabular-nums text-ink">{valor}</Text>
    </View>
  )
}
