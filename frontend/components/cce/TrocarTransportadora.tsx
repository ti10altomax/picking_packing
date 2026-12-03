'use client'
import { useEffect, useRef, useState } from 'react'
import {
  cartaCorrecaoApi, impressaoApi,
  type BloqueioEtiqueta, type CceCarta, type CcePreparar, type CceTransportadora, type ImpressoraEtiqueta,
} from '@/lib/api'
import { useDialog } from '@/components/Dialog'
import { guardarUltimaImpressora, lerUltimaImpressora } from '@/components/etiquetas/ImprimirEtiqueta'

type DestinoEtiqueta = number | 'nao_imprimir'
type VereditoEtiqueta = { resultado: string; impressora: string | null; mensagem?: string } | null

/**
 * Botão "Corrigir NF" + modal da carta de correção (ponto 6 da diretoria, 2026-10-22).
 *
 * Corrige transportadora, frete (C/F) e quantidade de volumes da NF — qualquer combinação,
 * mais um complemento livre. Vale para NF importada como documento e para pedido já
 * faturado (o servidor descobre a NF do pedido na E140IPV; pedido sem nota é bloqueado).
 *
 * Fluxo: abre → GET preparar (NF alvo, elegibilidade, situação no Senior, volumes, cartas
 * anteriores) → escolhe o que corrigir → prévia do texto (servidor monta, levando das cartas
 * anteriores só a última frase de cada assunto e os textos livres — 2026-12-03) → confirmar → POST executar (grava no Senior; transmite se o modo mandar).
 * Só web: operação de escritório (Sup. Vendas, Sup. Pátio, admin).
 */

const INPUT = 'w-full bg-surface-card border border-surface-border text-ink placeholder:text-ink-subtle rounded-lg px-3 py-2 text-sm min-h-[44px] focus:outline-none focus:ring-2 focus:ring-zinc-900 dark:focus:ring-zinc-300'

const COR_STATUS: Record<CceCarta['status'], string> = {
  simulada: 'bg-surface-elev text-ink-muted',
  gravada: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  aguardando_sde: 'bg-blue-100 text-blue-800 dark:bg-blue-500/15 dark:text-blue-300',
  transmitida: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300',
  erro_gravar: 'bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300',
  erro_transmitir: 'bg-orange-100 text-orange-800 dark:bg-orange-500/15 dark:text-orange-300',
}

export function ChipStatusCarta({ carta }: { carta: Pick<CceCarta, 'status' | 'status_label'> }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-medium whitespace-nowrap ${COR_STATUS[carta.status] ?? 'bg-surface-elev text-ink-muted'}`}>
      {carta.status_label}
    </span>
  )
}

export function IconeCaminhao({ className }: { className?: string }) {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <rect x="1" y="3" width="15" height="13" />
      <polygon points="16 8 20 8 23 11 23 16 16 16 16 8" />
      <circle cx="5.5" cy="18.5" r="2.5" />
      <circle cx="18.5" cy="18.5" r="2.5" />
    </svg>
  )
}

/** "A → B · frete C → F · volumes 1 → 5" — só o que de fato mudou na carta. */
export function resumoMudancas(c: Pick<CceCarta,
  'codtra_anterior' | 'codtra_novo' | 'transportadora_anterior' | 'transportadora_nova'
  | 'frete_anterior' | 'frete_novo' | 'volumes_anterior' | 'volumes_novo' | 'complemento'>): string {
  const partes: string[] = []
  if (c.codtra_novo && c.codtra_novo !== c.codtra_anterior) {
    partes.push(`${c.transportadora_anterior || 'sem transportadora'} → ${c.transportadora_nova}`)
  }
  if (c.frete_novo && c.frete_novo !== c.frete_anterior) partes.push(`frete ${c.frete_anterior || '?'} → ${c.frete_novo}`)
  if (c.volumes_novo != null) partes.push(`volumes ${c.volumes_anterior ?? '?'} → ${c.volumes_novo}`)
  if (partes.length === 0 && c.complemento) partes.push('só complemento')
  return partes.join(' · ')
}

/** "NF 147911 · pedido 184186" ou "NF 148502" ou "Pedido 184190 (sem NF)". */
export function rotuloDocumento(d: { tipo?: string; numero_externo: string; nf_numero?: string | null }): string {
  if (d.tipo === 'nota_fiscal') return `NF ${d.numero_externo}`
  if (d.nf_numero) return `NF ${d.nf_numero} · pedido ${d.numero_externo}`
  return `Pedido ${d.numero_externo}`
}

function fmt(iso: string) {
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

/** O que o modal devolve para a lista atualizar a linha no lugar (sem recarregar a tela) */
export type PedidoAtualizado = {
  id: number; codtra: string; transportadora: string; frete: string; nf_numero: string
  etiqueta_bloqueio?: BloqueioEtiqueta | null
}

export function TrocarTransportadora({
  pedidoId, compacto = false, onAlterado, onCarregado,
}: {
  pedidoId: number
  compacto?: boolean
  onAlterado?: (pedido: PedidoAtualizado) => void
  /** Chamado assim que o modal lê a nota: se o vínculo sob demanda acabou de achar a NF, a lista já sabe */
  onCarregado?: (pedido: Pick<PedidoAtualizado, 'id' | 'nf_numero' | 'etiqueta_bloqueio'>) => void
}) {
  const [aberto, setAberto] = useState(false)
  return (
    <>
      <button
        onClick={() => setAberto(true)}
        title="Carta de correção: transportadora, frete e volumes da NF"
        className={`inline-flex items-center gap-1.5 rounded-lg border border-surface-border bg-surface-card text-ink text-xs font-medium hover:bg-surface-elev transition-colors ${compacto ? 'px-2 min-h-[36px]' : 'px-3 min-h-[40px]'}`}
      >
        <IconeCaminhao />
        {!compacto && <span>Corrigir NF</span>}
      </button>
      {aberto && (
        <ModalCarta
          pedidoId={pedidoId}
          onFechar={() => setAberto(false)}
          onAlterado={(p) => { onAlterado?.(p) }}
          onCarregado={onCarregado}
        />
      )}
    </>
  )
}

export function ModalCarta({
  pedidoId, onFechar, onAlterado, onCarregado,
}: {
  pedidoId: number
  onFechar: () => void
  onAlterado?: (pedido: PedidoAtualizado) => void
  onCarregado?: (pedido: Pick<PedidoAtualizado, 'id' | 'nf_numero' | 'etiqueta_bloqueio'>) => void
}) {
  const dialog = useDialog()
  const [dados, setDados] = useState<CcePreparar | null>(null)
  const [erroCarga, setErroCarga] = useState<string | null>(null)

  const [busca, setBusca] = useState('')
  const [opcoes, setOpcoes] = useState<CceTransportadora[]>([])
  const [buscando, setBuscando] = useState(false)
  const [buscarTransp, setBuscarTransp] = useState(false)
  const [escolhida, setEscolhida] = useState<CceTransportadora | null>(null)
  const [frete, setFrete] = useState<'' | 'C' | 'F'>('')
  const [volumes, setVolumes] = useState('')
  const [complemento, setComplemento] = useState('')
  // Texto livre: última sugestão montada pelo sistema. Enquanto o campo for igual a ela,
  // acompanha as escolhas; depois que o usuário edita, fica como está (botão "Remontar").
  const sugestaoRef = useRef('')
  const [sugestao, setSugestao] = useState('')

  const [previa, setPrevia] = useState<{ texto: string; tamanho: number; limite: number } | null>(null)
  const [erroPrevia, setErroPrevia] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)
  const [resultado, setResultado] = useState<CceCarta | null>(null)
  const [erroEnvio, setErroEnvio] = useState<string | null>(null)
  // Onde sai a etiqueta que a carta liberar (2026-12-02): antes ia para a impressora do conferente,
  // longe de quem faz a carta. Começa na última usada neste navegador (mesma do botão Etiqueta).
  const [impressoras, setImpressoras] = useState<ImpressoraEtiqueta[] | null>(null)
  const [destino, setDestino] = useState<DestinoEtiqueta | null>(null)
  const [etiqueta, setEtiqueta] = useState<VereditoEtiqueta>(null)
  const [mostrarAnteriores, setMostrarAnteriores] = useState(false)
  const [agindo, setAgindo] = useState<'reenviar' | 'reimportar' | null>(null)
  const debounce = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [recarga, setRecarga] = useState(0)

  // Reenviar carta completa (2026-11-19): nova carta repetindo transportadora, frete e volumes que a
  // nota tem hoje + as anteriores — quando a SEFAZ ficou com uma carta incompleta (ex.: sem os volumes).
  async function reenviar() {
    if (!dados) return
    const vaiTransmitir = dados.config.modo === 'gravar_e_transmitir' && !dados.config.dry_run
    if (!dados.config.dry_run) {
      const ok = await dialog.confirm({
        title: 'Reenviar carta completa?',
        message: `Vai nascer uma carta NOVA (sequência seguinte) repetindo o que a nota tem hoje: transportadora, frete e volumes, mais os textos livres das cartas anteriores. ${vaiTransmitir ? 'Ela será TRANSMITIDA à SEFAZ agora. Não tem volta.' : 'Ela fica "Não enviada" no Senior para o faturamento transmitir.'} Use quando a SEFAZ ficou com uma carta incompleta. Continuar?`,
        variant: vaiTransmitir ? 'danger' : 'warning',
        confirmText: vaiTransmitir ? 'Reenviar e transmitir' : 'Reenviar', cancelText: 'Voltar',
      })
      if (!ok) return
    }
    setAgindo('reenviar')
    setErroEnvio(null)
    try {
      const r = await cartaCorrecaoApi.reenviar(pedidoId, complemento)
      setResultado(r.carta)
      if (r.carta.efetiva) onAlterado?.(r.pedido)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { erro?: string } } }
      setErroEnvio(err.response?.data?.erro ?? 'Falha ao reenviar a carta.')
    } finally {
      setAgindo(null)
    }
  }

  // Carta do Separa autorizada na SEFAZ que foi apagada no Senior: grava de volta como autorizada
  async function reimportar() {
    if (!dados?.bloqueio?.carta_id) return
    const ok = await dialog.confirm({
      title: 'Reimportar carta no Senior?',
      message: 'A carta volta para a E140CCE já como "Autorizada", com o protocolo da SEFAZ. Nada é transmitido. Depois disso a nota aceita a próxima correção na sequência certa.',
      variant: 'warning', confirmText: 'Reimportar', cancelText: 'Voltar',
    })
    if (!ok) return
    setAgindo('reimportar')
    setErroEnvio(null)
    try {
      const r = await cartaCorrecaoApi.reimportar(dados.bloqueio.carta_id)
      if (r.simulada) setErroEnvio('Modo simulação: a reimportação foi só registrada, nada foi gravado no Senior.')
      setRecarga((n) => n + 1)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { erro?: string } } }
      setErroEnvio(err.response?.data?.erro ?? 'Falha ao reimportar a carta.')
    } finally {
      setAgindo(null)
    }
  }

  useEffect(() => {
    cartaCorrecaoApi.preparar(pedidoId)
      .then((d) => {
        setDados(d)
        if (d.pedido.tipo === 'pedido') {
          onCarregado?.({ id: d.pedido.id, nf_numero: d.nf?.numero ?? '', etiqueta_bloqueio: d.etiqueta_bloqueio })
        }
        const r = d.refazer
        if (r) {
          // carta do Separa apagada no Senior: pré-preenche para refazer com um clique
          if (r.codtra_novo && r.codtra_novo !== d.baseline.codtra) setEscolhida({ codtra: r.codtra_novo, nome: r.transportadora_nova })
          if ((r.frete_novo === 'C' || r.frete_novo === 'F') && r.frete_novo !== d.baseline.frete) setFrete(r.frete_novo)
          else if (d.pedido.frete === 'C' || d.pedido.frete === 'F') setFrete(d.pedido.frete)
          if (r.volumes_novo != null) setVolumes(String(r.volumes_novo))
          if (r.complemento) setComplemento(r.complemento)
        } else if (d.pedido.frete === 'C' || d.pedido.frete === 'F') {
          setFrete(d.pedido.frete)
        }
      })
      .catch((e) => setErroCarga(e?.response?.data?.erro ?? 'Não consegui carregar os dados da nota.'))
  }, [pedidoId, recarga])

  // impressoras para a etiqueta — só quando a carta pode soltar a 1ª etiqueta do documento
  useEffect(() => {
    if (!dados?.etiqueta_aguardando || impressoras !== null) return
    impressaoApi.impressoras()
      .then((d) => {
        setImpressoras(d.impressoras)
        const salva = lerUltimaImpressora()
        const inicial = d.impressoras.find((i) => String(i.id) === salva)
          ?? d.impressoras.find((i) => i.padrao) ?? d.impressoras[0]
        setDestino(inicial ? inicial.id : 'nao_imprimir')
      })
      .catch(() => { setImpressoras([]); setDestino('nao_imprimir') })
  }, [dados, impressoras])

  // busca de transportadoras (debounce) — só quando o usuário abre a troca
  useEffect(() => {
    if (!dados || dados.bloqueio || !buscarTransp) return
    if (debounce.current) clearTimeout(debounce.current)
    debounce.current = setTimeout(async () => {
      setBuscando(true)
      try {
        const r = await cartaCorrecaoApi.transportadoras(busca)
        setOpcoes(r.transportadoras)
      } catch {
        setOpcoes([])
      } finally {
        setBuscando(false)
      }
    }, 250)
    return () => { if (debounce.current) clearTimeout(debounce.current) }
  }, [busca, dados, buscarTransp])

  // comparações contra o "onde se lê" (baseline), não contra o valor cru da nota: depois de uma carta
  // do Separa apagada no Senior a nota já carrega o valor novo, e a carta precisa poder ser refeita
  const mudaTransportadora = !!escolhida && !!dados && escolhida.codtra !== dados.baseline.codtra
  const mudaFrete = !!frete && !!dados && frete !== dados.baseline.frete
  const volumesNum = volumes.trim() === '' ? null : Number(volumes)
  const volumesValido = volumesNum == null || (Number.isInteger(volumesNum) && volumesNum >= 1 && volumesNum <= 999)
  const mudaVolumes = volumesNum != null && volumesValido && !!dados && volumesNum !== (dados.baseline.volumes ?? -1)
  // Texto livre (cce_texto): o usuário escreve a carta inteira; o campo passa a ser obrigatório
  const textoLivre = dados?.config.texto === 'livre'
  const haMudanca = textoLivre
    ? complemento.trim().length > 0
    : mudaTransportadora || mudaFrete || mudaVolumes || complemento.trim().length > 0

  // texto livre: monta a sugestão a partir das escolhas e põe no campo, se ele não foi editado
  useEffect(() => {
    if (!dados || dados.bloqueio || !textoLivre || !volumesValido) return
    const t = setTimeout(async () => {
      try {
        const p = await cartaCorrecaoApi.previa(pedidoId, { codtra: escolhida?.codtra ?? '', frete, volumes, complemento: '' })
        setComplemento((atual) => (atual === sugestaoRef.current ? p.sugestao : atual))
        sugestaoRef.current = p.sugestao
        setSugestao(p.sugestao)
      } catch {
        /* a prévia abaixo mostra o erro */
      }
    }, 300)
    return () => clearTimeout(t)
  }, [dados, escolhida, frete, volumes, pedidoId, textoLivre, volumesValido])

  // prévia do texto
  useEffect(() => {
    if (!dados || dados.bloqueio || !haMudanca || !volumesValido) { setPrevia(null); return }
    const t = setTimeout(async () => {
      setErroPrevia(null)
      try {
        const p = await cartaCorrecaoApi.previa(pedidoId, { codtra: escolhida?.codtra ?? '', frete, volumes, complemento })
        setPrevia({ texto: p.texto, tamanho: p.tamanho, limite: p.limite })
      } catch (e: unknown) {
        const err = e as { response?: { data?: { erro?: string } } }
        setErroPrevia(err.response?.data?.erro ?? 'Falha ao montar a prévia.')
      }
    }, 300)
    return () => clearTimeout(t)
  }, [dados, escolhida, frete, volumes, complemento, pedidoId, haMudanca, volumesValido])

  const textoLongo = !!previa && previa.tamanho > previa.limite
  // A carta só solta a etiqueta quando muda volumes ou transportadora (carta_correcao._disparar_etiqueta)
  const perguntaEtiqueta = !!dados?.etiqueta_aguardando && (mudaVolumes || mudaTransportadora)
  const podeConfirmar = !!dados && !dados.bloqueio && haMudanca && volumesValido && !textoLongo && !enviando
    && dados.config.modo !== 'desligado' && (!perguntaEtiqueta || destino !== null)

  async function confirmar() {
    if (!dados) return
    const vaiTransmitir = dados.config.modo === 'gravar_e_transmitir' && !dados.config.dry_run
    const oQue = [
      mudaTransportadora ? 'a transportadora' : '',
      mudaFrete ? 'o frete' : '',
      mudaVolumes ? 'a quantidade de volumes' : '',
    ].filter(Boolean).join(', ') || 'o texto da carta'
    const aviso = vaiTransmitir
      ? `A carta vai ser TRANSMITIDA à SEFAZ agora. Autorizada, o Senior passa a ter ${oQue} da nota com o valor novo. Isso não tem volta. Continuar?`
      : `A carta vai ser gravada no Senior como "Não enviada" e ${oQue} da nota vai ser alterado. Continuar?`
    if (!dados.config.dry_run) {
      const ok = await dialog.confirm({
        title: vaiTransmitir ? 'Gravar e transmitir à SEFAZ' : 'Gravar carta no Senior',
        message: aviso, variant: vaiTransmitir ? 'danger' : 'warning',
        confirmText: vaiTransmitir ? 'Gravar e transmitir' : 'Gravar', cancelText: 'Voltar',
      })
      if (!ok) return
    }
    setEnviando(true)
    setErroEnvio(null)
    try {
      const etiquetaEm = perguntaEtiqueta && destino !== null ? { etiqueta_impressora_id: destino } : {}
      if (perguntaEtiqueta && typeof destino === 'number') guardarUltimaImpressora(String(destino))
      const r = await cartaCorrecaoApi.executar(pedidoId, { codtra: escolhida?.codtra ?? '', frete, volumes, complemento, ...etiquetaEm })
      setEtiqueta(r.etiqueta ?? null)
      setResultado(r.carta)
      if (r.carta.efetiva) onAlterado?.(r.pedido)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { erro?: string } } }
      setErroEnvio(err.response?.data?.erro ?? 'Falha ao gravar a carta.')
    } finally {
      setEnviando(false)
    }
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4" onClick={onFechar}>
      <div
        className="bg-surface-card border border-surface-border rounded-2xl w-full max-w-2xl max-h-[92vh] overflow-y-auto p-5 sm:p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 mb-3">
          <div>
            <h2 className="text-lg font-bold text-ink flex items-center gap-2"><IconeCaminhao /> Corrigir nota fiscal</h2>
            <p className="text-xs text-ink-muted">Carta de correção eletrônica (CC-e) gravada no Senior: transportadora, frete e volumes</p>
          </div>
          <button onClick={onFechar} className="text-ink-muted hover:text-ink min-h-[44px] min-w-[44px] text-xl" aria-label="Fechar">×</button>
        </div>

        {erroCarga && <p className="text-sm text-red-600 dark:text-red-400">{erroCarga}</p>}
        {!dados && !erroCarga && <p className="text-sm text-ink-muted">Consultando o Senior…</p>}

        {dados && (
          <>
            {/* Cabeçalho do documento */}
            <div className="rounded-xl border border-surface-border bg-surface-elev/40 p-3 text-sm mb-4">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold text-ink">
                  {dados.nf ? `NF ${dados.nf.numero}` : `Pedido ${dados.pedido.numero_externo}`}
                </span>
                {dados.nf && (
                  <span className="text-xs text-ink-subtle">filial {dados.nf.codfil} · série {dados.nf.codsnf}</span>
                )}
                {dados.nf && dados.pedido.tipo === 'pedido' && (
                  <span className="text-xs text-ink-subtle">· pedido {dados.pedido.numero_externo}</span>
                )}
                {dados.situacao.disponivel && dados.situacao.encontrada && (
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${dados.situacao.autorizada
                    ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300'
                    : 'bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300'}`}>
                    NF-e {dados.situacao.sitdoe_label || dados.situacao.sitdoe}
                  </span>
                )}
              </div>
              <p className="text-ink-muted truncate">{dados.pedido.cliente || '—'}</p>
              <p className="text-ink mt-1">
                Hoje: <strong>{dados.pedido.transportadora || 'sem transportadora'}</strong>
                {dados.pedido.codtra && <span className="text-ink-subtle"> ({dados.pedido.codtra})</span>}
                {dados.pedido.frete_label && <span className="text-ink-subtle"> · {dados.pedido.frete_label}</span>}
                {dados.nf && (
                  <span className="text-ink-subtle"> · {dados.volumes.nf ?? '?'} volume(s) na nota</span>
                )}
              </p>
              {!dados.situacao.disponivel && !dados.bloqueio && (
                <p className="text-xs text-amber-700 dark:text-amber-400 mt-1">
                  Não consegui ler a situação eletrônica no Senior ({dados.situacao.erro}). O ERP valida ao gravar.
                </p>
              )}
            </div>

            {dados.bloqueio ? (
              <div className="rounded-xl border border-red-200 dark:border-red-500/30 bg-red-50 dark:bg-red-500/10 p-3 text-sm text-red-800 dark:text-red-300 space-y-2">
                <p>{dados.bloqueio.mensagem}</p>
                {dados.bloqueio.codigo === 'carta_sumiu_senior' && dados.bloqueio.reimportavel && (
                  <button
                    onClick={reimportar}
                    disabled={agindo !== null}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 px-4 min-h-[40px] text-xs font-semibold disabled:opacity-50"
                  >
                    {agindo === 'reimportar' ? 'Reimportando…' : 'Reimportar carta no Senior'}
                  </button>
                )}
                {['carta_pendente_senior', 'carta_rejeitada_senior', 'carta_sumiu_senior', 'carta_sem_retorno_senior', 'carta_sobra_senior'].includes(dados.bloqueio.codigo) && (
                  <button
                    onClick={() => setRecarga((n) => n + 1)}
                    className="ml-2 text-xs underline underline-offset-2"
                  >
                    Já foi resolvido no Senior? Conferir de novo
                  </button>
                )}
                {erroEnvio && <p className="text-xs">{erroEnvio}</p>}
              </div>
            ) : resultado ? (
              <Resultado
                carta={resultado} onFechar={onFechar} etiqueta={etiqueta}
                destino={perguntaEtiqueta
                  ? (destino === 'nao_imprimir' ? 'nao_imprimir' : impressoras?.find((i) => i.id === destino)?.nome ?? null)
                  : null}
              />
            ) : (
              <>
                {dados.config.modo === 'desligado' && (
                  <div className="rounded-xl border border-amber-200 dark:border-amber-500/30 bg-amber-50 dark:bg-amber-500/10 p-3 text-sm text-amber-800 dark:text-amber-300 mb-3">
                    Carta de correção está <strong>desligada</strong> na configuração. Um admin liga em Gestão → Cartas de correção.
                  </div>
                )}
                {dados.config.dry_run && dados.config.modo !== 'desligado' && (
                  <div className="rounded-xl border border-blue-200 dark:border-blue-500/30 bg-blue-50 dark:bg-blue-500/10 p-3 text-sm text-blue-800 dark:text-blue-300 mb-3">
                    <strong>Modo simulação (dry-run):</strong> o sistema monta tudo e registra, mas não chama o Senior. Nada muda na nota.
                  </div>
                )}

                {dados.refazer && (
                  <div className="rounded-xl border border-amber-200 dark:border-amber-500/30 bg-amber-50 dark:bg-amber-500/10 p-3 text-sm text-amber-900 dark:text-amber-200 mb-3">
                    <strong>Carta apagada no Senior.</strong> A carta de {fmt(dados.refazer.criado_em)} ({resumoMudancas(dados.refazer) || 'texto complementar'}) não está mais na nota.
                    A nota ficou com os valores novos, mas o documento autorizado não — por isso a carta refeita diz "onde se lê" os valores de antes.
                    Os campos já vieram preenchidos: confira e grave.
                  </div>
                )}

                {/* Cartas anteriores */}
                {dados.cartas_anteriores.disponivel ? (
                  dados.cartas_anteriores.cartas.length > 0 && (
                    <div className="mb-3 text-sm">
                      <button onClick={() => setMostrarAnteriores((v) => !v)} className="text-blue-600 dark:text-blue-400 text-xs min-h-[32px]">
                        {dados.cartas_anteriores.cartas.length} carta(s) anterior(es) nesta nota — {mostrarAnteriores ? 'ocultar' : 'ver'}
                      </button>
                      {mostrarAnteriores && (
                        <ul className="mt-1 space-y-1">
                          {dados.cartas_anteriores.cartas.map((c, i) => (
                            <li key={i} className="rounded-lg bg-surface-elev/50 p-2 text-xs text-ink">
                              <span className="text-ink-subtle">{c.data} {c.hora} · {c.sitcce_label}{c.protocolo ? ` · prot. ${c.protocolo}` : ''}</span>
                              <p className="mt-0.5 whitespace-pre-wrap">{c.texto}</p>
                            </li>
                          ))}
                        </ul>
                      )}
                      <p className="text-xs text-ink-subtle mt-1">A última carta substitui as anteriores: o texto novo leva o que continua valendo — só a última frase de transportadora, de frete e de volumes, mais os textos livres.</p>
                    </div>
                  )
                ) : (
                  <p className="text-xs text-amber-700 dark:text-amber-400 mb-3">
                    Não consegui ler as cartas anteriores no Senior ({dados.cartas_anteriores.erro}). Se a nota já tem carta, o texto dela precisa entrar no complemento.
                  </p>
                )}

                {/* Transportadora nova (opcional) */}
                <label className="block text-xs font-semibold text-ink-muted uppercase tracking-wide mb-1">Transportadora</label>
                {escolhida ? (
                  <div className="flex items-center gap-2 mb-3">
                    <div className={`${INPUT} flex items-center justify-between`}>
                      <span><strong>{escolhida.nome}</strong> <span className="text-ink-subtle">({escolhida.codtra})</span></span>
                      <button onClick={() => { setEscolhida(null); setBusca('') }} className="text-xs text-blue-600 dark:text-blue-400 ml-2">trocar</button>
                    </div>
                  </div>
                ) : !buscarTransp ? (
                  <div className="flex items-center gap-2 mb-3">
                    <div className={`${INPUT} flex items-center justify-between text-ink-muted`}>
                      <span>Manter {dados.pedido.transportadora || 'sem transportadora'}</span>
                      <button onClick={() => setBuscarTransp(true)} className="text-xs text-blue-600 dark:text-blue-400 ml-2 min-h-[32px]">trocar</button>
                    </div>
                  </div>
                ) : (
                  <div className="mb-3">
                    <div className="flex items-center gap-2">
                      <input
                        autoFocus
                        value={busca}
                        onChange={(e) => setBusca(e.target.value)}
                        placeholder="Buscar por nome ou código no Senior"
                        className={INPUT}
                      />
                      <button onClick={() => { setBuscarTransp(false); setBusca('') }} className="text-xs text-ink-muted hover:text-ink min-h-[44px] px-2">manter</button>
                    </div>
                    <div className="mt-1 max-h-48 overflow-y-auto rounded-lg border border-surface-border divide-y divide-surface-border">
                      {buscando && opcoes.length === 0 && <p className="p-2 text-xs text-ink-subtle">Buscando…</p>}
                      {!buscando && opcoes.length === 0 && <p className="p-2 text-xs text-ink-subtle">Nenhuma transportadora encontrada.</p>}
                      {opcoes.map((t) => (
                        <button
                          key={t.codtra}
                          onClick={() => setEscolhida(t)}
                          className={`w-full text-left px-3 py-2 text-sm min-h-[40px] hover:bg-surface-elev ${t.codtra === dados.baseline.codtra ? 'text-ink-subtle' : 'text-ink'}`}
                        >
                          {t.nome} <span className="text-ink-subtle text-xs">({t.codtra}){t.codtra === dados.baseline.codtra ? ' · atual' : ''}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {/* Frete + Volumes lado a lado */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase tracking-wide mb-1">Frete</label>
                    <select value={frete} onChange={(e) => setFrete(e.target.value as '' | 'C' | 'F')} className={INPUT}>
                      <option value="">Manter como está{dados.pedido.frete_label ? ` (${dados.pedido.frete_label})` : ''}</option>
                      <option value="C">Entrega — por conta do emitente (CIF)</option>
                      <option value="F">Retira — por conta do destinatário (FOB)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase tracking-wide mb-1">Quantidade de volumes</label>
                    <div className="flex items-center gap-2">
                      <input
                        type="number" min={1} max={999} inputMode="numeric"
                        value={volumes}
                        onChange={(e) => setVolumes(e.target.value)}
                        placeholder={`Manter (${dados.volumes.nf ?? '?'} na nota)`}
                        className={`${INPUT} ${!volumesValido ? 'border-red-400' : ''}`}
                      />
                      {dados.volumes.separa > 0 && dados.volumes.separa !== dados.volumes.nf && volumesNum !== dados.volumes.separa && (
                        <button
                          onClick={() => setVolumes(String(dados.volumes.separa))}
                          title="Usar a quantidade de volumes montada na conferência"
                          className="shrink-0 text-xs text-blue-600 dark:text-blue-400 min-h-[44px] px-1 whitespace-nowrap"
                        >
                          usar {dados.volumes.separa} do Separa
                        </button>
                      )}
                    </div>
                    {!volumesValido && <p className="text-xs text-red-600 dark:text-red-400 mt-1">Inteiro de 1 a 999.</p>}
                  </div>
                </div>

                {/* Complemento (texto montado) ou o texto inteiro (texto livre) */}
                <div className="flex items-center justify-between gap-2 mb-1">
                  <label className="block text-xs font-semibold text-ink-muted uppercase tracking-wide">
                    {textoLivre ? 'Texto da carta' : 'Complemento (opcional)'}
                  </label>
                  {textoLivre && complemento !== sugestao && sugestao && (
                    <button
                      type="button"
                      onClick={() => setComplemento(sugestao)}
                      className="text-xs text-blue-600 dark:text-blue-400 underline underline-offset-2 min-h-[28px]"
                      title="Volta ao texto montado pelo sistema para as escolhas acima"
                    >
                      Remontar pelo sistema
                    </button>
                  )}
                </div>
                <textarea
                  value={complemento}
                  onChange={(e) => setComplemento(e.target.value)}
                  rows={textoLivre ? 4 : 2}
                  placeholder={textoLivre
                    ? 'Escolha transportadora, frete ou volumes acima e o texto é montado aqui. Edite, apague ou escreva outro.'
                    : 'Texto livre que entra na carta junto com as correções'}
                  className={`${INPUT} mb-3`}
                />

                {/* Prévia */}
                {haMudanca && volumesValido && (
                  <div className="rounded-xl border border-surface-border bg-surface-elev/40 p-3 mb-3">
                    <div className="flex items-center justify-between text-xs text-ink-muted mb-1">
                      <span className="font-semibold uppercase tracking-wide">Texto da carta</span>
                      {previa && <span className={textoLongo ? 'text-red-600 dark:text-red-400 font-semibold' : ''}>{previa.tamanho}/{previa.limite}</span>}
                    </div>
                    {erroPrevia ? (
                      <p className="text-sm text-red-600 dark:text-red-400">{erroPrevia}</p>
                    ) : previa ? (
                      previa.texto
                        ? <p className="text-sm text-ink whitespace-pre-wrap font-mono">{previa.texto}</p>
                        : <p className="text-sm text-ink-subtle italic">{textoLivre ? 'Escreva o texto da carta.' : 'Nada a corrigir: troque a transportadora, o frete, os volumes ou escreva um complemento.'}</p>
                    ) : (
                      <p className="text-sm text-ink-subtle">Montando…</p>
                    )}
                  </div>
                )}
                {!haMudanca && (
                  <p className="text-xs text-ink-subtle mb-3">
                    {textoLivre
                      ? 'Texto livre (configuração): o sistema monta o texto no campo a partir do que você escolher acima; você pode editar, apagar tudo ou escrever outro.'
                      : 'Escolha o que corrigir: transportadora, frete, quantidade de volumes ou um complemento.'}
                  </p>
                )}

                {perguntaEtiqueta && (
                  <div className="mb-3">
                    <label className="block text-xs font-semibold text-ink-muted uppercase tracking-wide mb-1">
                      Imprimir a etiqueta de volume em
                    </label>
                    {impressoras === null ? (
                      <p className="text-sm text-ink-subtle">Carregando impressoras…</p>
                    ) : (
                      <select
                        value={destino === null ? '' : String(destino)}
                        onChange={(e) => setDestino(e.target.value === 'nao_imprimir' ? 'nao_imprimir' : Number(e.target.value))}
                        className={INPUT}
                      >
                        {impressoras.map((i) => (
                          <option key={i.id} value={i.id}>{i.nome}{i.mesa ? ` — ${i.mesa}` : ''}</option>
                        ))}
                        <option value="nao_imprimir">Não imprimir agora</option>
                      </select>
                    )}
                    <p className="text-xs text-ink-subtle mt-1">
                      Este documento ainda não teve etiqueta: ela sai assim que a nota for corrigida
                      {destino === 'nao_imprimir' ? ' — ou fica em Gestão → Etiquetas para imprimir depois.' : '.'}
                    </p>
                  </div>
                )}

                {erroEnvio && <p className="text-sm text-red-600 dark:text-red-400 mb-3">{erroEnvio}</p>}

                <div className="flex items-center justify-end gap-2 flex-wrap">
                  {dados.pode_reenviar && (
                    <button
                      onClick={reenviar}
                      disabled={agindo !== null || enviando}
                      title="Nova carta repetindo transportadora, frete e volumes que a nota tem hoje + os textos livres das cartas anteriores. Para quando a SEFAZ ficou com uma carta incompleta."
                      className="mr-auto px-3 min-h-[44px] rounded-lg border border-surface-border text-xs font-semibold text-ink hover:bg-surface-elev disabled:opacity-50"
                    >
                      {agindo === 'reenviar' ? 'Reenviando…' : '↻ Reenviar carta completa'}
                    </button>
                  )}
                  <button onClick={onFechar} className="px-4 min-h-[44px] rounded-lg text-sm text-ink-muted hover:text-ink">Cancelar</button>
                  <button
                    onClick={confirmar}
                    disabled={!podeConfirmar}
                    className="bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 px-5 min-h-[44px] rounded-lg text-sm font-semibold disabled:opacity-40"
                  >
                    {enviando ? 'Gravando…'
                      : dados.config.dry_run ? 'Simular'
                      : dados.config.modo === 'gravar_e_transmitir' ? 'Gravar e transmitir'
                      : 'Gravar no Senior'}
                  </button>
                </div>
              </>
            )}

            {/* Cartas já feitas pelo Separa nesta nota */}
            {dados.cartas_separa.length > 0 && !resultado && (
              <div className="mt-5 pt-4 border-t border-surface-border">
                <p className="text-xs font-semibold text-ink-muted uppercase tracking-wide mb-2">Feitas pelo Separa</p>
                <ul className="space-y-1.5">
                  {dados.cartas_separa.map((c) => (
                    <li key={c.id} className="flex items-start gap-2 text-xs">
                      <ChipStatusCarta carta={c} />
                      <span className="text-ink">
                        {fmt(c.criado_em)} · {c.usuario ?? '—'} · {resumoMudancas(c) || '—'}
                        {c.seqeve != null && <span className="text-ink-subtle"> · seq. {c.seqeve} no Senior</span>}
                        {c.erro && <span className="text-red-600 dark:text-red-400"> — {c.erro}</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}

/** O que aconteceu com a etiqueta de volume que a carta podia soltar (2026-12-02). */
function textoEtiqueta(carta: CceCarta, etiqueta: VereditoEtiqueta, destino: string | null): string | null {
  if (etiqueta?.resultado === 'enfileirada') return `Etiqueta de volume enviada para ${etiqueta.impressora}.`
  if (etiqueta?.mensagem) return `Etiqueta de volume não saiu: ${etiqueta.mensagem}`
  if (!destino) return null
  if (destino === 'nao_imprimir') return 'Etiqueta de volume não impressa — fica em Gestão → Etiquetas.'
  if (carta.status === 'aguardando_sde' || (carta.status === 'transmitida' && carta.erro)) {
    return `A etiqueta de volume sai em ${destino} quando o Senior atualizar a nota.`
  }
  return null
}

function Resultado({ carta, onFechar, etiqueta, destino }: {
  carta: CceCarta; onFechar: () => void
  etiqueta: VereditoEtiqueta
  /** nome da impressora escolhida, 'nao_imprimir' ou null (a carta não perguntou) */
  destino: string | null
}) {
  const ok = carta.status === 'gravada' || carta.status === 'transmitida' || carta.status === 'simulada' || carta.status === 'aguardando_sde'
  const avisoEtiqueta = textoEtiqueta(carta, etiqueta, destino)
  return (
    <div className={`rounded-xl border p-4 text-sm ${ok
      ? 'border-emerald-200 dark:border-emerald-500/30 bg-emerald-50 dark:bg-emerald-500/10'
      : 'border-orange-200 dark:border-orange-500/30 bg-orange-50 dark:bg-orange-500/10'}`}>
      <div className="flex items-center gap-2 mb-2">
        <ChipStatusCarta carta={carta} />
        <span className="font-semibold text-ink">
          {carta.status === 'simulada' && 'Simulação registrada — nada foi enviado ao Senior.'}
          {carta.status === 'gravada' && 'Carta gravada no Senior como "Não enviada". O faturamento transmite por lá.'}
          {carta.status === 'transmitida' && (carta.erro ? 'Carta autorizada na SEFAZ. Falta o Senior atualizar a nota.' : 'Carta transmitida e autorizada.')}
          {carta.status === 'aguardando_sde' && 'Carta enviada; a autorização ainda não chegou. A nota só muda depois dela. Não refaça a correção; o Separa confere sozinho.'}
          {carta.status === 'erro_transmitir' && 'A transmissão falhou. A nota não foi alterada.'}
          {carta.status === 'erro_gravar' && 'O Senior não aceitou a carta.'}
        </span>
      </div>
      <p className="text-ink">{carta.nf_numero && <span className="text-ink-subtle">NF {carta.nf_numero} · </span>}{resumoMudancas(carta) || 'texto complementar'}</p>
      {carta.protocolo && <p className="text-xs text-ink-muted mt-1">Protocolo {carta.protocolo}{carta.autorizada_em ? ` · ${carta.autorizada_em}` : ''}</p>}
      {carta.erro && <p className="text-xs text-red-700 dark:text-red-300 mt-1">{carta.erro}</p>}
      <p className="text-xs text-ink-subtle mt-2 font-mono whitespace-pre-wrap">{carta.texto}</p>
      {(carta.status === 'gravada' || (carta.status === 'transmitida' && !carta.erro)) && carta.codtra_novo !== carta.codtra_anterior
        && etiqueta?.resultado !== 'enfileirada' && (
        <p className="text-xs text-ink-muted mt-2">A etiqueta de volume pode ser reimpressa com a transportadora nova.</p>
      )}
      {avisoEtiqueta && <p className="text-sm font-medium text-ink mt-2">{avisoEtiqueta}</p>}
      <div className="flex justify-end mt-3">
        <button onClick={onFechar} className="bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 px-5 min-h-[44px] rounded-lg text-sm font-semibold">Fechar</button>
      </div>
    </div>
  )
}
