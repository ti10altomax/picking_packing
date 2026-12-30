import { useState, useCallback, useRef } from 'react'
import { useToast } from '@/components/Toast'
import { useDialog } from '@/components/Dialog'
import {
  View,
  Text,
  Pressable,
  TextInput,
  FlatList,
  RefreshControl,
  ActivityIndicator,
  Vibration,
} from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { MinhaImpressora } from '@/components/MinhaImpressora'
import { useRouter, useFocusEffect } from 'expo-router'
import { Header } from '@/components/Header'
import { DocBadges } from '@/components/DocBadges'
import { CameraScanner } from '@/components/CameraScanner'
import { conferenciaApi } from '@/lib/api'
import { rotuloSequencia } from '@/lib/sequencia'
import {
  NotasMarketplace, FILTRO_VAZIO,
  type EstadoMarketplace, type FiltroMarketplace, type NotaMarketplace, type RespostaMarketplace,
} from '@/components/NotasMarketplace'

// O filtro das notas do e-commerce vale enquanto o app estiver aberto (2026-12-30): o conferente
// filtra uma vez (Shopee → Cueca → Reebok) e, ao voltar de cada conferência, a próxima nota
// já está no mesmo filtro — mesmo que esta tela seja recriada.
let filtroGuardado: FiltroMarketplace = FILTRO_VAZIO

type Pedido = {
  id: number
  numero_externo: string
  tipo?: string
  frete?: string
  pedidos_origem?: string[]
  cliente: string
  status: 'atribuido' | 'conferindo' | 'conferido' | 'nao_conforme'
  qtd_itens: number
  percent_conferido: number
  atribuido_em: string | null
  sequencia: { id: number; numero: number; descricao?: string } | null
  transportadora?: string
}

type ListaResposta = {
  sequencia: { id: number; numero: number; descricao?: string } | null
  aguardando_sequencia: { id: number; numero: number; descricao?: string } | null
  pedidos: Pedido[]
  outras_sequencias_pendentes: number
  sequencia_disponivel: { id: number; numero: number; descricao?: string } | null
  disponiveis: Pedido[]
  // a lista vem cortada no servidor (50); este é o total da sequência (2026-11-24)
  disponiveis_total?: number
  // o conferente enxerga a empresa do e-commerce: as notas dela vêm da lista com filtro
  marketplace?: boolean
}

// Ponto 4 da diretoria (leitura B): quando o código bipado bate com mais de um documento
type Opcao = {
  id: number; tipo: string; numero_externo: string; codsnf: string; cliente: string
  status: string; status_label: string; conferente: string | null
  sequencia: { id: number; numero: number; descricao?: string } | null
}

function tempoDesde(iso: string | null): string {
  if (!iso) return ''
  const min = Math.floor((Date.now() - new Date(iso).getTime()) / 60000)
  if (min < 1) return 'agora'
  if (min < 60) return `há ${min} min`
  const h = Math.floor(min / 60)
  if (h < 24) return `há ${h}h`
  const d = Math.floor(h / 24)
  return `há ${d}d`
}

export default function ConferenciaLista() {
  const router = useRouter()
  const toast = useToast()
  const dialog = useDialog()
  const [pedidos, setPedidos] = useState<Pedido[]>([])
  const [sequencia, setSequencia] = useState<{ id: number; numero: number; descricao?: string } | null>(null)
  const [aguardando, setAguardando] = useState<{ id: number; numero: number; descricao?: string } | null>(null)
  const [outras, setOutras] = useState(0)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [lastSync, setLastSync] = useState<Date | null>(null)
  const [seqDisponivel, setSeqDisponivel] = useState<{ id: number; numero: number; descricao?: string } | null>(null)
  const [disponiveis, setDisponiveis] = useState<Pedido[]>([])
  const [totalDisponiveis, setTotalDisponiveis] = useState(0)
  // Notas do e-commerce (2026-12-30): lista com filtro marketplace → família → marca
  const [mkt, setMkt] = useState<RespostaMarketplace | null>(null)
  const [filtro, setFiltro] = useState<FiltroMarketplace>(filtroGuardado)
  const filtroRef = useRef<FiltroMarketplace>(filtroGuardado)
  // só a resposta do pedido mais recente vale (troca rápida de filtro, polling no meio)
  const pedidoMkt = useRef(0)
  const [estadoMkt, setEstadoMkt] = useState<EstadoMarketplace>('ok')

  const carregarMarketplace = useCallback(async (filtroMudou = false) => {
    const vez = ++pedidoMkt.current
    // filtro novo: a lista do filtro anterior sai da tela até a resposta chegar
    if (filtroMudou) setEstadoMkt('carregando')
    try {
      const f = filtroRef.current
      const resp: RespostaMarketplace = await conferenciaApi.notasMarketplace({
        canal: f.canal || undefined, familia: f.familia || undefined, marca: f.marca || undefined,
      })
      if (vez === pedidoMkt.current) {
        setMkt(resp.ativo ? resp : null)
        setEstadoMkt('ok')
      }
    } catch {
      // Atualização de rotina que falha: fica o que estava na tela (é do mesmo filtro) e o
      // polling tenta de novo. Filtro novo sem resposta: avisa, em vez de mostrar a lista antiga.
      if (vez === pedidoMkt.current) setEstadoMkt((e) => (e === 'carregando' ? 'erro' : e))
    }
  }, [])

  function mudarFiltro(f: FiltroMarketplace) {
    filtroGuardado = f
    filtroRef.current = f
    setFiltro(f)
    carregarMarketplace(true)
  }

  // Barra de bipagem da nota — mesma barra da tela do pedido: recebe o leitor do TC21
  // (DataWedge em modo teclado + Enter), sem teclado virtual.
  const scanRef = useRef<TextInput>(null)
  const [scanValue, setScanValue] = useState('')
  const [scanFlash, setScanFlash] = useState<'erro' | null>(null)
  const [pegando, setPegando] = useState(false)
  const [opcoes, setOpcoes] = useState<Opcao[] | null>(null)
  // Celular sem leitor embutido: câmera lê o código de barras do DANFE, ou o teclado
  // abre para digitar o número (no TC21 a barra fica sem teclado, como na tela do pedido).
  const [cameraAberta, setCameraAberta] = useState(false)
  const [tecladoAberto, setTecladoAberto] = useState(false)

  const carregar = useCallback(async (refresh = false) => {
    if (refresh) setRefreshing(true)
    else setLoading(true)
    try {
      const data: ListaResposta = await conferenciaApi.listarAtribuidos()
      setPedidos(data.pedidos)
      setSequencia(data.sequencia)
      setAguardando(data.aguardando_sequencia)
      setOutras(data.outras_sequencias_pendentes)
      setSeqDisponivel(data.sequencia_disponivel ?? null)
      setDisponiveis(data.disponiveis ?? [])
      setTotalDisponiveis(data.disponiveis_total ?? (data.disponiveis ?? []).length)
      setLastSync(new Date())
      if (data.marketplace) await carregarMarketplace()
      else setMkt(null)
    } catch {
      // mostrar erro depois com Dialog
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [carregarMarketplace])

  // A mensagem vai para o toast (grande, quebra linha); a barra só pisca vermelho.
  // Até 2026-11-05 ela aparecia no placeholder do campo e não dava para ler no coletor.
  function erroScan(msg: string, codigo?: string) {
    setScanFlash('erro')
    setScanValue('')
    Vibration.vibrate(200)
    toast.erro(msg, { codigo, chave: 'leitor' })
    setTimeout(() => setScanFlash(null), 1200)
  }

  const pegar = useCallback(async (body: { codigo?: string; pedido_id?: number }) => {
    if (pegando) return
    setPegando(true)
    try {
      const res = await conferenciaApi.pegarDocumento(body)
      setOpcoes(null)
      setScanValue('')
      router.push(`/conferencia/${res.pedido.id}` as never)
    } catch (e: unknown) {
      const data = (e as { response?: { data?: { resultado?: string; erro?: string; opcoes?: Opcao[] } } })?.response?.data
      if (data?.resultado === 'ambiguo' && data.opcoes) {
        setOpcoes(data.opcoes)
        setScanValue('')
      } else {
        erroScan(data?.erro || 'Erro ao buscar o documento', body.codigo)
      }
    } finally {
      setPegando(false)
    }
  }, [pegando, router])

  // Toque em "Disponíveis" confirma antes de pegar (2026-11-19): toque sem querer levava a
  // nota para o conferente. Bipar continua direto — bipar já é intencional.
  async function confirmarPegar(p: { id: number; numero_externo: string; cliente: string | null; qtd_itens: number }) {
    const ok = await dialog.confirm({
      variant: 'question',
      title: `Pegar ${p.numero_externo}?`,
      message: `${p.cliente || 'Sem cliente'} · ${p.qtd_itens} ${p.qtd_itens === 1 ? 'item' : 'itens'}. O documento passa a ser seu.`,
      confirmText: 'Pegar',
    })
    if (ok) pegar({ pedido_id: p.id })
  }

  // Nota do e-commerce: o conferente não tem a nota na mão, então a pergunta mostra o produto
  async function confirmarPegarMarketplace(n: NotaMarketplace) {
    const produto = n.itens[0] ? `${n.itens[0].sku} × ${n.itens[0].qtd}` : `${n.qtd_itens} itens`
    const mais = n.qtd_itens > 1 ? ` e mais ${n.qtd_itens - 1}` : ''
    const ok = await dialog.confirm({
      variant: 'question',
      title: `Pegar ${n.numero_externo}?`,
      message: `${n.canal_label} · ${produto}${mais}. O documento passa a ser seu.`,
      confirmText: 'Pegar',
    })
    if (ok) pegar({ pedido_id: n.id })
  }

  // Devolver documento Atribuído (antes de abrir volume): volta para a sequência sem conferente
  async function devolver(p: { id: number; numero_externo: string }) {
    const ok = await dialog.confirm({
      variant: 'warning',
      title: `Devolver ${p.numero_externo}?`,
      message: 'O documento volta para a sequência sem conferente. O Pátio pode atribuir de novo ou outro conferente pode pegar.',
      confirmText: 'Devolver',
    })
    if (!ok) return
    try {
      await conferenciaApi.devolverAtribuicao(p.id)
      toast.ok(`${p.numero_externo} devolvido`, { detalhe: 'Voltou para a sequência sem conferente.' })
      carregar(true)
    } catch (e: unknown) {
      const msg = (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro
      toast.erro('Não foi possível devolver', { detalhe: msg ?? 'Tente de novo.' })
    }
  }

  function handleScan() {
    const cod = scanValue.trim()
    setTecladoAberto(false)
    if (!cod) return
    pegar({ codigo: cod })
  }

  function abrirTeclado() {
    setTecladoAberto(true)
    // showSoftInputOnFocus é lido no foco: solta e foca de novo com o teclado liberado
    setTimeout(() => { scanRef.current?.blur(); setTimeout(() => scanRef.current?.focus(), 50) }, 0)
  }

  // Só a tela em foco carrega e faz o polling de 30 s (2026-11-25). Antes o relógio ficava
  // preso à tela montada, e a tela de conferência saía com router.replace('/conferencia'):
  // a lista antiga continuava embaixo na pilha e nascia outra por cima — cada conferência
  // concluída deixava mais um relógio pedindo a lista (medido em produção: 5 conclusões =
  // 6 chamadas a cada 30 s no mesmo coletor; com 10 conferentes, dezenas à tarde).
  // Ao voltar da conferência a tela recomeça do zero, como quando era recriada: limpa as
  // listas (o documento recém-concluído não fica na tela para ser tocado) e recarrega.
  const jaCarregou = useRef(false)
  useFocusEffect(
    useCallback(() => {
      if (jaCarregou.current) {
        setPedidos([])
        setDisponiveis([])
        setTotalDisponiveis(0)
        // os botões do filtro ficam (não piscam); as notas voltam com a recarga
        setEstadoMkt('carregando')
      }
      jaCarregou.current = true
      carregar()
      const id = setInterval(() => carregar(true), 30_000)
      const t = setTimeout(() => scanRef.current?.focus(), 300)
      return () => {
        clearInterval(id)
        clearTimeout(t)
      }
    }, [carregar]),
  )

  const syncLabel = lastSync
    ? lastSync.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
    : null

  return (
    <SafeAreaView edges={['top']} className="flex-1 bg-surface-bg">
      <Header title="Atribuídos a mim" />

      <View className="px-4 pt-3 pb-2 flex-row items-center justify-between">
        <View className="flex-row items-center gap-2 flex-1">
          {sequencia ? (
            <View className="px-2 py-0.5 rounded-full bg-blue-500/15">
              <Text className="text-xs font-semibold text-blue-300" numberOfLines={1}>{rotuloSequencia(sequencia)}</Text>
            </View>
          ) : null}
          <Text className="text-sm text-ink-subtle" numberOfLines={1}>
            {pedidos.length} pedido{pedidos.length !== 1 ? 's' : ''}
            {outras > 0 ? ` · +${outras} em próximas` : ''}
          </Text>
        </View>
        <View className="flex-row items-center gap-2">
          {syncLabel ? (
            <Text className="text-xs text-ink-subtle">sync {syncLabel}</Text>
          ) : null}
          <Pressable
            onPress={() => carregar(true)}
            disabled={loading || refreshing}
            className="bg-surface-elev px-3 h-9 rounded-lg items-center justify-center"
          >
            <Text className="text-sm text-ink-muted">
              {loading || refreshing ? '…' : '↻'}
            </Text>
          </Pressable>
        </View>
      </View>

      {/* Impressora do conferente (2026-11-26): a etiqueta sai nela sozinha ao concluir */}
      <MinhaImpressora />

      {/* Bipar a nota para pegar (ou abrir) o pedido — ponto 4 da diretoria */}
      <View
        className={`mx-4 mb-2 rounded-xl border-2 h-14 flex-row items-center pl-3 pr-1 ${
          scanFlash === 'erro' ? 'border-red-500 bg-red-500/15' : 'border-zinc-700 bg-zinc-900'
        }`}
      >
        <Text className={`text-lg mr-2 ${scanFlash === 'erro' ? 'text-red-400' : 'text-zinc-400'}`}>⌥</Text>
        <TextInput
          ref={scanRef}
          value={scanValue}
          onChangeText={setScanValue}
          onSubmitEditing={handleScan}
          submitBehavior="submit"
          showSoftInputOnFocus={tecladoAberto}
          keyboardType="number-pad"
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
          importantForAutofill="no"
          placeholder={tecladoAberto ? 'Digite o número da nota…' : 'Bipe a nota para pegar…'}
          placeholderTextColor={scanFlash === 'erro' ? '#f87171' : '#71717a'}
          onBlur={() => { if (!opcoes && !cameraAberta && !tecladoAberto) setTimeout(() => scanRef.current?.focus(), 80) }}
          className={`flex-1 h-14 text-base font-mono tracking-wider ${scanFlash === 'erro' ? 'text-red-300' : 'text-white'}`}
        />
        <Pressable
          onPress={abrirTeclado}
          className="w-11 h-12 items-center justify-center rounded-lg active:bg-zinc-800"
          accessibilityLabel="Digitar o número"
        >
          <Text className={`text-xl ${tecladoAberto ? 'text-white' : 'text-zinc-400'}`}>⌨</Text>
        </Pressable>
        <Pressable
          onPress={() => { setTecladoAberto(false); setCameraAberta(true) }}
          className="w-12 h-12 items-center justify-center rounded-lg active:bg-zinc-800"
          accessibilityLabel="Bipar com a câmera"
        >
          <Text className={`text-xl ${scanFlash === 'erro' ? 'text-red-400' : 'text-emerald-400'}`}>📷</Text>
        </Pressable>
      </View>

      {cameraAberta ? (
        <CameraScanner
          onResultado={(c) => { setCameraAberta(false); pegar({ codigo: c }) }}
          onFechar={() => { setCameraAberta(false); setTimeout(() => scanRef.current?.focus(), 150) }}
        />
      ) : null}

      {opcoes ? (
        <View className="mx-4 mb-2 bg-surface-card border border-amber-500/60 rounded-xl p-3">
          <View className="flex-row items-center justify-between mb-2">
            <Text className="text-sm font-semibold text-ink flex-1">Mais de um documento com esse número — qual é?</Text>
            <Pressable onPress={() => { setOpcoes(null); scanRef.current?.focus() }} className="h-9 px-2 justify-center">
              <Text className="text-sm text-ink-muted">Cancelar</Text>
            </Pressable>
          </View>
          {opcoes.map((o) => (
            <Pressable
              key={o.id}
              onPress={() => pegar({ pedido_id: o.id })}
              className="bg-surface-elev border border-surface-border rounded-lg px-3 py-2 mb-2 active:border-blue-400"
            >
              <View className="flex-row items-center gap-2 flex-wrap">
                <Text className="font-semibold text-ink">{o.numero_externo}</Text>
                <DocBadges tipo={o.tipo} />
                {o.codsnf ? <Text className="text-xs text-ink-subtle">série {o.codsnf}</Text> : null}
                <Text className="text-xs text-ink-muted">
                  {o.status_label}{o.conferente ? ` · ${o.conferente}` : ''}{o.sequencia ? ` · seq. ${o.sequencia.numero}` : ''}
                </Text>
              </View>
              <Text className="text-sm text-ink-muted" numberOfLines={1}>{o.cliente || '—'}</Text>
            </Pressable>
          ))}
        </View>
      ) : null}

      {loading && pedidos.length === 0 ? (
        <View className="flex-1 items-center justify-center">
          <ActivityIndicator size="large" color="#a1a1aa" />
        </View>
      ) : (
        <FlatList
          data={pedidos}
          keyExtractor={(p) => String(p.id)}
          contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 24, gap: 8 }}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => carregar(true)}
              tintColor="#a1a1aa"
              colors={['#a1a1aa']}
            />
          }
          ListEmptyComponent={
            aguardando ? (
              <View className="py-20 items-center px-6">
                <Text className="text-ink font-semibold mb-1">Você terminou os seus pedidos 🎉</Text>
                <Text className="text-sm text-ink-subtle text-center">
                  Aguardando a conclusão da {rotuloSequencia(aguardando).replace('Sequência', 'sequência')} para liberar a próxima.
                </Text>
              </View>
            ) : disponiveis.length === 0 && !mkt ? (
              <View className="py-20 items-center">
                <Text className="text-ink-subtle">Nenhum pedido atribuído.</Text>
              </View>
            ) : null
          }
          ListFooterComponent={
            <>
            {mkt ? (
              <NotasMarketplace
                dados={mkt}
                filtro={filtro}
                estado={estadoMkt}
                onFiltro={mudarFiltro}
                onPegar={confirmarPegarMarketplace}
                onTentar={() => carregarMarketplace(true)}
                pegando={pegando}
              />
            ) : null}
            {seqDisponivel && disponiveis.length > 0 ? (
              <View className="pt-3">
                <Text className="text-xs font-semibold uppercase tracking-wide text-ink-muted mb-2">
                  Disponíveis na {rotuloSequencia(seqDisponivel).replace('Sequência', 'sequência')} · {totalDisponiveis} · bipe a nota ou toque para pegar
                </Text>
                {totalDisponiveis > disponiveis.length ? (
                  <Text className="text-xs text-ink-subtle mb-2">
                    Mostrando as {disponiveis.length} primeiras. Para pegar outra, bipe a nota.
                  </Text>
                ) : null}
                {disponiveis.map((p) => (
                  <Pressable
                    key={`d-${p.id}`}
                    onPress={() => confirmarPegar(p)}
                    disabled={pegando}
                    className="bg-surface-card border border-dashed border-surface-border rounded-xl p-3 mb-2 active:border-amber-400"
                  >
                    <View className="flex-row items-center gap-2 flex-wrap">
                      <Text className="font-semibold text-ink">{p.numero_externo}</Text>
                      <DocBadges tipo={p.tipo} frete={p.frete} origem={p.pedidos_origem} />
                      <Text className="text-xs text-ink-subtle">{p.qtd_itens} {p.qtd_itens === 1 ? 'item' : 'itens'}</Text>
                    </View>
                    <Text className="text-sm text-ink-muted" numberOfLines={1}>{p.cliente || '—'}</Text>
                    {p.transportadora ? <Text className="text-xs text-ink-subtle" numberOfLines={1}>{p.transportadora}</Text> : null}
                  </Pressable>
                ))}
              </View>
            ) : null}
            </>
          }
          renderItem={({ item: p }) => (
            <Pressable
              onPress={() => router.push(`/conferencia/${p.id}` as never)}
              className="bg-surface-card border border-surface-border rounded-xl p-4 active:bg-surface-elev"
            >
              <View className="flex-row items-start justify-between gap-2">
                <View className="flex-1">
                  <View className="flex-row items-center gap-2 flex-wrap">
                    <Text className="font-bold text-ink">{p.numero_externo}</Text>
                    <DocBadges tipo={p.tipo} frete={p.frete} origem={p.pedidos_origem} />
                    <View
                      className={`px-2 py-0.5 rounded-full ${
                        p.status === 'conferindo'
                          ? 'bg-blue-500/15'
                          : 'bg-amber-500/15'
                      }`}
                    >
                      <Text
                        className={`text-xs font-medium ${
                          p.status === 'conferindo'
                            ? 'text-blue-300'
                            : 'text-amber-300'
                        }`}
                      >
                        {p.status === 'conferindo' ? 'Em conferência' : 'Atribuído'}
                      </Text>
                    </View>
                  </View>
                  <Text className="text-sm text-ink-muted mt-0.5" numberOfLines={1}>
                    {p.cliente || '—'}
                  </Text>
                  <Text className="text-xs text-ink-subtle mt-1">
                    {p.qtd_itens} {p.qtd_itens === 1 ? 'item' : 'itens'} · {tempoDesde(p.atribuido_em)}
                  </Text>
                </View>
                {p.status === 'conferindo' ? (
                  <Text className="text-lg font-bold text-blue-400">
                    {p.percent_conferido}%
                  </Text>
                ) : (
                  <Pressable
                    onPress={() => devolver(p)}
                    hitSlop={6}
                    className="h-10 px-3 rounded-lg border border-surface-border items-center justify-center active:bg-surface-elev"
                  >
                    <Text className="text-xs font-semibold text-ink-muted">Devolver</Text>
                  </Pressable>
                )}
              </View>
            </Pressable>
          )}
        />
      )}
    </SafeAreaView>
  )
}
