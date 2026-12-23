'use client'
import { DocBadges } from '@/components/ui/DocBadges'
import { useEffect, useRef, useState, useCallback, type ReactNode } from 'react'
import { useRouter, useParams } from 'next/navigation'
import { conferenciaApi, separadoresApi, SeparadorLiberado, type VereditoEtiqueta } from '@/lib/api'
import { CameraScanner } from '@/components/CameraScanner'
import { useDialog } from '@/components/Dialog'
import { useToast } from '@/components/Toast'
import { MoverLancamentos } from '@/components/pedidos/MoverLancamentos'
import { EscolherImpressoraEtiqueta } from '@/components/etiquetas/EscolherImpressoraEtiqueta'
import { EscolherEmbalagem } from '@/components/pedidos/EscolherEmbalagem'
import { tituloConferente } from '@/components/pedidos/ItensPorVolume'
import { sugerirEmbalagem, useEmbalagens, type Embalagem } from '@/lib/embalagem'

// -----------------------------------------------------------------------------
// Tipos
// -----------------------------------------------------------------------------

type ItemPedido = {
  id: number
  sku: string
  descricao: string
  ean: string
  /** Barras erradas da fábrica cadastradas como alternativas do EAN (2026-11-17) */
  codigos_alternativos?: string[]
  qtd_pedida: number
  qtd_separada: number
  status: 'ok' | 'cancelado' | 'falta'
  /** Embalagem da derivação no Senior (E075DER.CODEMB) — vem marcada ao abrir volume */
  codemb?: number | null
}

/** O código bipado é deste item? EAN e SKU exatos, ou uma barra errada cadastrada para o EAN. */
function codigoDoItem(i: ItemPedido, cod: string) {
  return i.ean === cod || i.sku === cod || (i.codigos_alternativos ?? []).includes(cod)
}

type VolumeItem = {
  id: number
  pedido_item_id: number
  qtd: number
  criado_em: string
}

type Volume = {
  id: number
  tipo: 'caixa' | 'fardo' | 'outro'
  identificador: string
  op?: string
  embalagem?: Embalagem | null
  criado_em: string
  fechado_em: string | null
  itens: VolumeItem[]
}

type Pedido = {
  id: number
  numero_externo: string
  tipo?: string
  frete?: string
  cliente: string
  status: 'atribuido' | 'conferindo' | 'conferido' | 'nao_conforme' | 'cancelado' | 'devolucao' | 'conferido_fora'
  cancelado_em?: string | null
  devolucao_motivo?: string
  conferido_fora_motivo?: string
  transferido_para_id?: number | null
  qtd_itens: number
  percent_conferido: number
  estimativa_caixas?: EstimativaCaixas | null
  // Nota já num embarque do Senior (2026-11-24) — só aviso; a conferência segue normal
  embarque?: { numero: string; placa: string; motorista: string; embarcado_em: string | null } | null
  separado_por: { id: number; nome: string; apelido: string } | null
  separador_nao_identificado: boolean
  itens: ItemPedido[]
  volumes: Volume[]
}

// soma(qtd × medidas da derivação no Senior) / caixa padrão — calculada no backend
type EstimativaCaixas = { caixas: number; itens_sem_medida: number }
// devolvido pelo bipar só na leitura que fez a caixa passar de 1 caixa padrão
type CaixaCheia = { ocupacao: number }

type FlashTipo = 'ok' | 'erro' | 'aviso' | 'divergente' | 'excesso' | null

// A OP recém-lida (ou recém-avisada como já lida) fica calada este tempo: a etiqueta continua
// na mira e o leitor a relê a cada segundo.
const SEGURA_OP_LIDA_MS = 5000

type DivergenciaFardo = {
  codpro: string
  tam: string
  qtd: number
  restante: number
  motivo: 'excede' | 'fora_do_documento' | 'outro_fardo'
  fardo?: string
  fardo_derivacoes?: string[]
  documento_pede?: string[]
}

function textoDivergencia(d: DivergenciaFardo) {
  // a barra é a mesma em G1 e G2: a OP é de um fardo e o documento pede o outro
  if (d.motivo === 'outro_fardo') {
    return `${d.codpro} ${d.tam}: esta OP é do fardo ${d.fardo} (${(d.fardo_derivacoes ?? []).join(', ')}) — o documento pede ${(d.documento_pede ?? []).join(', ')}`
  }
  return `${d.codpro} ${d.tam}: ${d.qtd} na OP — ${
    d.motivo === 'excede' ? `faltam só ${d.restante}` : 'não é deste documento'
  }`
}


// Multiplicadores do botão Qtd (fixos, pedido do usuário em 2026-11-20)
const MULTIPLICADORES = [2, 3, 4, 6, 12] as const

const MOTIVOS = [
  { valor: 'divergencia_qtd', label: 'Divergência de quantidade' },
  { valor: 'produto_errado', label: 'Produto errado' },
  { valor: 'item_ausente', label: 'Item ausente (não conseguiu bipar)' },
]

// -----------------------------------------------------------------------------
// Utilidades
// -----------------------------------------------------------------------------

function playBeep(freq: number, durMs: number, type: OscillatorType = 'sine') {
  try {
    const ctx = new AudioContext()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.frequency.value = freq
    osc.type = type
    gain.gain.setValueAtTime(0.3, ctx.currentTime)
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + durMs / 1000)
    osc.start(ctx.currentTime)
    osc.stop(ctx.currentTime + durMs / 1000)
  } catch {}
}

// 409 `pedido_cancelado`: o servidor bloqueou porque o documento foi cancelado no
// Senior. Quem detecta é o beat; a tela descobre aqui ou no polling do detalhe.
function foiCancelado(err: unknown) {
  const e = err as { response?: { status?: number; data?: { resultado?: string } } }
  // `pedido_devolucao` (2026-12-01): nota marcada para devolução no Separa — mesmo tratamento
  return e?.response?.status === 409
    && ['pedido_cancelado', 'pedido_devolucao', 'pedido_conferido_fora'].includes(e?.response?.data?.resultado ?? '')
}

function formatTimer(s: number) {
  const m = Math.floor(s / 60)
  return `${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

// -----------------------------------------------------------------------------
// Página
// -----------------------------------------------------------------------------

export default function ConferenciaPedidoPage() {
  const router = useRouter()
  const params = useParams()
  const pedidoId = Number(params.id)
  const dialog = useDialog()
  const toast = useToast()
  // Janela "Onde imprimir?" da etiqueta do marketplace ao concluir (2026-12-23)
  const [perguntaImpressora, setPerguntaImpressora] = useState<{ nome: string; fechar: () => void } | null>(null)

  const [pedido, setPedido] = useState<Pedido | null>(null)
  const [loading, setLoading] = useState(true)
  const [segundos, setSegundos] = useState(0)
  const [erroGlobal, setErroGlobal] = useState('')

  const [modalNovoVolume, setModalNovoVolume] = useState(false)
  // Embalagem do produto bipado sem volume aberto — vem marcada no "Novo volume" (2026-12-01)
  const [embalagemPreferida, setEmbalagemPreferida] = useState<number | null>(null)
  // Bipou sem volume aberto: aviso dentro da própria janela "Novo volume"
  const [avisoNovoVolume, setAvisoNovoVolume] = useState('')
  const [modalNaoConforme, setModalNaoConforme] = useState(false)
  const [modalConcluir, setModalConcluir] = useState(false)
  const [itemSelecionado, setItemSelecionado] = useState<ItemPedido | null>(null)
  const [codigoInicial, setCodigoInicial] = useState('')

  // Scanner sempre focado quando nenhum modal está aberto
  const scanRef = useRef<HTMLInputElement>(null)
  const [scanValue, setScanValue] = useState('')
  const [scanFlash, setScanFlash] = useState<FlashTipo>(null)
  const [cameraAberta, setCameraAberta] = useState(false)

  // Bipagem de 1 em 1 (2026-11-05, pedido do Sup. Pátio): a leitura registra 1 unidade
  // direto. O botão "Qtd" da barra arma só a PRÓXIMA leitura para abrir o modal de
  // quantidade (caixa fechada); depois volta sozinho para 1 em 1. Tocar no item da lista
  // continua abrindo o modal.
  // Multiplicador (2026-11-20, pedido do usuário): cada toque no botão avança um passo —
  // desligado → Qtd (modal na próxima leitura, como antes) → ×2 → ×3 → ×4 → ×6 → ×12 → desligado.
  // Com multiplicador cada leitura lança N direto, sem modal, e ele FICA ligado até tocar de
  // novo; desliga sozinho ao trocar de volume (e ao sair da tela, porque o estado é local).
  const [passoQtd, setPassoQtd] = useState(0)
  const qtdArmada = passoQtd === 1
  const multiplicador = passoQtd >= 2 ? MULTIPLICADORES[passoQtd - 2] : 1
  const setQtdArmada = (v: boolean) => setPassoQtd(v ? 1 : 0)
  // Leituras seguidas vão em fila e cada uma olha o pedido mais novo — sem isso duas
  // bipadas rápidas do último item pendente passariam pela checagem local.
  const pedidoRef = useRef<Pedido | null>(null)
  const filaBip = useRef<Promise<void>>(Promise.resolve())
  // Leitura em voo (2026-11-18): códigos cuja leitura ainda não voltou do servidor, e até
  // quando cada código fica bloqueado depois da resposta. Com a rede lenta o conferente
  // ficava mirando a mesma barra achando que não leu; os 3 s do leitor/câmera venciam antes
  // da resposta e a peça entrava duas vezes. Agora: aviso "Lido … registrando…" na hora da
  // leitura, e o mesmo código só vale de novo depois da resposta + INTERVALO_REPETIR_MS.
  const emVoo = useRef<Set<string>>(new Set())
  const bloqueioCodigo = useRef<Map<string, number>>(new Map())
  // OP no servidor (2026-12-04): em 3 dias de produção, 121 de 300 OPs conferidas levaram em
  // seguida um "Esta OP já foi lida" vermelho — o leitor continua na mira da etiqueta, relê a
  // mesma OP 1 s depois e o aviso cobria o verde do volume conferido. Agora: enquanto a OP não
  // volta do servidor nenhuma leitura entra; a OP recém-lida (ou recém-avisada) fica calada por
  // SEGURA_OP_LIDA_MS; e "já lida" é aviso (âmbar), não erro.
  const opEmVoo = useRef<string | null>(null)
  const opCalada = useRef<Map<string, number>>(new Map())
  // 3 s → 1 s em 2026-11-20 (pedido do usuário): o conferente esperava demais entre peças iguais
  const INTERVALO_REPETIR_MS = 1000
  const recargaTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const flashTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Apontamento "separado por" (DESIGN.md §2)
  const [liberados, setLiberados] = useState<SeparadorLiberado[]>([])
  const [apontamento, setApontamento] = useState<number | 'nao_identificado' | null>(null)
  const [modalSeparadoPor, setModalSeparadoPor] = useState(false)

  // -------------------------------------------------------------------------
  // Carregamento e timer
  // -------------------------------------------------------------------------

  const carregar = useCallback(async (silencioso = false) => {
    try {
      const data: Pedido = await conferenciaApi.detalhe(pedidoId)
      setPedido(data)
    } catch {
      // No polling, uma falha de rede passageira não vira aviso na tela
      if (!silencioso) setErroGlobal('Erro ao carregar pedido')
    } finally {
      setLoading(false)
    }
  }, [pedidoId])

  useEffect(() => { carregar() }, [carregar])
  useEffect(() => { pedidoRef.current = pedido }, [pedido])

  useEffect(() => {
    const t = setInterval(() => setSegundos((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [])

  // Polling do detalhe: é por aqui que a tela descobre um cancelamento no Senior
  // (o beat marca o pedido a cada 60 s). Sem WebSocket de propósito — ver docs.
  const cancelado = pedido?.status === 'cancelado' || pedido?.status === 'devolucao' || pedido?.status === 'conferido_fora'
  useEffect(() => {
    if (loading || cancelado) return
    const t = setInterval(() => carregar(true), 15_000)
    return () => clearInterval(t)
  }, [loading, cancelado, carregar])

  // Qualquer ação recusada por cancelamento: recarrega (o status vira `cancelado`
  // e a tela troca pelo bloqueio). Devolve true se tratou.
  const tratarCancelado = async (err: unknown) => {
    if (!foiCancelado(err)) return false
    await carregar()
    return true
  }

  // Lista de separadores liberados hoje — usada no iniciar e no modal de troca
  useEffect(() => {
    if (pedido?.status === 'atribuido' || modalSeparadoPor) {
      separadoresApi.liberados().then(setLiberados).catch(() => setLiberados([]))
    }
  }, [pedido?.status, modalSeparadoPor])

  // -------------------------------------------------------------------------
  // Volume ativo = último volume criado e não fechado
  // -------------------------------------------------------------------------

  const volumes = pedido?.volumes ?? []
  const [ativoIdManual, setAtivoIdManual] = useState<number | null>(null)
  const [moverAberto, setMoverAberto] = useState(false)
  // Volume ativo: o que o conferente escolheu manualmente (se ainda válido),
  // senão fallback pro último volume aberto.
  const volumeAtivo =
    (ativoIdManual !== null
      ? volumes.find((v) => v.id === ativoIdManual && !v.fechado_em)
      : null)
    ?? [...volumes].reverse().find((v) => !v.fechado_em)
    ?? null
  // trocou de volume → multiplicador desliga (um ×12 esquecido ligado seria erro grande)
  const volumeAtivoId = volumeAtivo?.id ?? null
  const volumeMultRef = useRef<number | null>(null)
  useEffect(() => {
    if (volumeMultRef.current !== null && volumeMultRef.current !== volumeAtivoId) {
      setPassoQtd((p) => (p >= 2 ? 0 : p))
    }
    volumeMultRef.current = volumeAtivoId
  }, [volumeAtivoId])

  const totalPedido = pedido?.itens.reduce(
    (s, i) => s + (i.status === 'ok' ? i.qtd_pedida : 0), 0,
  ) ?? 0
  const totalConferido = pedido?.itens.reduce(
    (s, i) => s + (i.status === 'ok' ? i.qtd_separada : 0), 0,
  ) ?? 0
  const percent = totalPedido ? Math.round(totalConferido / totalPedido * 1000) / 10 : 0
  const tudo100 = pedido && totalPedido > 0 && totalConferido >= totalPedido

  // -------------------------------------------------------------------------
  // Ações
  // -------------------------------------------------------------------------

  const iniciar = async () => {
    if (apontamento === null) return
    try {
      await conferenciaApi.iniciar(
        pedidoId,
        apontamento === 'nao_identificado'
          ? { nao_identificado: true }
          : { separado_por: apontamento },
      )
      setErroGlobal('')
      await carregar()
    } catch (err: unknown) {
      if (await tratarCancelado(err)) return
      const msg = (err as { response?: { data?: { erro?: string } } })?.response?.data?.erro
      setErroGlobal(msg ?? 'Erro ao iniciar conferência')
    }
  }

  const aoAlterarSeparadoPor = async (valor: number | 'nao_identificado') => {
    setModalSeparadoPor(false)
    try {
      await conferenciaApi.alterarSeparadoPor(
        pedidoId,
        valor === 'nao_identificado' ? { nao_identificado: true } : { separado_por: valor },
      )
      await carregar()
    } catch (err: unknown) {
      if (await tratarCancelado(err)) return
      const msg = (err as { response?: { data?: { erro?: string } } })?.response?.data?.erro
      setErroGlobal(msg ?? 'Erro ao alterar o apontamento')
    }
  }

  const abrirNovoVolume = (preferida: number | null = null, aviso = '') => {
    setEmbalagemPreferida(preferida)
    setAvisoNovoVolume(aviso)
    setModalNovoVolume(true)
  }

  const aoCriarVolume = async (embalagem: number) => {
    setModalNovoVolume(false)
    try {
      await conferenciaApi.criarVolume(pedidoId, embalagem)
      await carregar()
    } catch (err: unknown) {
      if (await tratarCancelado(err)) return
      const msg = (err as { response?: { data?: { erro?: string } } })?.response?.data?.erro
      setErroGlobal(msg ?? 'Erro ao criar volume')
    }
  }

  const aoConcluir = async (sobras: { item_id: number; qtd: number }[]) => {
    setModalConcluir(false)
    try {
      const res = await conferenciaApi.concluir(pedidoId, sobras)
      if (res.aguardando_fechamento) {
        await dialog.alert({
          title: 'Sobra registrada',
          message: 'O pedido ficou aguardando o fechamento do Supervisor de Pátio.',
          variant: 'info',
        })
      } else if (res.etiqueta) {
        await avisarEtiqueta(res.etiqueta as VereditoEtiqueta)
      }
      router.replace('/conferencia')
    } catch (err: unknown) {
      if (await tratarCancelado(err)) return
      const msg = (err as { response?: { data?: { erro?: string } } })?.response?.data?.erro
      await dialog.alert({
        title: 'Erro ao concluir',
        message: msg ?? 'Não foi possível concluir a conferência.',
        variant: 'danger',
      })
    }
  }

  // Etiqueta de volume (ponto 7): o que aconteceu com a impressão automática
  const avisarEtiqueta = async (e: VereditoEtiqueta) => {
    const vols = `${e.qtd_volumes} volume(s)`
    // Nota do e-commerce (2026-12-23): a etiqueta é a do marketplace, uma por pedido
    if (e.marketplace) {
      const nome = e.marketplace_label || 'marketplace'
      if (e.resultado === 'enfileirada') {
        toast.ok('Etiqueta enviada', { detalhe: `Etiqueta da ${nome} → ${e.impressora}. Cole na embalagem.`, duracao: 5000 })
      } else if (e.resultado === 'desligada') {
        // sem impressora própria: pergunta onde imprimir e só segue quando a janela fecha
        await new Promise<void>((resolve) => setPerguntaImpressora({ nome, fechar: resolve }))
        setPerguntaImpressora(null)
      } else if (e.resultado === 'etiqueta_sem_zpl' || e.resultado === 'erro') {
        await dialog.alert({
          title: 'Etiqueta não impressa',
          message: `${e.mensagem ?? 'Não foi possível enviar a etiqueta do marketplace para a impressora.'} Avise o supervisor.`,
          variant: 'danger',
        })
      }
      return
    }
    if (e.resultado === 'enfileirada') {
      // 2026-11-26: só avisa, sem botão — a etiqueta saiu sozinha na impressora do conferente
      toast.ok('Etiquetas enviadas', { detalhe: `${vols} → ${e.impressora}. Cole uma em cada caixa.`, duracao: 5000 })
      return
    }
    if (e.resultado === 'sem_transportadora') {
      await dialog.alert({
        title: 'Etiqueta pendente',
        message: 'O documento ainda não tem transportadora no Senior. A etiqueta sai sozinha quando ela chegar (Gestão → Etiquetas).',
        variant: 'warning',
      })
      return
    }
    if (e.resultado === 'sem_nf') {
      await dialog.alert({
        title: 'Etiqueta pendente',
        message: 'O pedido ainda não foi faturado. A etiqueta sai sozinha quando a nota fiscal for emitida no Senior (Gestão → Etiquetas).',
        variant: 'warning',
      })
      return
    }
    if (e.resultado === 'volumes_divergentes') {
      await dialog.alert(e.carta_automatica ? {
        // 2026-11-26: a carta dos volumes sai sozinha, em segundo plano
        title: 'Ajustando os volumes da nota',
        message: 'A quantidade de volumes é diferente da nota fiscal. A carta de correção está sendo gerada automaticamente; em instantes a etiqueta pode ser impressa em Gestão → Conferidos.',
        variant: 'info',
      } : {
        title: 'Volumes diferentes da NF',
        message: `${e.mensagem ?? 'A quantidade de volumes não bate com a nota fiscal.'} A etiqueta sai sozinha depois da carta de correção (Gestão → Cartas de correção).`,
        variant: 'warning',
      })
      return
    }
    if (e.resultado === 'em_cotacao') {
      await dialog.alert({
        title: 'Nota em cotação',
        message: 'A transportadora desta nota ainda vai mudar. A etiqueta não sai agora — o supervisor imprime quando a cotação terminar.',
        variant: 'info',
      })
      return
    }
    if (e.resultado === 'sem_impressora_padrao' || e.resultado === 'desligada') {
      const abrir = await dialog.confirm({
        title: 'Imprimir etiquetas?',
        message: `${vols} conferido(s). Nenhuma impressora padrão configurada — abrir a etiqueta para imprimir pelo navegador?`,
        confirmText: 'Abrir etiqueta',
        cancelText: 'Depois',
        variant: 'question',
      })
      if (abrir) window.open(`/etiquetas/${pedidoId}`, '_blank', 'noopener')
      return
    }
    if (e.resultado === 'erro') {
      await dialog.alert({
        title: 'Etiqueta não enviada',
        message: e.mensagem ?? 'Falha ao enviar para a impressora. O supervisor pode reimprimir em Gestão → Etiquetas.',
        variant: 'danger',
      })
    }
  }

  const aoMarcarNaoConforme = async (motivo: string, detalhe: string) => {
    setModalNaoConforme(false)
    try {
      await conferenciaApi.marcarNaoConforme(pedidoId, motivo, detalhe)
      router.replace('/conferencia')
    } catch (err: unknown) {
      if (await tratarCancelado(err)) return
      setErroGlobal('Erro ao marcar como não conforme')
    }
  }

  const aoRemoverItem = async (volumeId: number, volumeItemId: number) => {
    if (!pedido) return
    const vi = pedido.volumes
      .find((v) => v.id === volumeId)?.itens
      .find((x) => x.id === volumeItemId)
    const item = vi ? pedido.itens.find((i) => i.id === vi.pedido_item_id) : null
    const desc = item ? (item.descricao || item.sku) : 'item'
    const ok = await dialog.confirm({
      title: 'Remover lançamento?',
      message: `${desc} (${vi?.qtd}×) sairá deste volume. A quantidade volta pra fila e você pode bipar de novo.`,
      variant: 'warning',
      confirmText: 'Remover',
    })
    if (!ok) return
    try {
      await conferenciaApi.removerVolumeItem(pedidoId, volumeId, volumeItemId)
      await carregar()
    } catch (err: unknown) {
      if (await tratarCancelado(err)) return
      await dialog.alert({
        title: 'Erro',
        message: 'Não foi possível remover o lançamento.',
        variant: 'danger',
      })
    }
  }

  const aoRemoverVolume = async (volumeId: number) => {
    const fardo = pedido?.volumes.find((v) => v.id === volumeId)?.op
    const ok = await dialog.confirm(fardo ? {
      title: `Desfazer a OP ${fardo}?`,
      message: 'O volume da OP sai e as quantidades voltam para a fila. A OP pode ser lida de novo.',
      variant: 'danger',
      confirmText: 'Desfazer',
    } : {
      title: 'Apagar volume?',
      message: 'O volume será apagado. Só permitido se estiver vazio.',
      variant: 'danger',
      confirmText: 'Apagar',
    })
    if (!ok) return
    try {
      await conferenciaApi.removerVolume(pedidoId, volumeId)
      await carregar()
    } catch (e: unknown) {
      if (await tratarCancelado(e)) return
      const msg = (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro
      await dialog.alert({
        title: 'Erro',
        message: msg ?? 'Não foi possível apagar o volume.',
        variant: 'danger',
      })
    }
  }

  // Processa um código (vindo do input manual OU da câmera)
  const processarCodigo = (cod: string) => {
    if (!cod || !pedido) return
    if (opEmVoo.current) return   // uma OP está no servidor: espera a resposta

    if (ehOp(pedido, cod)) {
      if (qtdArmada) setQtdArmada(false)
      lerFardo(cod)
      return
    }

    if (!volumeAtivo) {
      // Sem volume aberto: abre o "Novo volume" com a embalagem do produto bipado marcada
      // (2026-12-01). Não lança nada — depois de abrir, bipa de novo.
      const item = itemPendente(pedido, cod)
      if (!item) {
        erroItemNaoPendente(cod)
        return
      }
      abrirNovoVolume(item.codemb ?? null, `Você bipou ${item.sku} sem volume aberto — nada foi lançado. Crie o volume e bipe de novo.`)
      return
    }

    if (!qtdArmada) {
      registrarUm(cod, volumeAtivo.id, multiplicador)
      return
    }
    const item = itemPendente(pedido, cod)
    setQtdArmada(false)
    if (item) {
      setCodigoInicial(cod)
      setItemSelecionado(item)
    } else {
      erroItemNaoPendente(cod)
    }
  }

  // OP do Sisplan: só dígitos, sem tamanho fixo (vai crescer), sempre menor que os 13 do EAN.
  // Código que é de algum item do documento nunca vira OP (SKU tem hífen, não colide).
  function ehOp(p: Pedido, cod: string) {
    return /^\d{1,12}$/.test(cod) && !p.itens.some((i) => codigoDoItem(i, cod))
  }

  // Com multiplicador, prefere o item (mesmo código em G1/G2) onde a quantidade inteira cabe
  function itemPendente(p: Pedido, cod: string, qtd = 1) {
    const pendentes = p.itens.filter(
      (i) => i.status === 'ok'
        && i.qtd_separada < i.qtd_pedida
        && codigoDoItem(i, cod),
    )
    return pendentes.find((i) => i.qtd_pedida - i.qtd_separada >= qtd) ?? pendentes[0]
  }

  function erroItemNaoPendente(cod: string) {
    // o servidor não vê esta recusa (o código é casado aqui): avisa para o painel de desempenho
    conferenciaApi.leituraRecusada(pedidoId, cod)
    erroScan(
      'Este código não é de nenhum item pendente',
      'O produto não é deste documento ou o item já está completo.',
      cod,
    )
  }

  // Volume fechado da fábrica (2026-11-05): a etiqueta traz a OP do Sisplan (só dígitos, menos de 13).
  // O backend compara a OP inteira com o que falta; bateu, cria um volume "OP N" já fechado —
  // caixa ou fardo conforme o produto (2026-11-09). Não bateu, não lança nada. Não precisa de volume aberto.
  function lerFardo(op: string) {
    // Já é um volume deste documento: nem vai ao servidor
    const jaLida = pedidoRef.current?.volumes.findIndex((v) => v.op != null && String(v.op) === op) ?? -1
    if (jaLida >= 0) {
      avisoOpJaLida(op, `É o Volume ${jaLida + 1} deste documento.`)
      return
    }
    const calada = opCalada.current.get(op)
    if (opEmVoo.current || (calada !== undefined && Date.now() < calada)) return
    opEmVoo.current = op
    toast.info(`Lendo OP ${op}`, { detalhe: 'conferindo o volume…', chave: 'leitor', duracao: 15000 })
    filaBip.current = filaBip.current.then(async () => {
      try {
        const r = await conferenciaApi.fardo(pedidoId, op)
        opCalada.current.set(op, Date.now() + SEGURA_OP_LIDA_MS)
        piscar('ok', 700)
        playBeep(880, 120); setTimeout(() => playBeep(1320, 120), 140)
        // O conferente vê "Volume N" (2026-12-01): o volume da OP entra no fim da lista
        const n = (pedidoRef.current?.volumes.length ?? 0) + 1
        toast.ok(`Volume ${n} conferido`, {
          detalhe: `OP ${op} · ${r.itens.length} item(ns) · ${r.pecas} peças — volume fechado`,
          chave: 'leitor',
        })
        await carregar(true)
      } catch (err: unknown) {
        if (await tratarCancelado(err)) return
        const e = err as { response?: { data?: { resultado?: string; erro?: string; numero?: string; mesmo_documento?: boolean; divergencias?: DivergenciaFardo[] } } }
        const d = e?.response?.data
        if (d?.resultado === 'fardo_divergente') {
          erroScan('OP não confere — nada foi lançado', <ul className="list-disc pl-4">{(d.divergencias ?? []).map((x, i) => <li key={i}>{textoDivergencia(x)}</li>)}</ul>, op, 12000)
        } else if (d?.resultado === 'op_ja_lida') {
          avisoOpJaLida(op, d.mesmo_documento ? 'Neste documento.' : d.numero ? `No documento ${d.numero}.` : (d.erro ?? ''))
        } else if (d?.resultado === 'op_nao_encontrada') {
          erroScan('OP não encontrada', 'Confira a etiqueta da caixa ou do fardo, ou confira peça a peça.', op)
        } else {
          erroScan('Não foi possível ler a OP', d?.erro ?? 'Tente de novo.', op)
        }
      } finally {
        opEmVoo.current = null
      }
    }).catch(() => { opEmVoo.current = null })
  }

  // OP já lida não é erro: é aviso (âmbar). Com a etiqueta ainda na mira o leitor relê a mesma
  // OP a cada segundo — a mesma OP só avisa de novo depois de SEGURA_OP_LIDA_MS.
  function avisoOpJaLida(op: string, detalhe: string) {
    const ate = opCalada.current.get(op)
    if (ate !== undefined && Date.now() < ate) return
    opCalada.current.set(op, Date.now() + SEGURA_OP_LIDA_MS)
    piscar('aviso', 1200)
    playBeep(520, 180)
    toast.aviso('Esta OP já foi lida', { detalhe, codigo: op, chave: 'leitor' })
  }

  // Leitura sem "Qtd" armado: 1 unidade (ou o multiplicador ligado) no volume ativo, sem modal
  function registrarUm(cod: string, volumeId: number, qtd = 1) {
    const ate = bloqueioCodigo.current.get(cod)
    if (emVoo.current.has(cod) || (ate !== undefined && Date.now() < ate)) return
    const itemLido = pedidoRef.current ? itemPendente(pedidoRef.current, cod, qtd) : null
    if (itemLido) {
      emVoo.current.add(cod)
      toast.info(`Lido ${itemLido.sku}${qtd > 1 ? ` ×${qtd}` : ''}`, { detalhe: 'registrando…', chave: 'leitor', duracao: 15000 })
    }
    filaBip.current = filaBip.current.then(async () => {
      const p = pedidoRef.current
      if (!p) { emVoo.current.delete(cod); return }
      const item = itemPendente(p, cod, qtd)
      if (!item) {
        emVoo.current.delete(cod)
        erroItemNaoPendente(cod)
        return
      }
      try {
        const r = await conferenciaApi.bipar(pedidoId, {
          item_id: item.id, qtd, codigo: cod, volume_id: volumeId,
        })
        const atual = pedidoRef.current ?? p
        const novo = {
          ...atual,
          itens: atual.itens.map((i) => (i.id === item.id ? { ...i, qtd_separada: r.qtd_separada } : i)),
        }
        pedidoRef.current = novo
        setPedido(novo)
        piscar('ok', 500)
        playBeep(880, 120)
        toast.ok(`+${qtd} ${item.sku}`, {
          detalhe: `${item.descricao ? `${item.descricao} · ` : ''}${r.qtd_separada} de ${r.qtd_pedida}${
            r.qtd_separada >= r.qtd_pedida ? ' — item completo' : ''
          }${r.codigo_alternativo ? ' · barra errada da fábrica (registrada)' : ''}`,
          chave: 'leitor',
          duracao: 2500,
        })
        if (r.caixa_cheia) avisarCaixaCheia(r.caixa_cheia)
        // os lançamentos do volume (com id para a lixeira) vêm do servidor; uma recarga
        // depois da rajada de leituras basta
        if (recargaTimer.current) clearTimeout(recargaTimer.current)
        recargaTimer.current = setTimeout(() => carregar(true), 700)
      } catch (err: unknown) {
        if (await tratarCancelado(err)) return
        const e = err as { response?: { status?: number; data?: { resultado?: string; erro?: string } } }
        if (e?.response?.status === 409 && e.response.data?.resultado === 'excesso') {
          const faltam = item.qtd_pedida - item.qtd_separada
          if (qtd > 1 && faltam > 0) {
            erroScan(
              `Passa do pedido — nada foi lançado`,
              `${item.sku}: faltam ${faltam} e o multiplicador ×${qtd} lançaria ${qtd}. Desligue ou troque o multiplicador, ou use Qtd.`,
              cod,
            )
          } else {
            erroScan('Este item já está completo', `${item.sku}: o pedido tem ${item.qtd_pedida}.`, cod)
          }
        } else {
          erroScan('A leitura não foi registrada', e?.response?.data?.erro ?? 'Bipe de novo.', cod)
        }
        await carregar(true)
      } finally {
        emVoo.current.delete(cod)
        bloqueioCodigo.current.set(cod, Date.now() + INTERVALO_REPETIR_MS)
      }
    }).catch(() => {})
  }

  // Caixa cheia (2026-11-23): a leitura que fez a caixa passar do volume da caixa padrão
  // (Configuracao volume_caixa). Diálogo com OK de propósito — toast passa despercebido.
  function avisarCaixaCheia(cc: CaixaCheia) {
    playBeep(660, 180)
    setTimeout(() => playBeep(660, 180), 250)
    setTimeout(() => playBeep(660, 400), 500)
    dialog.alert({
      title: '📦 Caixa cheia',
      message: `Pelas medidas do Senior, esta caixa já está com ${Math.round(cc.ocupacao * 100)}% do tamanho da caixa padrão. Feche esta caixa e abra uma nova em + Volume antes de continuar.`,
      variant: 'warning',
      confirmText: 'OK, entendi',
    })
  }

  function piscar(tipo: FlashTipo, ms: number) {
    setScanFlash(tipo)
    if (flashTimer.current) clearTimeout(flashTimer.current)
    flashTimer.current = setTimeout(() => setScanFlash(null), ms)
  }

  // Mensagem do leitor vai para o toast (grande, quebra linha); a barra só pisca vermelho.
  // Até 2026-11-05 ela aparecia no placeholder do campo e não dava para ler no coletor.
  function erroScan(titulo: string, detalhe: ReactNode, codigo: string, duracao?: number) {
    piscar('erro', 1200)
    playBeep(200, 300, 'sawtooth')
    toast.erro(titulo, { detalhe, codigo, chave: 'leitor', duracao })
  }

  const handleScan = () => {
    const cod = scanValue.trim()
    setScanValue('')
    processarCodigo(cod)
  }

  const handleCamera = (cod: string) => {
    setCameraAberta(false)
    processarCodigo(cod.trim())
  }

  // Re-foca o scanner principal sempre que sair de modal/iniciar
  useEffect(() => {
    if (loading) return
    const algumModal = itemSelecionado || modalNovoVolume || modalNaoConforme || modalSeparadoPor || modalConcluir || moverAberto
    if (!algumModal && pedido?.status === 'conferindo') {
      setTimeout(() => scanRef.current?.focus({ preventScroll: true }), 100)
    }
  }, [loading, itemSelecionado, modalNovoVolume, modalNaoConforme, moverAberto, pedido?.status])

  // -------------------------------------------------------------------------
  // Render
  // -------------------------------------------------------------------------

  if (loading) {
    return <div className="flex items-center justify-center min-h-screen text-gray-400">Carregando…</div>
  }
  if (!pedido) {
    return (
      <div className="flex items-center justify-center min-h-screen text-red-500 px-4 text-center">
        {erroGlobal || 'Pedido não encontrado.'}
      </div>
    )
  }

  // Estado: documento cancelado no Senior — bloqueio total, só volta à lista
  if (pedido.status === 'cancelado' || pedido.status === 'devolucao' || pedido.status === 'conferido_fora') {
    return <TelaCancelada pedido={pedido} onVoltar={() => router.replace('/conferencia')} />
  }

  // Estado: ainda não iniciou
  if (pedido.status === 'atribuido') {
    return (
      <div className="min-h-screen bg-surface-bg text-ink flex flex-col">
        <Header pedido={pedido} percent={0} segundos={segundos} onBack={() => router.back()} />
        <div className="flex-1 flex flex-col items-center justify-center px-4 py-8 text-center">
          <p className="text-lg font-semibold text-ink mb-1">Pronto para iniciar</p>
          <p className="text-sm text-ink-muted mb-6">
            {pedido.qtd_itens} {pedido.qtd_itens === 1 ? 'item' : 'itens'} · {totalPedido} unidade(s)
          </p>

          <AvisoEmbarque embarque={pedido.embarque} className="w-full max-w-md mb-3 text-left" />
          <AvisoCaixas estimativa={pedido.estimativa_caixas} className="w-full max-w-md mb-6 text-left" />

          <div className="w-full max-w-md text-left mb-6">
            <p className="text-sm font-semibold text-ink mb-2">Quem separou este pedido? *</p>
            <SeletorSeparadoPor
              liberados={liberados}
              valor={apontamento}
              onChange={setApontamento}
            />
          </div>

          {erroGlobal && (
            <p className="text-sm text-red-600 dark:text-red-400 mb-4">{erroGlobal}</p>
          )}

          <button
            onClick={iniciar}
            disabled={apontamento === null}
            className={`px-8 h-14 rounded-2xl font-bold text-base active:scale-[0.98] transition-all ${
              apontamento === null
                ? 'bg-surface-elev text-ink-subtle cursor-not-allowed'
                : 'bg-blue-600 hover:bg-blue-500 dark:bg-blue-500 dark:hover:bg-blue-400 text-white shadow-lg shadow-blue-500/30 dark:shadow-blue-500/20'
            }`}
          >
            Iniciar conferência
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col min-h-screen bg-surface-bg text-ink">
      <Header
        pedido={pedido}
        percent={percent}
        segundos={segundos}
        onBack={() => router.back()}
      />

      {/* Barra de progresso */}
      <div className="bg-surface-card px-4 pt-2 pb-3 border-b border-surface-border">
        <div className="h-3 bg-surface-elev rounded-full overflow-hidden">
          <div
            className={`h-full rounded-full transition-all duration-300 ${
              tudo100
                ? 'bg-emerald-500 shadow-[0_0_12px_rgb(16_185_129/0.5)]'
                : 'bg-blue-500 shadow-[0_0_12px_rgb(59_130_246/0.5)]'
            }`}
            style={{ width: `${percent}%` }}
          />
        </div>
        <p className="text-xs text-ink-subtle mt-1">
          {totalConferido} / {totalPedido} unidades · {volumes.length} volume(s)
        </p>
        <AvisoEmbarque embarque={pedido.embarque} className="mt-2" />
        <AvisoCaixas estimativa={pedido.estimativa_caixas} className="mt-2" />
        <div className="flex items-center gap-1 mt-0.5">
          <p className="text-xs text-ink-subtle">
            Separado por:{' '}
            {pedido.separador_nao_identificado ? (
              <span className="font-semibold text-amber-600 dark:text-amber-400">Não identificado</span>
            ) : pedido.separado_por ? (
              <span className="font-semibold">{pedido.separado_por.apelido || pedido.separado_por.nome}</span>
            ) : (
              '—'
            )}
          </p>
          {pedido.status === 'conferindo' && (
            <button
              onClick={() => setModalSeparadoPor(true)}
              className="text-xs text-blue-600 dark:text-blue-400 px-1.5 min-h-[28px]"
            >
              trocar
            </button>
          )}
        </div>
      </div>

      {/* Volumes — botão de novo volume + lista expansível */}
      <div className="bg-surface-card px-4 py-3 border-b border-surface-border flex items-center gap-3">
        <div className="flex-1 min-w-0">
          {volumeAtivo ? (
            <>
              <p className="text-xs text-ink-subtle uppercase tracking-wide">Volume atual</p>
              <p className="font-bold text-base truncate">
                {tituloConferente(volumes.indexOf(volumeAtivo))}
              </p>
              <p className="text-xs text-ink-muted">
                {volumeAtivo.itens.length} bipagem(ns) · {volumeAtivo.itens.reduce((s, i) => s + i.qtd, 0)} unidade(s)
              </p>
            </>
          ) : (
            <p className="text-sm text-ink-muted">Nenhum volume aberto — abra um, ou bipe a OP da caixa ou do fardo</p>
          )}
        </div>
        <button
          onClick={() => abrirNovoVolume()}
          className="bg-zinc-900 hover:bg-zinc-800 dark:bg-zinc-100 dark:hover:bg-zinc-300 text-white dark:text-zinc-900 px-4 h-12 rounded-xl text-sm font-semibold active:scale-[0.98] transition-all shrink-0"
        >
          + Volume
        </button>
      </div>

      {volumes.length > 0 && (
        <ListaVolumes
          volumes={volumes}
          itens={pedido.itens}
          ativoId={volumeAtivo?.id ?? null}
          permiteEdicao={pedido.status === 'conferindo'}
          onAtivar={setAtivoIdManual}
          onRemoverItem={aoRemoverItem}
          onRemoverVolume={aoRemoverVolume}
          onMover={() => setMoverAberto(true)}
        />
      )}

      {/* Mover lançamentos entre volumes durante a conferência (2026-11-20): esqueceu de abrir
          a caixa nova → marca o que vai para ela, sem apagar e bipar de novo */}
      {moverAberto && pedido.status === 'conferindo' && (
        <MoverLancamentos
          pedidoId={pedidoId}
          numero={pedido.numero_externo}
          itens={pedido.itens}
          volumes={volumes}
          mover={conferenciaApi.moverLancamentos}
          nomes="conferente"
          onFechar={() => setMoverAberto(false)}
          onMovido={async (r) => {
            setMoverAberto(false)
            setAtivoIdManual(r.destino_id)
            await carregar(true)
          }}
        />
      )}

      {/* Scanner principal — bipou, registra 1; com "Qtd" armado abre o modal de quantidade;
          OP de fardo (só dígitos, menos de 13) lança o fardo inteiro — por isso aparece mesmo sem volume aberto */}
      {pedido.status === 'conferindo' && (
        <div className="bg-surface-card px-4 py-3 border-b border-surface-border sticky top-14 z-10">
          <div
            className={`flex items-center gap-2 rounded-xl border-2 pl-3 pr-1 h-14 transition-all ${
              scanFlash === 'erro'
                ? 'border-red-500 bg-red-50 dark:bg-red-500/10'
                : scanFlash === 'ok'
                ? 'border-emerald-500 bg-zinc-900'
                : scanFlash === 'aviso'
                ? 'border-amber-400 bg-amber-50 dark:bg-amber-400/10'
                : qtdArmada
                ? 'border-amber-400 bg-zinc-900'
                : multiplicador > 1
                ? 'border-sky-400 bg-zinc-900'
                : 'border-zinc-900 bg-zinc-900 shadow-[0_0_24px_rgb(0_0_0/0.15)] dark:border-zinc-700 dark:shadow-[0_0_24px_rgb(59_130_246/0.15)]'
            }`}
          >
            <span className={`text-lg shrink-0 ${scanFlash === 'erro' ? 'text-red-500' : 'text-zinc-400'}`}>⌥</span>
            <input
              ref={scanRef}
              type="text"
              inputMode="none"
              placeholder="Bipe o código…"
              value={scanValue}
              onChange={(e) => setScanValue(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter') handleScan() }}
              onBlur={() => setTimeout(() => {
                const algumModal = itemSelecionado || modalNovoVolume || modalNaoConforme || modalSeparadoPor || modalConcluir || moverAberto
                if (!algumModal) scanRef.current?.focus({ preventScroll: true })
              }, 80)}
              className={`flex-1 min-w-0 outline-none bg-transparent text-base font-mono tracking-wider ${
                scanFlash === 'erro'
                  ? 'text-red-700 dark:text-red-400 placeholder-red-500'
                  : 'text-white placeholder-zinc-500 caret-white'
              }`}
            />
            <button
              // mouseDown sem default: o toque não tira o foco da barra (o leitor continua nela)
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => setPassoQtd((p) => (p + 1) % (MULTIPLICADORES.length + 2))}
              aria-pressed={passoQtd > 0}
              aria-label="Quantidade: toque para alternar entre modal e multiplicadores"
              title="1 toque: próxima leitura abre a quantidade · depois ×2, ×3, ×4, ×6, ×12"
              className={`shrink-0 h-10 min-w-[3.25rem] px-3 rounded-lg text-sm font-bold transition-colors ${
                qtdArmada
                  ? 'bg-amber-400 text-zinc-950'
                  : multiplicador > 1
                  ? 'bg-sky-400 text-zinc-950 text-base'
                  : scanFlash === 'erro'
                  ? 'text-red-500 hover:bg-red-100 dark:hover:bg-red-500/20'
                  : 'text-zinc-300 border border-zinc-700 hover:bg-zinc-800'
              }`}
            >
              {multiplicador > 1 ? `×${multiplicador}` : 'Qtd'}
            </button>
            <button
              onClick={() => setCameraAberta(true)}
              className={`shrink-0 w-10 h-10 rounded-lg flex items-center justify-center transition-colors ${
                scanFlash === 'erro'
                  ? 'text-red-500 hover:bg-red-100 dark:hover:bg-red-500/20'
                  : 'text-emerald-400 hover:bg-zinc-800'
              }`}
              aria-label="Abrir câmera"
              title="Bipar com a câmera"
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/>
                <circle cx="12" cy="13" r="4"/>
              </svg>
            </button>
          </div>
          {qtdArmada && (
            <p className="mt-1.5 text-sm font-semibold text-amber-700 dark:text-amber-400">
              Próxima leitura abre a quantidade · toque de novo para ×2
            </p>
          )}
          {multiplicador > 1 && (
            <p className="mt-1.5 text-sm font-semibold text-sky-700 dark:text-sky-400">
              Cada leitura lança {multiplicador} unidades ·{' '}
              {passoQtd - 2 < MULTIPLICADORES.length - 1
                ? `toque para ×${MULTIPLICADORES[passoQtd - 1]}`
                : 'toque para desligar'}
            </p>
          )}
        </div>
      )}

      {/* Scanner por câmera (overlay fullscreen) */}
      {cameraAberta && (
        <CameraScanner
          onResultado={handleCamera}
          onFechar={() => setCameraAberta(false)}
        />
      )}

      {/* Erro global */}
      {erroGlobal && (
        <div className="px-4 py-2 bg-red-50 dark:bg-red-500/10 border-b border-red-200 dark:border-red-500/30 text-sm text-red-700 dark:text-red-300 flex items-center justify-between">
          <span>{erroGlobal}</span>
          <button onClick={() => setErroGlobal('')} className="text-xs px-2">×</button>
        </div>
      )}

      {/* Lista de itens */}
      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-2 pb-32">
        {pedido.itens.map((item) => {
          const completo = item.status !== 'ok' || item.qtd_separada >= item.qtd_pedida
          const desabilitado = item.status !== 'ok' || completo
          return (
            <button
              key={item.id}
              onClick={() => !desabilitado && volumeAtivo && setItemSelecionado(item)}
              disabled={desabilitado || !volumeAtivo}
              className={`w-full rounded-xl border px-4 py-3 text-left transition-all ${
                completo
                  ? 'bg-emerald-50 border-emerald-200 dark:bg-emerald-500/10 dark:border-emerald-500/30'
                  : !volumeAtivo
                  ? 'bg-surface-elev border-surface-border opacity-60 cursor-not-allowed'
                  : 'bg-surface-card border-surface-border hover:border-blue-400 dark:hover:border-blue-500/60 hover:shadow-md dark:hover:shadow-blue-500/10 active:scale-[0.99]'
              }`}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex-1 min-w-0">
                  <p className="font-medium text-sm leading-snug text-ink">
                    {item.descricao || item.sku}
                  </p>
                  <p className="text-xs text-ink-subtle mt-0.5">{item.sku}</p>
                  {item.ean && (
                    <div className="flex items-center gap-1 mt-1">
                      <code className="text-sm font-mono bg-surface-elev text-ink px-2 py-0.5 rounded select-all">
                        {item.ean}
                      </code>
                      <button
                        // preventDefault no mousedown: o botão não rouba o foco do scanner,
                        // senão o auto-refoco rola a página pro topo e o clique se perde
                        onMouseDown={(e) => e.preventDefault()}
                        onClick={(e) => {
                          e.stopPropagation()
                          navigator.clipboard?.writeText(item.ean)
                        }}
                        className="text-xs text-blue-600 dark:text-blue-400 px-2 py-1 min-h-[32px]"
                        title="Copiar"
                      >
                        copiar
                      </button>
                    </div>
                  )}
                </div>
                <div className="shrink-0 text-right">
                  <span className={`text-lg font-bold ${completo ? 'text-emerald-600 dark:text-emerald-400' : 'text-ink'}`}>
                    {completo ? '✓' : `${item.qtd_separada}/${item.qtd_pedida}`}
                  </span>
                </div>
              </div>
              {item.status === 'ok' && !completo && item.qtd_pedida > 0 && (
                <div className="mt-2 h-1.5 bg-surface-elev rounded-full overflow-hidden">
                  <div
                    className="h-full bg-blue-500 dark:bg-blue-400 rounded-full transition-all"
                    style={{ width: `${(item.qtd_separada / item.qtd_pedida) * 100}%` }}
                  />
                </div>
              )}
            </button>
          )
        })}
      </div>

      {/* Botões inferiores */}
      <div className="fixed bottom-0 left-0 right-0 bg-surface-card border-t border-surface-border px-4 py-3 flex gap-3 z-10">
        <button
          onClick={() => setModalNaoConforme(true)}
          className="flex-1 h-12 bg-red-50 text-red-700 hover:bg-red-100 dark:bg-red-500/10 dark:text-red-300 dark:hover:bg-red-500/20 rounded-xl font-medium text-sm active:scale-[0.98] transition-all"
        >
          Não conforme
        </button>
        <button
          onClick={() => setModalConcluir(true)}
          disabled={!tudo100 || volumes.length === 0}
          className={`flex-2 min-w-[160px] h-12 rounded-xl font-bold text-base active:scale-[0.98] transition-all ${
            tudo100 && volumes.length > 0
              ? 'bg-emerald-600 hover:bg-emerald-500 dark:bg-emerald-500 dark:hover:bg-emerald-400 text-white shadow-lg shadow-emerald-500/30'
              : 'bg-surface-elev text-ink-subtle cursor-not-allowed'
          }`}
        >
          {tudo100 ? 'Concluir ✓' : `Falta ${totalPedido - totalConferido} unid.`}
        </button>
      </div>

      {/* Modais */}
      {modalNovoVolume && (
        <ModalNovoVolume
          itens={pedido.itens}
          preferida={embalagemPreferida}
          aviso={avisoNovoVolume}
          onCancelar={() => setModalNovoVolume(false)}
          onConfirmar={aoCriarVolume}
        />
      )}

      {itemSelecionado && volumeAtivo && (
        <ModalBipar
          item={itemSelecionado}
          volumeId={volumeAtivo.id}
          pedidoId={pedidoId}
          codigoInicial={codigoInicial}
          onFechar={() => { setItemSelecionado(null); setCodigoInicial('') }}
          onSucesso={async (caixaCheia) => {
            setItemSelecionado(null)
            setCodigoInicial('')
            await carregar()
            if (caixaCheia) avisarCaixaCheia(caixaCheia)
          }}
          onCancelado={async () => {
            setItemSelecionado(null)
            setCodigoInicial('')
            await carregar()
          }}
        />
      )}

      {perguntaImpressora && (
        <EscolherImpressoraEtiqueta
          pedidoId={pedidoId}
          marketplace={perguntaImpressora.nome}
          onFechar={() => perguntaImpressora.fechar()}
        />
      )}

      {modalNaoConforme && (
        <ModalNaoConforme
          onCancelar={() => setModalNaoConforme(false)}
          onConfirmar={aoMarcarNaoConforme}
        />
      )}

      {modalConcluir && (
        <ModalConcluir
          itens={pedido.itens.filter((i) => i.status === 'ok')}
          onCancelar={() => setModalConcluir(false)}
          onConfirmar={aoConcluir}
        />
      )}

      {modalSeparadoPor && (
        <ModalSeparadoPor
          liberados={liberados}
          atual={pedido.separador_nao_identificado ? 'nao_identificado' : pedido.separado_por?.id ?? null}
          onCancelar={() => setModalSeparadoPor(false)}
          onConfirmar={aoAlterarSeparadoPor}
        />
      )}
    </div>
  )
}

// -----------------------------------------------------------------------------
// Aviso de mais de uma caixa (2026-11-23)
// -----------------------------------------------------------------------------

function AvisoCaixas({ estimativa, className = '' }: { estimativa?: EstimativaCaixas | null; className?: string }) {
  if (!estimativa || estimativa.caixas <= 1) return null
  const caixas = estimativa.caixas.toLocaleString('pt-BR', { maximumFractionDigits: 1 })
  return (
    <div className={`rounded-xl border border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 px-3 py-2 ${className}`}>
      <p className="text-sm font-bold text-amber-800 dark:text-amber-300">📦 Vai precisar de mais de uma caixa</p>
      <p className="text-xs text-amber-700 dark:text-amber-400">
        Estimativa pelas medidas do Senior: ≈ {caixas} caixas
        {estimativa.itens_sem_medida > 0 &&
          ` · ${estimativa.itens_sem_medida} ${estimativa.itens_sem_medida === 1 ? 'item sem medida' : 'itens sem medida'} (fora da conta)`}
      </p>
    </div>
  )
}

function AvisoEmbarque({ embarque, className = '' }: { embarque?: Pedido['embarque']; className?: string }) {
  if (!embarque) return null
  return (
    <div className={`rounded-xl border border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 px-3 py-2 ${className}`}>
      <p className="text-sm font-bold text-amber-800 dark:text-amber-300">🚚 Esta nota já consta como embarcada</p>
      <p className="text-xs text-amber-700 dark:text-amber-400">
        Embarque {embarque.numero}{embarque.placa ? ` · placa ${embarque.placa}` : ''} no Senior. Se a mercadoria ainda está aqui, avise o supervisor.
      </p>
    </div>
  )
}

// -----------------------------------------------------------------------------
// Header
// -----------------------------------------------------------------------------

function Header({ pedido, percent, segundos, onBack }: {
  pedido: Pedido
  percent: number
  segundos: number
  onBack: () => void
}) {
  return (
    <div className="bg-surface-card border-b border-surface-border px-4 py-3 flex items-center gap-3 sticky top-0 z-20 shadow-sm dark:shadow-none">
      <button
        onClick={onBack}
        className="text-ink-muted hover:text-ink min-w-[44px] min-h-[44px] flex items-center justify-center text-xl transition-colors"
      >
        ←
      </button>
      <div className="flex-1 min-w-0">
        <p className="font-bold text-base leading-tight text-ink flex items-center gap-2 flex-wrap">
          #{pedido.numero_externo}
          <DocBadges tipo={pedido.tipo} frete={pedido.frete} />
        </p>
        <p className="text-sm text-ink-muted truncate">{pedido.cliente || '—'}</p>
      </div>
      <div className="text-right shrink-0">
        <p className={`text-xl font-bold leading-tight ${percent >= 100 ? 'text-emerald-600 dark:text-emerald-400' : 'text-ink'}`}>
          {percent}%
        </p>
        <p className="text-xs text-ink-subtle">{formatTimer(segundos)}</p>
      </div>
    </div>
  )
}

// -----------------------------------------------------------------------------
// Lista de volumes (acordeão)
// -----------------------------------------------------------------------------

function ListaVolumes({
  volumes, itens, ativoId, permiteEdicao,
  onAtivar, onRemoverItem, onRemoverVolume, onMover,
}: {
  volumes: Volume[]
  itens: ItemPedido[]
  ativoId: number | null
  permiteEdicao: boolean
  onAtivar: (volumeId: number) => void
  onRemoverItem: (volumeId: number, volumeItemId: number) => void
  onRemoverVolume: (volumeId: number) => void
  onMover: () => void
}) {
  const [expandido, setExpandido] = useState<number | null>(ativoId)
  const itemMap = new Map(itens.map((i) => [i.id, i]))
  const temMovivel = volumes.some((v) => !v.op && v.itens.length > 0)

  return (
    <div className="bg-surface-elev/50 border-b border-surface-border">
      <div className="px-4 pt-2 pb-1 flex items-center justify-between gap-2">
        <p className="text-xs text-ink-subtle uppercase tracking-wide">
          Volumes ({volumes.length})
        </p>
        {permiteEdicao && temMovivel && (
          <button
            onClick={onMover}
            className="px-3 h-9 rounded-md border border-surface-border bg-surface-card hover:bg-surface-elev text-ink text-xs font-semibold"
          >
            ⇄ Mover itens
          </button>
        )}
      </div>
      <div className="px-2 pb-2 space-y-1.5">
        {volumes.map((v, idx) => {
          const aberto = expandido === v.id
          const totalUnid = v.itens.reduce((s, i) => s + i.qtd, 0)
          const ehAtivo = v.id === ativoId
          return (
            <div key={v.id} className="bg-surface-card rounded-lg border border-surface-border overflow-hidden">
              <button
                onClick={() => setExpandido(aberto ? null : v.id)}
                className="w-full px-3 py-2 flex items-center gap-2 text-left"
              >
                {/* "Volume N" para o conferente, seja caixa, fardo ou OP (2026-12-01) */}
                {(ehAtivo || v.op) && (
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                    ehAtivo
                      ? 'bg-blue-100 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300'
                      : 'bg-surface-elev text-ink-muted'
                  }`}>
                    {ehAtivo ? 'ativo' : 'OP'}
                  </span>
                )}
                <span className="flex-1 min-w-0 truncate text-sm font-semibold text-ink">
                  {tituloConferente(idx)}
                </span>
                <span className="text-xs text-ink-muted shrink-0">
                  {v.itens.length} bip · {totalUnid} unid
                </span>
                <span className="text-ink-subtle text-sm">{aberto ? '▾' : '▸'}</span>
              </button>
              {aberto && (
                <div className="border-t border-surface-border px-3 py-2 space-y-1">
                  {permiteEdicao && !ehAtivo && !v.fechado_em && (
                    <button
                      onClick={() => onAtivar(v.id)}
                      className="w-full mb-1 px-3 h-9 rounded-md bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold"
                    >
                      Tornar este o volume ativo
                    </button>
                  )}
                  {v.itens.length === 0 ? (
                    <div className="flex items-center justify-between py-1">
                      <p className="text-xs text-ink-subtle italic">Vazio</p>
                      {permiteEdicao && (
                        <button
                          onClick={() => onRemoverVolume(v.id)}
                          className="px-3 h-8 rounded-md bg-red-100 hover:bg-red-200 text-red-700 dark:bg-red-500/15 dark:hover:bg-red-500/25 dark:text-red-300 text-xs font-semibold"
                        >
                          Apagar volume
                        </button>
                      )}
                    </div>
                  ) : v.itens.map((vi) => {
                    const item = itemMap.get(vi.pedido_item_id)
                    return (
                      <div key={vi.id} className="flex items-center gap-2 text-sm">
                        <span className="flex-1 min-w-0 truncate font-mono text-ink">
                          {/* SKU = código-derivação (2026-11-18): a descrição não distingue as derivações */}
                          {item ? item.sku : `item #${vi.pedido_item_id}`}
                        </span>
                        <span className="font-bold text-ink">{vi.qtd}×</span>
                        {permiteEdicao && !v.fechado_em && (
                          <button
                            onClick={() => onRemoverItem(v.id, vi.id)}
                            title="Remover lançamento"
                            className="w-7 h-7 rounded-md text-red-500 hover:bg-red-100 hover:text-red-700 dark:hover:bg-red-500/20 dark:hover:text-red-300 inline-flex items-center justify-center"
                          >
                            🗑
                          </button>
                        )}
                      </div>
                    )
                  })}
                  {permiteEdicao && v.op && (
                    <button
                      onClick={() => onRemoverVolume(v.id)}
                      className="mt-1 w-full px-3 h-9 rounded-md bg-red-100 hover:bg-red-200 text-red-700 dark:bg-red-500/15 dark:hover:bg-red-500/25 dark:text-red-300 text-xs font-semibold"
                    >
                      Desfazer OP
                    </button>
                  )}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

// -----------------------------------------------------------------------------
// Modal — Novo volume
// -----------------------------------------------------------------------------

// -----------------------------------------------------------------------------
// Modal — Concluir (com registro opcional de sobras — DESIGN.md §4.2)
// -----------------------------------------------------------------------------

function ModalConcluir({ itens, onCancelar, onConfirmar }: {
  itens: ItemPedido[]
  onCancelar: () => void
  onConfirmar: (sobras: { item_id: number; qtd: number }[]) => void
}) {
  const [sobras, setSobras] = useState<{ item_id: number; qtd: number }[]>([])
  const [itemId, setItemId] = useState<number | ''>('')
  const [qtd, setQtd] = useState('1')

  function adicionarSobra() {
    const id = Number(itemId)
    const q = Number(qtd)
    if (!id || q < 1) return
    setSobras((prev) => {
      const existente = prev.find((s) => s.item_id === id)
      if (existente) return prev.map((s) => (s.item_id === id ? { ...s, qtd: s.qtd + q } : s))
      return [...prev, { item_id: id, qtd: q }]
    })
    setItemId('')
    setQtd('1')
  }

  const nomeItem = (id: number) => {
    const i = itens.find((x) => x.id === id)
    return i ? (i.descricao || i.sku) : `item ${id}`
  }

  // Se o conferente escolheu item+qtd mas esqueceu o "+", inclui na confirmação
  function sobrasEfetivas() {
    const id = Number(itemId)
    const q = Number(qtd)
    if (!id || q < 1) return sobras
    const existente = sobras.find((s) => s.item_id === id)
    if (existente) return sobras.map((s) => (s.item_id === id ? { ...s, qtd: s.qtd + q } : s))
    return [...sobras, { item_id: id, qtd: q }]
  }

  return (
    <div className="fixed inset-0 z-30 flex items-end justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onCancelar} />
      <div className="relative bg-surface-card text-ink rounded-t-2xl w-full max-w-md p-6 pb-8 border-t border-surface-border shadow-2xl">
        <h2 className="font-bold text-lg mb-1">Concluir conferência</h2>
        <p className="text-sm text-ink-muted mb-4">Os volumes serão enviados ao Senior.</p>

        <div className="bg-surface-elev/60 rounded-xl p-3 mb-4">
          <p className="text-sm font-semibold text-ink mb-2">Sobrou mercadoria? (o separador trouxe a mais)</p>

          {sobras.length > 0 && (
            <ul className="space-y-1 mb-2">
              {sobras.map((s) => (
                <li key={s.item_id} className="flex items-center justify-between gap-2 text-sm bg-amber-50 dark:bg-amber-500/10 border border-amber-200 dark:border-amber-500/30 rounded-lg px-2.5 py-1.5">
                  <span className="text-ink truncate"><strong>{s.qtd}×</strong> {nomeItem(s.item_id)}</span>
                  <button
                    onClick={() => setSobras((prev) => prev.filter((x) => x.item_id !== s.item_id))}
                    className="text-xs text-red-500 px-1 shrink-0"
                  >
                    remover
                  </button>
                </li>
              ))}
            </ul>
          )}

          <div className="flex gap-2">
            <select
              value={itemId}
              onChange={(e) => setItemId(e.target.value ? Number(e.target.value) : '')}
              className="flex-1 min-w-0 h-11 px-2 rounded-lg bg-surface-card border border-surface-border text-ink text-sm outline-none"
            >
              <option value="">Escolher item…</option>
              {itens.map((i) => (
                <option key={i.id} value={i.id}>{i.descricao || i.sku}</option>
              ))}
            </select>
            <input
              value={qtd}
              onChange={(e) => setQtd(e.target.value.replace(/\D/g, ''))}
              inputMode="numeric"
              size={1}
              className="w-16 shrink-0 h-11 px-2 rounded-lg bg-surface-card border border-surface-border text-ink text-sm text-center outline-none"
            />
            <button
              onClick={adicionarSobra}
              disabled={!itemId || !Number(qtd)}
              className="shrink-0 h-11 px-3 rounded-lg bg-amber-500 text-white text-sm font-semibold disabled:opacity-40"
            >
              +
            </button>
          </div>
          <p className="text-xs text-ink-subtle mt-2">
            Sem sobras, deixe em branco. Com sobras, o fechamento pode ficar com o Sup. Pátio.
          </p>
        </div>

        <div className="flex gap-3">
          <button
            onClick={onCancelar}
            className="flex-1 h-12 bg-surface-elev text-ink rounded-xl font-medium hover:bg-surface-border transition-colors"
          >
            Voltar
          </button>
          <button
            onClick={() => onConfirmar(sobrasEfetivas())}
            className="flex-1 h-12 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl font-bold transition-colors shadow-lg shadow-emerald-600/30"
          >
            Concluir ✓
          </button>
        </div>
      </div>
    </div>
  )
}

// -----------------------------------------------------------------------------
// Apontamento "separado por" — seletor + modal de troca
// -----------------------------------------------------------------------------

function SeletorSeparadoPor({ liberados, valor, onChange }: {
  liberados: SeparadorLiberado[]
  valor: number | 'nao_identificado' | null
  onChange: (v: number | 'nao_identificado') => void
}) {
  return (
    <div className="space-y-2">
      {liberados.length === 0 ? (
        <p className="text-sm text-ink-subtle bg-surface-elev rounded-xl p-3">
          Nenhum separador liberado hoje — peça ao Supervisor de Pátio.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-2">
          {liberados.map((s) => (
            <button
              key={s.id}
              onClick={() => onChange(s.id)}
              className={`h-12 px-3 rounded-xl border-2 text-sm font-semibold truncate transition-all ${
                valor === s.id
                  ? 'border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300 dark:border-blue-500/60'
                  : 'border-surface-border bg-surface-card text-ink-muted hover:border-ink-subtle'
              }`}
            >
              {s.apelido || s.nome}
            </button>
          ))}
        </div>
      )}
      <button
        onClick={() => onChange('nao_identificado')}
        className={`w-full h-11 rounded-xl border-2 text-sm font-semibold transition-all ${
          valor === 'nao_identificado'
            ? 'border-amber-500 bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/60'
            : 'border-dashed border-surface-border text-ink-subtle hover:border-amber-400 hover:text-amber-600 dark:hover:text-amber-400'
        }`}
      >
        ⚠ Não identificado
      </button>
    </div>
  )
}

function ModalSeparadoPor({ liberados, atual, onCancelar, onConfirmar }: {
  liberados: SeparadorLiberado[]
  atual: number | 'nao_identificado' | null
  onCancelar: () => void
  onConfirmar: (v: number | 'nao_identificado') => void
}) {
  const [valor, setValor] = useState<number | 'nao_identificado' | null>(atual)
  return (
    <div className="fixed inset-0 z-30 flex items-end justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onCancelar} />
      <div className="relative bg-surface-card text-ink rounded-t-2xl w-full max-w-md p-6 pb-8 border-t border-surface-border shadow-2xl">
        <h2 className="font-bold text-lg mb-4">Quem separou este pedido?</h2>
        <SeletorSeparadoPor liberados={liberados} valor={valor} onChange={setValor} />
        <div className="flex gap-3 mt-5">
          <button
            onClick={onCancelar}
            className="flex-1 h-12 bg-surface-elev text-ink rounded-xl font-medium hover:bg-surface-border transition-colors"
          >
            Cancelar
          </button>
          <button
            onClick={() => valor !== null && onConfirmar(valor)}
            disabled={valor === null}
            className="flex-1 h-12 bg-zinc-900 hover:bg-zinc-800 dark:bg-zinc-100 dark:hover:bg-zinc-300 text-white dark:text-zinc-900 rounded-xl font-bold transition-colors disabled:opacity-40"
          >
            Salvar
          </button>
        </div>
      </div>
    </div>
  )
}

// Embalagem obrigatória (2026-12-01): a do produto vem marcada; sem embalagem no cadastro,
// nada vem marcado e o Criar só libera depois de escolher. O volume aparece como "Volume N".
function ModalNovoVolume({
  itens,
  preferida,
  aviso,
  onCancelar,
  onConfirmar,
}: {
  itens: ItemPedido[]
  preferida: number | null
  aviso: string
  onCancelar: () => void
  onConfirmar: (embalagem: number) => void
}) {
  // A lista é (re)buscada ao abrir a janela — cache de 10 min, vazia nunca fica guardada
  const { embalagens, erro: erroEmbalagens, recarregar } = useEmbalagens()
  const sugerida = sugerirEmbalagem(itens, embalagens, preferida)
  const [escolhida, setEscolhida] = useState<number | null>(null)
  const valor = escolhida ?? sugerida

  return (
    <div className="fixed inset-0 z-30 flex items-end justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onCancelar} />
      <div className="relative bg-surface-card text-ink rounded-t-2xl w-full max-w-md p-6 pb-8 border-t border-surface-border shadow-2xl max-h-[90vh] flex flex-col">
        <h2 className="font-bold text-lg mb-1">Novo volume</h2>
        <p className="text-sm text-ink-muted mb-3">Escolha a embalagem.</p>
        {aviso && (
          <p className="text-sm rounded-lg bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300 px-3 py-2 mb-3">
            {aviso}
          </p>
        )}

        <div className="overflow-y-auto -mx-1 px-1 mb-4">
          <EscolherEmbalagem
            embalagens={embalagens}
            valor={valor}
            sugerida={sugerida}
            onEscolher={setEscolhida}
            erro={erroEmbalagens}
            onRecarregar={recarregar}
          />
        </div>

        <div className="flex gap-3">
          <button
            onClick={onCancelar}
            className="flex-1 h-12 bg-surface-elev text-ink rounded-xl font-medium hover:bg-surface-border transition-colors"
          >
            Cancelar
          </button>
          <button
            onClick={() => valor && onConfirmar(valor)}
            disabled={!valor}
            className="flex-1 h-12 bg-zinc-900 hover:bg-zinc-800 dark:bg-zinc-100 dark:hover:bg-zinc-300 text-white dark:text-zinc-900 rounded-xl font-bold transition-colors disabled:opacity-40"
          >
            Criar
          </button>
        </div>
      </div>
    </div>
  )
}

// -----------------------------------------------------------------------------
// Modal — Bipar item
// -----------------------------------------------------------------------------

// -----------------------------------------------------------------------------
// Tela bloqueante — documento cancelado no Senior durante a conferência
// -----------------------------------------------------------------------------

function TelaCancelada({ pedido, onVoltar }: { pedido: Pedido; onVoltar: () => void }) {
  const tocou = useRef(false)
  useEffect(() => {
    if (tocou.current) return
    tocou.current = true
    playBeep(220, 500, 'sawtooth')
    try { navigator.vibrate?.([200, 100, 200, 100, 400]) } catch {}
  }, [])
  const doc = pedido.tipo === 'nota_fiscal' ? 'Nota fiscal' : 'Pedido'
  // Devolução (2026-12-01): mesma tela, outro texto — a nota vai voltar, a situação é do Separa
  const devolucao = pedido.status === 'devolucao'
  // Conferido fora do Separa (2026-12-03): o Pátio marcou que a nota foi conferida sem o Separa
  const fora = pedido.status === 'conferido_fora'
  return (
    // 3.5rem = header do layout (h-14): assim o botão fica visível sem rolar
    <div className="min-h-[calc(100dvh-3.5rem)] bg-red-600 text-white flex flex-col">
      <div className="flex-1 flex flex-col items-center justify-center px-6 py-10 text-center">
        <div className="w-20 h-20 rounded-full bg-white/15 flex items-center justify-center text-5xl font-black mb-6">!</div>
        <p className="text-xs font-bold uppercase tracking-[0.2em] text-red-100 mb-2">
          {fora ? 'Conferido fora do Separa' : devolucao ? 'Nota para devolução' : 'Cancelado no Senior'}
        </p>
        <h1 className="text-3xl font-extrabold leading-tight mb-3">
          {doc} {pedido.numero_externo}
        </h1>
        <p className="text-lg font-semibold mb-1">Pare a conferência.</p>
        {fora ? (
          <p className="text-sm text-red-100 max-w-sm">
            O Supervisor de Pátio marcou este documento como já conferido fora do Separa. Não confira aqui.
            {pedido.conferido_fora_motivo && <><br />Motivo: {pedido.conferido_fora_motivo}</>}
          </p>
        ) : devolucao ? (
          <p className="text-sm text-red-100 max-w-sm">
            Esta nota vai ser devolvida. Deixe as caixas como estão e avise o Supervisor de Pátio.
            {pedido.devolucao_motivo && <><br />Motivo: {pedido.devolucao_motivo}</>}
          </p>
        ) : (
          <p className="text-sm text-red-100 max-w-sm">
            Este documento foi cancelado. Deixe as caixas como estão e avise o Supervisor de Pátio —
            se a nota for reemitida, a conferência pode ser transferida sem desmontar nada.
          </p>
        )}
        {pedido.cliente && <p className="text-sm text-red-100 mt-4">{pedido.cliente}</p>}
      </div>
      <div className="p-4 pb-6">
        <button
          onClick={onVoltar}
          className="w-full h-14 rounded-2xl bg-white text-red-700 font-bold text-base active:scale-[0.98] transition-transform"
        >
          Voltar à lista
        </button>
      </div>
    </div>
  )
}

function ModalBipar({
  item, volumeId, pedidoId, codigoInicial, onFechar, onSucesso, onCancelado,
}: {
  item: ItemPedido
  volumeId: number
  pedidoId: number
  codigoInicial?: string
  onFechar: () => void
  onSucesso: (caixaCheia?: CaixaCheia | null) => void
  onCancelado: () => void
}) {
  const [qtd, setQtd] = useState('1')
  const [codigo, setCodigo] = useState(codigoInicial || '')
  const [enviando, setEnviando] = useState(false)
  const enviandoRef = useRef(false)
  const [flash, setFlash] = useState<FlashTipo>(null)
  const [mensagem, setMensagem] = useState('')
  const [cameraAberta, setCameraAberta] = useState(false)
  const scanRef = useRef<HTMLInputElement>(null)
  const qtyRef = useRef<HTMLInputElement>(null)
  const restante = item.qtd_pedida - item.qtd_separada
  const qtdNum = Number(qtd) || 0

  useEffect(() => {
    // Se já veio com código (bipou na lista), foco direto na qtd
    setTimeout(() => {
      if (codigoInicial) {
        qtyRef.current?.focus()
        qtyRef.current?.select()
      } else {
        scanRef.current?.focus({ preventScroll: true })
      }
    }, 50)
  }, [codigoInicial])

  const enviar = async () => {
    const cod = codigo.trim()
    // guarda SÍNCRONA (2026-11-23): Enter do leitor em dobro mandava a leitura duas vezes
    if (!cod || enviando || enviandoRef.current) return
    if (qtdNum < 1) {
      setFlash('erro')
      setMensagem('Quantidade inválida')
      return
    }
    if (qtdNum > restante) {
      setFlash('excesso')
      setMensagem(`Só restam ${restante} unidade(s)`)
      return
    }
    enviandoRef.current = true
    setEnviando(true)
    setFlash(null)
    setMensagem('')
    try {
      const r = await conferenciaApi.bipar(pedidoId, {
        item_id: item.id, qtd: qtdNum, codigo: cod, volume_id: volumeId,
      })
      playBeep(880, 150)
      setFlash('ok')
      setTimeout(() => onSucesso(r.caixa_cheia), 350)
    } catch (err: unknown) {
      const e = err as { response?: { status?: number; data?: { resultado?: string; erro?: string } } }
      const status = e?.response?.status
      const resultado = e?.response?.data?.resultado
      if (foiCancelado(err)) {
        playBeep(200, 600, 'sawtooth')
        onCancelado()
        return
      }
      if (status === 409 && resultado === 'codigo_divergente') {
        playBeep(200, 300, 'sawtooth')
        setFlash('divergente')
        setMensagem('Código não corresponde ao item escolhido')
      } else if (status === 409 && resultado === 'excesso') {
        playBeep(440, 250)
        setFlash('excesso')
        setMensagem(`Excede a quantidade pedida (${item.qtd_pedida})`)
      } else if (status === 404) {
        playBeep(200, 300, 'sawtooth')
        setFlash('erro')
        setMensagem('Item ou volume não encontrado')
      } else {
        playBeep(200, 300, 'sawtooth')
        setFlash('erro')
        setMensagem(e?.response?.data?.erro ?? 'Erro ao bipar')
      }
      setCodigo('')
      setTimeout(() => scanRef.current?.focus({ preventScroll: true }), 80)
    } finally {
      enviandoRef.current = false
      setEnviando(false)
    }
  }

  const flashClass =
    flash === 'ok' ? 'border-emerald-500 bg-emerald-50 dark:bg-emerald-500/15' :
    flash === 'divergente' ? 'border-red-500 bg-red-50 dark:bg-red-500/15' :
    flash === 'excesso' ? 'border-amber-400 bg-amber-50 dark:bg-amber-500/15' :
    flash === 'erro' ? 'border-red-500 bg-red-50 dark:bg-red-500/15' :
    'border-zinc-900 bg-zinc-900 dark:border-zinc-700'

  const escuro = !flash
  const inputClass = escuro
    ? 'text-white placeholder-zinc-500 caret-white'
    : 'text-ink placeholder-ink-subtle'

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onFechar} />
      <div className="relative bg-surface-card text-ink rounded-t-2xl w-full max-w-md p-5 pb-8 border-t border-surface-border shadow-2xl">
        <div className="flex items-start justify-between mb-3">
          <div className="flex-1 min-w-0">
            <p className="font-bold text-base leading-tight text-ink">{item.descricao || item.sku}</p>
            <p className="text-xs text-ink-subtle mt-0.5">
              {item.sku}{item.ean ? ` · EAN ${item.ean}` : ''}
            </p>
            <p className="text-sm text-ink-muted mt-1">
              Restam <strong className="text-ink">{restante}</strong> de {item.qtd_pedida}
            </p>
          </div>
          <button onClick={onFechar} className="text-ink-subtle hover:text-ink text-2xl min-w-[44px] min-h-[44px] flex items-center justify-center transition-colors">
            ×
          </button>
        </div>

        <label className="block text-xs text-ink-muted mb-1">
          Quantidade neste volume <span className="text-ink-subtle">(restam {restante})</span>
        </label>
        <div className="flex items-center gap-2 mb-3 w-full">
          <button
            onClick={() => setQtd(String(Math.max(1, qtdNum - 1)))}
            className="w-12 h-12 bg-surface-elev hover:bg-surface-border text-ink rounded-xl text-2xl font-bold shrink-0 transition-colors"
          >−</button>
          <input
            ref={qtyRef}
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            size={1}
            value={qtd}
            onChange={(e) => setQtd(e.target.value.replace(/[^0-9]/g, ''))}
            onFocus={(e) => e.target.select()}
            onKeyDown={(e) => { if (e.key === 'Enter' && codigo.trim()) enviar() }}
            className="flex-1 min-w-0 h-12 bg-surface-bg border-2 border-surface-border text-ink rounded-xl px-2 text-center text-2xl font-bold focus:outline-none focus:border-zinc-900 dark:focus:border-zinc-300 transition-colors"
          />
          <button
            onClick={() => setQtd(String(Math.min(restante, qtdNum + 1)))}
            className="w-12 h-12 bg-surface-elev hover:bg-surface-border text-ink rounded-xl text-2xl font-bold shrink-0 transition-colors"
          >+</button>
        </div>

        <label className="block text-xs text-ink-muted mb-1">Código de barras</label>
        <div className={`flex items-center gap-2 rounded-xl border-2 px-3 h-14 mb-2 transition-all ${flashClass}`}>
          <span className={`text-lg shrink-0 ${escuro ? 'text-zinc-400' : 'text-ink-muted'}`}>⌥</span>
          <input
            ref={scanRef}
            type="text"
            inputMode="none"
            placeholder="Bipe o código…"
            value={codigo}
            onChange={(e) => setCodigo(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') enviar() }}
            className={`flex-1 min-w-0 outline-none bg-transparent text-base font-mono tracking-wider ${inputClass}`}
          />
          <button
            onClick={() => setCameraAberta(true)}
            className={`shrink-0 w-10 h-10 rounded-lg flex items-center justify-center transition-colors ${
              escuro ? 'text-emerald-400 hover:bg-zinc-800' : 'text-emerald-600 dark:text-emerald-400 hover:bg-surface-elev'
            }`}
            aria-label="Abrir câmera"
            title="Bipar com a câmera"
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/>
              <circle cx="12" cy="13" r="4"/>
            </svg>
          </button>
        </div>

        {cameraAberta && (
          <CameraScanner
            onResultado={(c) => { setCameraAberta(false); setCodigo(c) }}
            onFechar={() => setCameraAberta(false)}
          />
        )}

        {mensagem && (
          // mesmo visual do toast: cor sólida e texto grande — a mensagem tem que ser lida no coletor
          <p role="alert" className={`flex items-start gap-2.5 rounded-xl px-3 py-2.5 mb-3 text-base font-bold leading-snug ${
            flash === 'ok' ? 'bg-emerald-600 text-white' :
            flash === 'excesso' ? 'bg-amber-400 text-zinc-950' : 'bg-red-600 text-white'
          }`}>
            <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-black/15 text-sm font-black">
              {flash === 'ok' ? '✓' : '!'}
            </span>
            <span className="min-w-0 break-words">{mensagem}</span>
          </p>
        )}

        <button
          onClick={enviar}
          disabled={!codigo.trim() || enviando}
          className="w-full h-12 bg-blue-600 hover:bg-blue-500 dark:bg-blue-500 dark:hover:bg-blue-400 text-white rounded-xl font-bold disabled:opacity-50 transition-colors shadow-lg shadow-blue-500/20"
        >
          {enviando ? 'Enviando…' : 'Confirmar'}
        </button>
      </div>
    </div>
  )
}

// -----------------------------------------------------------------------------
// Modal — Marcar Não Conforme
// -----------------------------------------------------------------------------

function ModalNaoConforme({
  onCancelar,
  onConfirmar,
}: {
  onCancelar: () => void
  onConfirmar: (motivo: string, detalhe: string) => void
}) {
  const [motivo, setMotivo] = useState(MOTIVOS[0].valor)
  const [detalhe, setDetalhe] = useState('')

  return (
    <div className="fixed inset-0 z-30 flex items-end justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onCancelar} />
      <div className="relative bg-surface-card text-ink rounded-t-2xl w-full max-w-md p-6 pb-8 border-t border-surface-border shadow-2xl">
        <h2 className="font-bold text-lg mb-1">Marcar como Não Conforme</h2>
        <p className="text-sm text-ink-muted mb-4">
          O pedido sairá da sua fila e ficará na lista de exceções.
        </p>

        <div className="space-y-2 mb-4">
          {MOTIVOS.map((m) => (
            <label
              key={m.valor}
              className={`flex items-center gap-3 p-3 rounded-xl border-2 cursor-pointer transition-all ${
                motivo === m.valor
                  ? 'border-red-400 bg-red-50 dark:bg-red-500/15 dark:border-red-500/60'
                  : 'border-surface-border hover:border-ink-subtle'
              }`}
            >
              <input
                type="radio"
                checked={motivo === m.valor}
                onChange={() => setMotivo(m.valor)}
                className="w-5 h-5 accent-red-500"
              />
              <span className="text-sm font-medium text-ink">{m.label}</span>
            </label>
          ))}
        </div>

        <label className="block text-xs text-ink-muted mb-1">Detalhe (opcional)</label>
        <textarea
          value={detalhe}
          onChange={(e) => setDetalhe(e.target.value)}
          rows={3}
          placeholder="Descreva o problema…"
          className="w-full bg-surface-bg border-2 border-surface-border text-ink rounded-xl px-3 py-2 text-sm placeholder:text-ink-subtle focus:outline-none focus:border-zinc-900 dark:focus:border-zinc-300 mb-4 transition-colors"
        />

        <div className="flex gap-3">
          <button
            onClick={onCancelar}
            className="flex-1 h-12 bg-surface-elev text-ink rounded-xl font-medium hover:bg-surface-border transition-colors"
          >
            Cancelar
          </button>
          <button
            onClick={() => onConfirmar(motivo, detalhe.trim())}
            className="flex-1 h-12 bg-red-600 hover:bg-red-500 dark:bg-red-500 dark:hover:bg-red-400 text-white rounded-xl font-bold transition-colors shadow-lg shadow-red-500/20"
          >
            Confirmar
          </button>
        </div>
      </div>
    </div>
  )
}

// -----------------------------------------------------------------------------
// Helpers
// -----------------------------------------------------------------------------

