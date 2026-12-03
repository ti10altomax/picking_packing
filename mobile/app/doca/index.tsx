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

// Mensagens da leitura em toast (2026-12-03, pedido do usuário: a faixa era difícil de ler). Só a
// etiqueta sem QR deixa um cartão na tela, porque precisa do botão "Nota inteira na doca".
type SemQr = { codigo: string; rotulo: string; erro: string }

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
  const [semQr, setSemQr] = useState<SemQr | null>(null)
  const [scan, setScan] = useState('')
  const [teclado, setTeclado] = useState(false)
  // 'qr' (2026-12-03): câmera só de QR — com vários códigos na caixa a câmera comum lia o DANFE e os EAN
  const [camera, setCamera] = useState<false | 'todos' | 'qr'>(false)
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
        const titulo = `${rotuloNota(n)}${r.volume_numero ? ` · volume ${r.volume_numero}/${n.total}` : ` · ${r.marcados ?? 0} caixa(s)`}`
        const detalhe = `${n.transportadora || 'sem transportadora'} — ${n.na_doca} de ${n.total} na doca${n.faltam.length ? ` · faltam ${n.faltam.join(', ')}` : ' · completa'}`
        setSemQr(null)
        if (r.avisos.length) toast.aviso(titulo, { detalhe: [detalhe, ...r.avisos.map((a) => `⚠ ${a}`)].join('\n'), chave: 'leitor' })
        else toast.ok(titulo, { detalhe, chave: 'leitor' })
        Vibration.vibrate(r.avisos.length ? [0, 60, 80, 60] : 40)
        carregar()
      } catch (e: unknown) {
        const d = (e as { response?: { data?: { erro?: string; codigo?: string; documento?: { numero_externo: string; tipo: string } } } })?.response?.data
        const erro = d?.erro ?? 'Sem resposta do servidor. Bipe de novo.'
        toast.erro(d?.documento ? rotuloNota(d.documento) : 'Leitura recusada', { detalhe: erro, codigo: cod, chave: 'leitor' })
        setSemQr(d?.codigo === 'sem_qr' && d.documento ? { codigo: cod, rotulo: rotuloNota(d.documento), erro } : null)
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
    if (ok) { setSemQr(null); bipar(n.codigo, true) }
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
        <Pressable
          onPress={() => { setTeclado(false); setCamera('qr') }}
          accessibilityLabel="Câmera só de QR"
          className="w-12 h-12 ml-0.5 items-center justify-center rounded-lg border border-emerald-500/60 active:bg-zinc-800"
        >
          <IconeQr />
        </Pressable>
        <Pressable onPress={() => { setTeclado(false); setCamera('todos') }} accessibilityLabel="Câmera (todos os códigos)" className="w-12 h-12 items-center justify-center rounded-lg active:bg-zinc-800">
          <Text className="text-xl text-zinc-400">📷</Text>
        </Pressable>
      </View>

      {semQr ? (
        <View className="mx-3 mb-2 rounded-xl px-3 py-2 border border-amber-500/50 bg-amber-500/10">
          <View className="flex-row items-center">
            <Text className="flex-1 font-bold text-ink" numberOfLines={1}>{semQr.rotulo} — etiqueta sem QR</Text>
            <Pressable onPress={() => setSemQr(null)} accessibilityLabel="Fechar" className="w-9 h-9 items-center justify-center">
              <Text className="text-ink-muted text-lg">×</Text>
            </Pressable>
          </View>
          <Text className="text-sm text-ink-muted">{semQr.erro}</Text>
          <Pressable onPress={() => marcarNotaInteira(semQr)} className="mt-2 h-11 rounded-lg border border-surface-border bg-surface-card items-center justify-center">
            <Text className="text-sm font-semibold text-ink">Nota inteira na doca</Text>
          </Pressable>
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
          soQr={camera === 'qr'}
          onResultado={(c) => bipar(c)}
          onFechar={() => { setCamera(false); setTimeout(() => scanRef.current?.focus(), 150) }}
        />
      ) : null}
    </SafeAreaView>
  )
}

/** Ícone de QR desenhado com Views (o app não tem biblioteca de ícones nem SVG). */
function IconeQr({ cor = '#34d399', tam = 24 }: { cor?: string; tam?: number }) {
  const m = tam / 7   // grade 7×7
  const canto = (top: number, left: number) => (
    <View style={{ position: 'absolute', top: top * m, left: left * m, width: 3 * m, height: 3 * m, borderWidth: m * 0.8, borderColor: cor }}>
      <View style={{ position: 'absolute', top: m * 0.3, left: m * 0.3, width: m * 0.8, height: m * 0.8, backgroundColor: cor }} />
    </View>
  )
  const ponto = (top: number, left: number) => (
    <View style={{ position: 'absolute', top: top * m, left: left * m, width: m, height: m, backgroundColor: cor }} />
  )
  return (
    <View style={{ width: tam, height: tam }}>
      {canto(0, 0)}{canto(0, 4)}{canto(4, 0)}
      {ponto(4, 4)}{ponto(5, 6)}{ponto(6, 4)}{ponto(4, 6)}{ponto(6, 6)}{ponto(5, 5)}
    </View>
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
