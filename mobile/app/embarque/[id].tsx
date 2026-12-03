import { useCallback, useRef, useState } from 'react'
import { View, Text, Pressable, ScrollView, TextInput, Modal, ActivityIndicator, Vibration } from 'react-native'
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context'
import { useLocalSearchParams, useRouter, useFocusEffect } from 'expo-router'
import { useToast } from '@/components/Toast'
import { useDialog } from '@/components/Dialog'
import { CameraScanner } from '@/components/CameraScanner'
import { useAuthStore } from '@/stores/authStore'
import { embarquesApi, type EmbarqueNotaResumo, type EmbarqueResumo } from '@/lib/api'

/**
 * Embarque conferido por volume (2026-11-28). Quem embarca bipa o QR da etiqueta de cada caixa
 * que sobe no caminhão; o sistema diz nota a nota se faltou ou sobrou volume e mostra as notas
 * conferidas da transportadora que ainda não foram bipadas. A barra de leitura fica sempre
 * focada (o DataWedge digita o código + Enter, como na conferência).
 */

type Ultimo = { ok: boolean; titulo: string; detalhe?: string; avisos?: string[] }

const COR_SITUACAO: Record<string, { fundo: string; texto: string; rotulo: (n: EmbarqueNotaResumo) => string }> = {
  ok: { fundo: 'bg-emerald-500/15', texto: 'text-emerald-300', rotulo: () => 'completa' },
  falta: { fundo: 'bg-amber-500/15', texto: 'text-amber-300', rotulo: (n) => `faltam ${(n.esperados ?? 0) - n.lidos}` },
  sobra: { fundo: 'bg-red-500/15', texto: 'text-red-300', rotulo: (n) => `sobram ${n.lidos - (n.esperados ?? 0)}` },
  sem_referencia: { fundo: 'bg-zinc-500/20', texto: 'text-zinc-300', rotulo: () => 'sem referência' },
}

function rotuloNota(n: { tipo: string; numero_externo: string; nf_numero?: string }) {
  return n.tipo === 'nota_fiscal' ? `NF ${n.numero_externo}` : `Pedido ${n.numero_externo}${n.nf_numero ? ` · NF ${n.nf_numero}` : ''}`
}

export default function EmbarqueTela() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const embId = Number(id)
  const router = useRouter()
  const insets = useSafeAreaInsets()
  const toast = useToast()
  const dialog = useDialog()
  const { user } = useAuthStore()
  const [dados, setDados] = useState<EmbarqueResumo | null>(null)
  const [ultimo, setUltimo] = useState<Ultimo | null>(null)
  const [scan, setScan] = useState('')
  const [teclado, setTeclado] = useState(false)
  const [camera, setCamera] = useState(false)
  const [aba, setAba] = useState<'caminhao' | 'faltam'>('caminhao')
  const [aberta, setAberta] = useState<number | null>(null)
  const [contar, setContar] = useState<EmbarqueNotaResumo | null>(null)
  const scanRef = useRef<TextInput>(null)
  const fila = useRef<Promise<void>>(Promise.resolve())

  const carregar = useCallback(async () => {
    try {
      setDados(await embarquesApi.detalhe(embId))
    } catch {
      toast.erro('Não deu para carregar o embarque')
    }
  }, [embId, toast])

  useFocusEffect(useCallback(() => {
    carregar()
    const t = setTimeout(() => scanRef.current?.focus(), 300)
    return () => clearTimeout(t)
  }, [carregar]))

  const aberto = dados?.embarque.status === 'aberto'

  function aplicarNota(nota: EmbarqueNotaResumo, totais?: EmbarqueResumo['totais']) {
    setDados((d) => {
      if (!d) return d
      const existe = d.notas.some((n) => n.id === nota.id)
      return {
        ...d,
        notas: existe ? d.notas.map((n) => (n.id === nota.id ? nota : n)) : [...d.notas, nota],
        pendentes: d.pendentes.filter((p) => p.pedido_id !== nota.pedido_id),
        pendentes_total: d.pendentes.some((p) => p.pedido_id === nota.pedido_id) ? d.pendentes_total - 1 : d.pendentes_total,
        totais: totais ?? d.totais,
      }
    })
  }

  // Leituras em rajada entram em fila: uma termina antes da outra começar
  function bipar(codigo: string) {
    const cod = codigo.trim()
    if (!cod) return
    fila.current = fila.current.then(async () => {
      try {
        const r = await embarquesApi.bipar(embId, cod)
        const n = r.nota
        const vol = r.volume_numero ? `volume ${r.volume_numero}${n.esperados ? `/${n.esperados}` : ''}` : `${n.lidos} volume(s)`
        const situ = COR_SITUACAO[n.situacao].rotulo(n)
        setUltimo({ ok: true, titulo: `${rotuloNota(n)} · ${vol}`, detalhe: `${n.lidos} de ${n.esperados ?? '?'} — ${situ}`, avisos: r.avisos })
        Vibration.vibrate(r.avisos.length ? [0, 60, 80, 60] : 40)
        aplicarNota(n, r.totais)
      } catch (e: unknown) {
        const d = (e as { response?: { data?: { erro?: string; documento?: { numero_externo: string } } } })?.response?.data
        setUltimo({ ok: false, titulo: d?.documento ? `Documento ${d.documento.numero_externo}` : 'Leitura recusada', detalhe: d?.erro ?? 'Sem resposta do servidor. Bipe de novo.' })
        Vibration.vibrate([0, 250, 100, 250])
      }
    })
  }

  function aoBipar() {
    const cod = scan
    setScan('')
    setTeclado(false)
    bipar(cod)
  }

  async function apagarLeitura(leituraId: number) {
    try {
      setDados(await embarquesApi.apagarLeitura(embId, leituraId))
    } catch {
      toast.erro('Não deu para desfazer a leitura')
    }
  }

  async function tirarNota(n: EmbarqueNotaResumo) {
    const ok = await dialog.confirm({ variant: 'warning', title: `Tirar ${rotuloNota(n)}?`, message: 'A nota e as leituras dela saem deste embarque.', confirmText: 'Tirar' })
    if (!ok) return
    try {
      setDados(await embarquesApi.removerNota(embId, n.id))
      setAberta(null)
    } catch {
      toast.erro('Não deu para tirar a nota')
    }
  }

  async function fechar() {
    try {
      let r = await embarquesApi.fechar(embId)
      if (r.precisa_confirmar) {
        const ok = await dialog.confirm({
          variant: 'warning',
          title: 'Fechar com divergência?',
          message: (r.divergencias ?? []).slice(0, 8).join('\n') + ((r.divergencias ?? []).length > 8 ? '\n…' : ''),
          confirmText: 'Fechar assim',
          cancelText: 'Voltar',
        })
        if (!ok) return
        r = await embarquesApi.fechar(embId, true)
      }
      setDados(r)
      toast.ok(`Embarque ${r.embarque.numero} fechado`, { detalhe: 'O romaneio sai no web, em Embarques.' })
    } catch (e: unknown) {
      toast.erro('Não deu para fechar', { detalhe: (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro })
    }
  }

  async function reabrir() {
    try {
      setDados(await embarquesApi.reabrir(embId))
    } catch {
      toast.erro('Não deu para reabrir')
    }
  }

  if (!dados) {
    return <SafeAreaView className="flex-1 bg-surface-bg items-center justify-center"><ActivityIndicator /></SafeAreaView>
  }
  const t = dados.totais
  const emb = dados.embarque

  return (
    <SafeAreaView edges={['top']} className="flex-1 bg-surface-bg">
      {/* Cabeçalho */}
      <View className="flex-row items-center px-2 pt-2 pb-1">
        <Pressable onPress={() => router.back()} className="w-11 h-11 items-center justify-center"><Text className="text-ink text-2xl">←</Text></Pressable>
        <View className="flex-1">
          <Text className="font-bold text-ink text-base" numberOfLines={1}>Embarque {emb.numero} · {emb.transportadora || emb.codtra}</Text>
          <Text className="text-xs text-ink-subtle">{emb.status_label}{emb.placa ? ` · ${emb.placa}` : ''}{emb.motorista ? ` · ${emb.motorista}` : ''}</Text>
        </View>
      </View>

      {/* Totais */}
      <View className="flex-row px-3 gap-2 mb-2">
        <Total rotulo="Volumes" valor={`${t.volumes_lidos}/${t.volumes_esperados}`} />
        <Total rotulo="Completas" valor={String(t.ok)} cor="text-emerald-300" />
        <Total rotulo="Faltando" valor={String(t.falta)} cor={t.falta ? 'text-amber-300' : undefined} />
        <Total rotulo="Sobrando" valor={String(t.sobra)} cor={t.sobra ? 'text-red-300' : undefined} />
        <Total rotulo="Fora" valor={String(dados.pendentes_total)} cor={dados.pendentes_total ? 'text-amber-300' : undefined} />
      </View>

      {/* Barra de leitura */}
      {aberto ? (
        <View className="mx-3 mb-2 rounded-xl border-2 border-zinc-700 bg-zinc-900 h-14 flex-row items-center pl-3 pr-1">
          <Text className="text-lg mr-2 text-zinc-400">⌥</Text>
          <TextInput
            ref={scanRef}
            value={scan}
            onChangeText={setScan}
            onSubmitEditing={aoBipar}
            submitBehavior="submit"
            showSoftInputOnFocus={teclado}
            keyboardType="number-pad"
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="off"
            importantForAutofill="no"
            placeholder={teclado ? 'Número da nota…' : 'Bipe o QR da caixa'}
            placeholderTextColor="#71717a"
            onBlur={() => { if (!teclado && !camera && !contar) setTimeout(() => scanRef.current?.focus(), 80) }}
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
      ) : null}

      {/* Última leitura */}
      {ultimo ? (
        <View className={`mx-3 mb-2 rounded-xl px-3 py-2 border ${ultimo.ok ? 'border-emerald-500/40 bg-emerald-500/10' : 'border-red-500/50 bg-red-500/15'}`}>
          <Text className={`font-bold ${ultimo.ok ? 'text-emerald-300' : 'text-red-300'}`} numberOfLines={1}>{ultimo.ok ? '✓ ' : '✕ '}{ultimo.titulo}</Text>
          {ultimo.detalhe ? <Text className="text-sm text-ink">{ultimo.detalhe}</Text> : null}
          {(ultimo.avisos ?? []).map((a, i) => <Text key={i} className="text-xs text-amber-300 mt-0.5">⚠ {a}</Text>)}
        </View>
      ) : null}

      {/* Abas */}
      <View className="flex-row mx-3 mb-1 rounded-lg border border-surface-border overflow-hidden">
        {([['caminhao', `No caminhão (${t.notas})`], ['faltam', `Faltam embarcar (${dados.pendentes_total})`]] as const).map(([v, r]) => (
          <Pressable key={v} onPress={() => setAba(v)} className={`flex-1 h-10 items-center justify-center ${aba === v ? 'bg-zinc-100' : 'bg-surface-card'}`}>
            <Text className={`text-sm font-medium ${aba === v ? 'text-zinc-900' : 'text-ink-muted'}`}>{r}</Text>
          </Pressable>
        ))}
      </View>

      <ScrollView contentContainerStyle={{ paddingHorizontal: 12, paddingBottom: Math.max(insets.bottom, 12) + 90, gap: 6 }}>
        {aba === 'caminhao' ? (
          dados.notas.length === 0 ? <Text className="text-ink-subtle text-center mt-6">Nenhuma caixa bipada ainda.</Text> :
          [...dados.notas].reverse().map((n) => {
            const c = COR_SITUACAO[n.situacao]
            const exp = aberta === n.id
            return (
              <View key={n.id} className="bg-surface-card border border-surface-border rounded-xl">
                <Pressable onPress={() => setAberta(exp ? null : n.id)} className="px-3 py-2.5">
                  <View className="flex-row items-center gap-2">
                    <Text className="flex-1 font-semibold text-ink" numberOfLines={1}>{rotuloNota(n)}</Text>
                    <Text className="text-sm text-ink tabular-nums">{n.lidos}/{n.esperados ?? '?'}</Text>
                    <Text className={`text-xs px-2 py-0.5 rounded-full ${c.fundo} ${c.texto}`}>{c.rotulo(n)}</Text>
                  </View>
                  <Text className="text-xs text-ink-subtle" numberOfLines={1}>{n.cliente || '—'}</Text>
                  {n.sem_conferencia ? <Text className="text-xs text-amber-300 mt-0.5">⚠ Sem conferência no Separa</Text> : null}
                  {n.volumes_faltando.length ? <Text className="text-xs text-amber-300 mt-0.5">Falta: volume {n.volumes_faltando.join(', ')}</Text> : null}
                </Pressable>
                {exp ? (
                  <View className="border-t border-surface-border px-3 py-2 gap-1">
                    {n.avisos.map((a, i) => <Text key={i} className="text-xs text-amber-300">⚠ {a}</Text>)}
                    {n.leituras.map((l) => (
                      <View key={l.id} className="flex-row items-center gap-2">
                        <Text className="flex-1 text-xs text-ink-muted">
                          {l.volume_numero ? `Volume ${l.volume_numero}` : l.origem_label} · {new Date(l.lido_em).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}{l.lido_por ? ` · ${l.lido_por}` : ''}
                        </Text>
                        {aberto ? <Pressable onPress={() => apagarLeitura(l.id)} className="px-2 h-8 justify-center"><Text className="text-xs text-red-400">desfazer</Text></Pressable> : null}
                      </View>
                    ))}
                    {aberto ? (
                      <View className="flex-row gap-2 mt-1">
                        <Pressable onPress={() => setContar(n)} className="flex-1 h-10 rounded-lg bg-surface-elev items-center justify-center"><Text className="text-sm text-ink">Contar à mão</Text></Pressable>
                        <Pressable onPress={() => tirarNota(n)} className="flex-1 h-10 rounded-lg border border-red-500/40 items-center justify-center"><Text className="text-sm text-red-400">Tirar do embarque</Text></Pressable>
                      </View>
                    ) : null}
                  </View>
                ) : null}
              </View>
            )
          })
        ) : (
          dados.pendentes.length === 0 ? <Text className="text-ink-subtle text-center mt-6">Nenhuma nota conferida desta transportadora ficou de fora.</Text> :
          dados.pendentes.map((p) => (
            <View key={p.pedido_id} className="bg-surface-card border border-surface-border rounded-xl px-3 py-2.5">
              <View className="flex-row items-center gap-2">
                <Text className="flex-1 font-semibold text-ink" numberOfLines={1}>{rotuloNota(p)}</Text>
                <Text className="text-sm text-ink-muted">{p.volumes} vol.</Text>
              </View>
              <Text className="text-xs text-ink-subtle" numberOfLines={1}>{p.cliente || '—'}{p.em_cotacao ? ' · em cotação' : ''}</Text>
            </View>
          ))
        )}
      </ScrollView>

      {/* Rodapé */}
      <View className="absolute left-0 right-0 bottom-0 bg-surface-card border-t border-surface-border px-3 pt-2" style={{ paddingBottom: Math.max(insets.bottom, 8) + 4 }}>
        {aberto ? (
          <Pressable onPress={fechar} className="h-14 rounded-xl bg-blue-500 active:bg-blue-400 items-center justify-center">
            <Text className="text-white font-bold text-base">Fechar embarque</Text>
          </Pressable>
        ) : emb.status === 'fechado' && (user?.perfil === 'admin' || user?.perfil === 'supervisor_patio') ? (
          <Pressable onPress={reabrir} className="h-12 rounded-xl border border-surface-border items-center justify-center">
            <Text className="text-ink">Reabrir embarque</Text>
          </Pressable>
        ) : (
          <Text className="text-center text-ink-muted py-3">Embarque {emb.status_label.toLowerCase()} · o romaneio sai no web</Text>
        )}
      </View>

      {camera ? (
        <CameraScanner
          continuo
          lerQr
          onResultado={(c) => bipar(c)}
          onFechar={() => { setCamera(false); setTimeout(() => scanRef.current?.focus(), 150) }}
        />
      ) : null}

      <ContarManual
        nota={contar}
        onFechar={() => { setContar(null); setTimeout(() => scanRef.current?.focus(), 150) }}
        onConfirmar={async (q) => {
          if (!contar) return
          try {
            aplicarNota(await embarquesApi.confirmar(embId, contar.id, q))
            setContar(null)
            carregar()
          } catch (e: unknown) {
            toast.erro('Não deu para contar', { detalhe: (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro })
          }
        }}
      />
    </SafeAreaView>
  )
}

function Total({ rotulo, valor, cor }: { rotulo: string; valor: string; cor?: string }) {
  return (
    <View className="flex-1 bg-surface-card border border-surface-border rounded-lg px-2 py-1.5">
      <Text className="text-[10px] text-ink-subtle" numberOfLines={1}>{rotulo}</Text>
      <Text className={`text-base font-bold tabular-nums ${cor ?? 'text-ink'}`}>{valor}</Text>
    </View>
  )
}

function ContarManual({ nota, onFechar, onConfirmar }: {
  nota: EmbarqueNotaResumo | null; onFechar: () => void; onConfirmar: (q: number) => void
}) {
  const insets = useSafeAreaInsets()
  const [q, setQ] = useState('')
  if (!nota) return null
  const n = Number(q)
  return (
    <Modal visible transparent animationType="slide" onRequestClose={onFechar}>
      <Pressable className="flex-1 bg-black/60 justify-end" onPress={onFechar}>
        <Pressable className="bg-surface-card border-t border-surface-border rounded-t-2xl px-5 pt-5" style={{ paddingBottom: Math.max(insets.bottom, 16) + 16 }} onPress={(e) => e.stopPropagation()}>
          <Text className="font-bold text-lg text-ink mb-1">Contar à mão</Text>
          <Text className="text-sm text-ink-muted mb-3">
            {rotuloNota(nota)}: quantas caixas desta nota subiram além das já bipadas? Use quando a caixa não tem etiqueta ou o leitor não lê.
          </Text>
          <TextInput value={q} onChangeText={(v) => setQ(v.replace(/\D/g, ''))} keyboardType="number-pad" autoFocus placeholder="0" placeholderTextColor="#71717a"
            className="h-14 px-3 rounded-lg bg-surface-elev border border-surface-border text-ink text-2xl text-center" />
          <Pressable
            onPress={() => { onConfirmar(n); setQ('') }}
            disabled={!n}
            className={`mt-4 h-14 rounded-xl items-center justify-center ${n ? 'bg-blue-500 active:bg-blue-400' : 'bg-surface-elev'}`}
          >
            <Text className={`font-bold text-base ${n ? 'text-white' : 'text-ink-subtle'}`}>Somar {n || ''} caixa(s)</Text>
          </Pressable>
        </Pressable>
      </Pressable>
    </Modal>
  )
}
