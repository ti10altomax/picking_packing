import { useEffect, useState, useCallback, useRef } from 'react'
import {
  View,
  Text,
  Pressable,
  TextInput,
  FlatList,
  RefreshControl,
  ActivityIndicator,
} from 'react-native'
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context'
import { Header } from '@/components/Header'
import { SupervisorNav } from '@/components/SupervisorNav'
import { DocBadges } from '@/components/DocBadges'
import { OndeEsta } from '@/components/OndeEsta'
import { CabecalhoLista } from '@/components/CabecalhoLista'
import { EscolherImpressora } from '@/components/EscolherImpressora'
import { ItensPorVolume, type ItemDoc, type VolumeDoc } from '@/components/ItensPorVolume'
import { supervisorApi, pedidosApi, rotuloBloqueio, type BloqueioEtiqueta } from '@/lib/api'

type Pedido = {
  id: number
  numero_externo: string
  tipo?: string
  frete?: string
  pedidos_origem?: string[]
  nfs_documento?: string[]
  cliente: string
  conferido_em: string | null
  conferente_username: string | null
  separado_por_nome: string | null
  separador_nao_identificado: boolean
  qtd_itens: number
  duracao_conferencia: string | null
  transportadora?: string
  etiqueta_volume_em?: string | null
  etiqueta_bloqueio?: BloqueioEtiqueta | null
}

// Detalhe carregado ao abrir a linha: itens + volumes (itens por volume desde 2026-11-06)
type Detalhe = { itens: ItemDoc[]; volumes: VolumeDoc[] }

type Paginado = { count: number; next: string | null; results: Pedido[] }

/** Bloqueio do botão Etiqueta: vem do backend; APK contra backend antigo cai na regra da transportadora */
function bloqueioEtiqueta(p: { etiqueta_bloqueio?: BloqueioEtiqueta | null; transportadora?: string }): BloqueioEtiqueta | null {
  if (p.etiqueta_bloqueio !== undefined) return p.etiqueta_bloqueio
  return p.transportadora ? null : { codigo: 'sem_transportadora', mensagem: 'sem transportadora no Senior' }
}

function formatarData(iso: string | null): string {
  if (!iso) return ''
  return new Date(iso).toLocaleString('pt-BR', {
    day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
  })
}

export default function Conferidos() {
  const insets = useSafeAreaInsets()
  const [pedidos, setPedidos] = useState<Pedido[]>([])
  const [count, setCount] = useState(0)
  const [proximaPagina, setProximaPagina] = useState<number | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [carregandoMais, setCarregandoMais] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [busca, setBusca] = useState('')
  // '' | 'com' | 'sem' — separar o que já pode sair do que ainda espera transportadora (2026-11-09)
  const [transportadora, setTransportadora] = useState<'' | 'com' | 'sem'>('')
  const transportadoraRef = useRef<'' | 'com' | 'sem'>('')
  // '' | 'nao_impressa' — só o que ainda não teve etiqueta de volume impressa (2026-11-26)
  const [etiqueta, setEtiqueta] = useState<'' | 'nao_impressa'>('')
  const etiquetaRef = useRef<'' | 'nao_impressa'>('')
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const buscaAtivaRef = useRef('')

  // Acordeão
  const [expandidos, setExpandidos] = useState<Set<number>>(new Set())
  const [itensCache, setItensCache] = useState<Record<number, Detalhe>>({})
  const [carregandoItens, setCarregandoItens] = useState<Set<number>>(new Set())
  // Etiqueta de volume: pedido cujo seletor de impressora está aberto
  const [pedidoImprimir, setPedidoImprimir] = useState<number | null>(null)

  const carregar = useCallback(async (search: string, page = 1, append = false) => {
    if (page === 1 && !append) setCarregando(true)
    else setCarregandoMais(true)
    buscaAtivaRef.current = search
    try {
      const data: Paginado | Pedido[] = await supervisorApi.listarConferidos({
        search, page, transportadora: transportadoraRef.current || undefined,
        etiqueta: etiquetaRef.current || undefined,
      })
      if (Array.isArray(data)) {
        setPedidos(data); setCount(data.length); setProximaPagina(null)
      } else {
        setPedidos((prev) => {
          if (!append) return data.results
          const vistos = new Set(prev.map((p) => p.id))
          return [...prev, ...data.results.filter((p) => !vistos.has(p.id))]
        })
        setCount(data.count); setProximaPagina(data.next ? page + 1 : null)
      }
    } finally {
      setCarregando(false); setCarregandoMais(false); setRefreshing(false)
    }
  }, [])

  useEffect(() => { carregar('', 1, false) }, [carregar])

  useEffect(() => {
    transportadoraRef.current = transportadora
    etiquetaRef.current = etiqueta
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => carregar(busca, 1, false), 300)
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current) }
  }, [busca, transportadora, etiqueta, carregar])

  async function alternarExpansao(id: number) {
    setExpandidos((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
    if (!itensCache[id] && !carregandoItens.has(id)) {
      setCarregandoItens((prev) => new Set(prev).add(id))
      try {
        const data = await pedidosApi.buscar(id)
        setItensCache((prev) => ({ ...prev, [id]: { itens: data.itens ?? [], volumes: data.volumes ?? [] } }))
      } catch {
        setItensCache((prev) => ({ ...prev, [id]: { itens: [], volumes: [] } }))
      } finally {
        setCarregandoItens((prev) => {
          const next = new Set(prev)
          next.delete(id)
          return next
        })
      }
    }
  }

  return (
    <SafeAreaView edges={['top']} className="flex-1 bg-surface-bg">
      <Header title="Conferidos" />
      <SupervisorNav />

      <View className="px-4 pt-3 pb-2 gap-2">
        <Text className="text-sm text-ink-muted">Pedidos concluídos pelos conferentes</Text>
        <TextInput
          value={busca}
          onChangeText={setBusca}
          placeholder="Buscar por pedido, NF ou cliente"
          placeholderTextColor="#52525b"
          className="h-11 px-3 bg-surface-card border border-surface-border rounded-lg text-ink"
        />
        <FiltroChips
          valor={transportadora}
          onChange={(v) => setTransportadora(v as '' | 'com' | 'sem')}
          opcoes={[['', 'Todos'], ['com', 'Com transp.'], ['sem', 'Sem transp.']]}
        />
        <FiltroChips
          valor={etiqueta}
          onChange={(v) => setEtiqueta(v as '' | 'nao_impressa')}
          opcoes={[['', 'Etiqueta: todas'], ['nao_impressa', 'Não impressa']]}
        />
      </View>

      {carregando && pedidos.length === 0 ? (
        <View className="flex-1 items-center justify-center">
          <ActivityIndicator size="large" color="#a1a1aa" />
        </View>
      ) : (
        <FlatList
          data={pedidos}
          style={{ opacity: carregando ? 0.45 : 1 }}
          pointerEvents={carregando ? 'none' : 'auto'}
          keyExtractor={(p) => String(p.id)}
          contentContainerStyle={{
            paddingHorizontal: 16,
            paddingBottom: insets.bottom + 16,
            gap: 8,
          }}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => { setRefreshing(true); carregar(buscaAtivaRef.current, 1, false) }}
              tintColor="#a1a1aa"
            />
          }
          ListHeaderComponent={
            <CabecalhoLista carregando={carregando} exibidos={pedidos.length} total={count} />
          }
          ListEmptyComponent={
            buscaAtivaRef.current ? (
              <View className="py-4">
                <Text className="text-ink-subtle text-center">Nada encontrado para “{buscaAtivaRef.current}” nesta lista.</Text>
                <OndeEsta busca={buscaAtivaRef.current} lista="conferidos" />
              </View>
            ) : (
              <Text className="text-ink-subtle text-center py-12">Nenhum pedido conferido.</Text>
            )
          }
          ListFooterComponent={
            proximaPagina ? (
              <Pressable
                onPress={() => carregar(buscaAtivaRef.current, proximaPagina, true)}
                disabled={carregandoMais}
                className="bg-surface-card border border-surface-border rounded-xl py-3 mt-3 items-center"
              >
                <Text className="text-ink text-sm font-medium">
                  {carregandoMais ? 'Carregando…' : `Carregar mais (${count - pedidos.length} restantes)`}
                </Text>
              </Pressable>
            ) : null
          }
          renderItem={({ item: p }) => {
            const aberto = expandidos.has(p.id)
            const detalhe = itensCache[p.id]
            const carregandoEsse = carregandoItens.has(p.id)
            return (
              <View className="bg-surface-card border border-surface-border rounded-xl overflow-hidden">
                <Pressable
                  onPress={() => alternarExpansao(p.id)}
                  className="px-4 py-3 active:bg-surface-elev"
                >
                  <View className="flex-row items-start gap-3">
                    <View className="flex-1">
                      <View className="flex-row items-center gap-2 flex-wrap">
                        <Text className="font-bold text-ink">{p.numero_externo}</Text>
                        <DocBadges tipo={p.tipo} frete={p.frete} origem={p.pedidos_origem} nfs={p.nfs_documento} />
                        <View className="bg-emerald-500/15 px-2 py-0.5 rounded-full">
                          <Text className="text-xs text-emerald-300 font-medium">Conferido</Text>
                        </View>
                      </View>
                      <Text className="text-sm text-ink-muted" numberOfLines={1}>
                        {p.cliente || '—'}{p.transportadora ? ` · ${p.transportadora}` : ''}
                      </Text>
                      <Text className="text-xs text-ink-subtle mt-1">
                        {p.conferido_em ? `${formatarData(p.conferido_em)} · ` : ''}
                        {p.conferente_username
                          ? <>por <Text className="text-ink">{p.conferente_username}</Text></>
                          : 'sem conferente'}
                        {p.separado_por_nome ? (
                          <>
                            {' · '}separado por{' '}
                            <Text className={p.separador_nao_identificado ? 'text-amber-300' : 'text-ink'}>
                              {p.separado_por_nome}
                            </Text>
                          </>
                        ) : null}
                        {' · '}
                        {p.qtd_itens} {p.qtd_itens === 1 ? 'item' : 'itens'}
                        {p.duracao_conferencia ? (
                          <> · em <Text className="text-ink">{p.duracao_conferencia}</Text></>
                        ) : null}
                      </Text>
                    </View>
                    <Text className="text-ink-subtle text-base">{aberto ? '▾' : '▸'}</Text>
                  </View>
                </Pressable>

                {/* Etiqueta de volume (ponto 7): imprime/reimprime; o backend diz se pode
                    (transportadora e, se configurado, NF emitida) em `etiqueta_bloqueio` */}
                <View className="flex-row items-center justify-between px-4 pb-3 -mt-1">
                  <Text className="text-xs text-ink-subtle">
                    {bloqueioEtiqueta(p)?.codigo === 'em_cotacao'
                      ? 'a transportadora vai mudar — etiqueta segura'
                      : p.etiqueta_volume_em
                      ? `etiqueta impressa ${formatarData(p.etiqueta_volume_em)}`
                      : bloqueioEtiqueta(p) ? `${rotuloBloqueio(bloqueioEtiqueta(p))} — etiqueta aguardando` : 'etiqueta não impressa'}
                  </Text>
                  <Pressable
                    onPress={() => setPedidoImprimir(p.id)}
                    disabled={!!bloqueioEtiqueta(p)}
                    className={`h-10 px-3 rounded-lg border items-center justify-center ${
                      bloqueioEtiqueta(p)?.codigo === 'volumes_divergentes' ? 'border-amber-500/60 bg-amber-500/15'
                        // Em cotação de frete (2026-11-26): situação da nota, em azul-claro
                        : bloqueioEtiqueta(p)?.codigo === 'em_cotacao' ? 'border-sky-500/60 bg-sky-500/15'
                        : bloqueioEtiqueta(p) ? 'border-surface-border opacity-40'
                        : p.etiqueta_volume_em ? 'border-surface-border bg-surface-card'
                        : 'border-emerald-500/40 bg-emerald-500/15'
                    }`}
                  >
                    {/* Volumes ≠ NF em âmbar (2026-11-17): precisa de ação (Corrigir NF no web) */}
                    <Text className={`text-sm font-semibold ${
                      bloqueioEtiqueta(p)?.codigo === 'volumes_divergentes' ? 'text-amber-300'
                        : bloqueioEtiqueta(p)?.codigo === 'em_cotacao' ? 'text-sky-300'
                        : p.etiqueta_volume_em || bloqueioEtiqueta(p) ? 'text-ink-muted' : 'text-emerald-300'
                    }`}>
                      {bloqueioEtiqueta(p)?.codigo === 'volumes_divergentes' ? 'Volumes ≠ NF'
                        : bloqueioEtiqueta(p)?.codigo === 'em_cotacao' ? 'EM COTAÇÃO'
                        : p.etiqueta_volume_em ? 'Reimprimir' : 'Etiqueta'}
                    </Text>
                  </Pressable>
                </View>

                {aberto ? (
                  <View className="bg-emerald-500/10 border-t border-emerald-500/30 border-l-4 border-l-emerald-500 pl-6 pr-4 py-3">
                    {carregandoEsse && !detalhe ? (
                      <Text className="text-xs text-ink-subtle italic">Carregando itens…</Text>
                    ) : (
                      <ItensPorVolume itens={detalhe?.itens ?? []} volumes={detalhe?.volumes ?? []} mostrarEmbalagem />
                    )}
                  </View>
                ) : null}
              </View>
            )
          }}
        />
      )}

      <EscolherImpressora
        visible={pedidoImprimir !== null}
        pedidoId={pedidoImprimir}
        reimpressao={!!pedidos.find((x) => x.id === pedidoImprimir)?.etiqueta_volume_em}
        onClose={() => setPedidoImprimir(null)}
        onImpresso={() => carregar(buscaAtivaRef.current, 1, false)}
      />
    </SafeAreaView>
  )
}

function FiltroChips({
  valor, onChange, opcoes,
}: {
  valor: string
  onChange: (v: string) => void
  opcoes: [string, string][]
}) {
  return (
    <View className="flex-row self-start rounded-lg border border-surface-border overflow-hidden">
      {opcoes.map(([v, label]) => (
        <Pressable
          key={v}
          onPress={() => onChange(v)}
          className={`px-3 h-11 items-center justify-center ${
            valor === v ? 'bg-emerald-600' : 'bg-surface-card active:bg-surface-elev'
          }`}
        >
          <Text className={`text-sm ${valor === v ? 'text-white font-semibold' : 'text-ink-muted'}`}>
            {label}
          </Text>
        </Pressable>
      ))}
    </View>
  )
}
