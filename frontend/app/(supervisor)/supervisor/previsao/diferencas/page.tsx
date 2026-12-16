'use client'
import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import {
  previsaoDiferencasApi, type DiferencaNota, type DiferencaOrdem, type DiferencaProduto,
  type DiferencaSentido, type PrevisaoDiferencas,
} from '@/lib/api'
import { HistoricoBotao } from '@/components/pedidos/HistoricoPedido'
import { useToast } from '@/components/Toast'

/**
 * Gestão → Previsão → Notas com diferença (2026-12-15, pedido da chefia).
 * A lista por trás do gráfico "Previsto × real" do card "De onde vêm os números": cada conferência
 * concluída no período com as leituras que a regra previu e as que o conferente fez. Abrir a nota
 * mostra produto por produto o que o cadastro tem e como foi lançado — é onde se vê se a
 * diferença é de cadastro. Regra em apps/pedidos/previsao_diferencas.py.
 */

const PERIODOS = [7, 15, 30]
const SENTIDOS: { valor: DiferencaSentido; rotulo: string }[] = [
  { valor: 'diferenca', rotulo: 'Com diferença' },
  { valor: 'previsto', rotulo: 'Previsto a mais' },
  { valor: 'real', rotulo: 'Real a mais' },
  { valor: 'todas', rotulo: 'Todas' },
]

const num = (n: number | null | undefined, casas = 0) =>
  n === null || n === undefined ? '—' : n.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas })
const sinal = (n: number) => (n > 0 ? `+${num(n)}` : num(n))
const ddmm = (iso: string) => iso.split('-').reverse().slice(0, 2).join('/')

function fmt(iso: string) {
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

/** Previsto a mais (o cadastro manda ler mais do que se lê) em âmbar; real a mais em azul. */
function corDif(dif: number) {
  if (dif < 0) return 'text-amber-700 dark:text-amber-400'
  if (dif > 0) return 'text-blue-700 dark:text-blue-400'
  return 'text-ink-subtle'
}

function lancouTexto(lancou: [number, number][]) {
  if (!lancou.length) return '—'
  return lancou.map(([q, n]) => `${num(n)} × ${q <= 1 ? '1 peça' : `${num(q)} peças`}`).join(' · ')
}

export default function PrevisaoDiferencasPage() {
  const [dias, setDias] = useState(30)
  const [sentido, setSentido] = useState<DiferencaSentido>('diferenca')
  const [ordem, setOrdem] = useState<DiferencaOrdem>('diferenca')
  const [semMult, setSemMult] = useState(false)
  const [busca, setBusca] = useState('')
  const [buscaAplicada, setBuscaAplicada] = useState('')
  const [pagina, setPagina] = useState(1)
  const [dados, setDados] = useState<PrevisaoDiferencas | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [erro, setErro] = useState('')
  const [exportando, setExportando] = useState(false)
  const [aberta, setAberta] = useState<number | null>(null)
  const [produtos, setProdutos] = useState<Record<number, DiferencaProduto[] | 'erro'>>({})
  const toast = useToast()
  const pedido = useRef(0)

  const carregar = useCallback(async (atualizar = false) => {
    const meu = ++pedido.current
    setCarregando(true)
    setErro('')
    try {
      const r = await previsaoDiferencasApi.listar({ dias, sentido, ordem, busca: buscaAplicada, semMult, pagina, atualizar })
      if (meu !== pedido.current) return     // chegou uma resposta mais nova
      setDados(r)
      if (atualizar) { setProdutos({}); setAberta(null) }   // os produtos guardados são do cálculo anterior
    } catch (e: any) {
      if (meu !== pedido.current) return
      setErro(e?.response?.status === 403 ? 'Só o Supervisor de Pátio e o admin veem este relatório.' : 'Erro ao carregar o relatório')
    } finally {
      if (meu === pedido.current) setCarregando(false)
    }
  }, [dias, sentido, ordem, buscaAplicada, semMult, pagina])

  useEffect(() => { carregar() }, [carregar])

  // a busca espera a pessoa parar de digitar
  useEffect(() => {
    const t = setTimeout(() => { setBuscaAplicada(busca.trim()); setPagina(1) }, 400)
    return () => clearTimeout(t)
  }, [busca])

  const abrir = async (n: DiferencaNota) => {
    if (aberta === n.id) { setAberta(null); return }
    setAberta(n.id)
    if (produtos[n.id] && produtos[n.id] !== 'erro') return
    try {
      const r = await previsaoDiferencasApi.nota(n.id)
      setProdutos((p) => ({ ...p, [n.id]: r.produtos }))
    } catch {
      setProdutos((p) => ({ ...p, [n.id]: 'erro' }))
    }
  }

  const exportar = async () => {
    setExportando(true)
    try {
      const { arquivo, nome } = await previsaoDiferencasApi.exportar(dias)
      const url = URL.createObjectURL(arquivo)
      const a = document.createElement('a')
      a.href = url
      a.download = nome
      a.click()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
    } catch {
      toast.erro('Não foi possível gerar o arquivo', { detalhe: 'Tente de novo. Se repetir, avise a TI.' })
    } finally {
      setExportando(false)
    }
  }

  const r = dados?.resumo
  const mudar = (f: () => void) => { f(); setPagina(1); setAberta(null) }

  return (
    <div className="p-4 pb-2 flex flex-col lg:h-[calc(100dvh-3.5rem)]">
      <div className="flex flex-wrap items-start justify-between gap-x-2 mb-3 shrink-0">
        <div>
          <Link href="/supervisor/previsao" className="text-sm text-blue-600 dark:text-blue-400">← Previsão</Link>
          <h1 className="text-2xl font-semibold text-ink">Previsão: notas com diferença</h1>
          <p className="text-sm text-ink-muted">
            Leituras que a regra previu × leituras que o conferente fez, em cada conferência concluída
            {dados && <> de {ddmm(dados.de)} a {ddmm(dados.ate)}</>}. Toque numa nota para ver produto por produto.
          </p>
        </div>
        <div className="flex items-center gap-2 ml-auto">
          <button onClick={() => carregar(true)} disabled={carregando} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2 disabled:opacity-50">
            {carregando ? 'Atualizando…' : 'Atualizar'}
          </button>
          <button
            onClick={exportar}
            disabled={exportando || !r?.documentos}
            title="Baixar todas as notas do período e os produtos com diferença"
            className="px-4 h-11 rounded-lg border border-surface-border text-sm font-semibold text-ink hover:bg-surface-elev disabled:opacity-50"
          >
            {exportando ? 'Gerando…' : 'Excel'}
          </button>
        </div>
      </div>

      {/* Resumo do período: não muda com os filtros */}
      {r && (
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2 mb-3 shrink-0">
          <Quadro titulo="Conferências" valor={num(r.documentos)} texto={`${num(r.exatas)} sem diferença · ${num(r.ate_10)} até 10%`} />
          <Quadro titulo="Leituras previstas" valor={num(r.previsto)} texto="pela regra, com o cadastro de hoje" />
          <Quadro titulo="Leituras reais" valor={num(r.real)} texto={`correção × ${num(r.fator, 2)} (real ÷ previsto)`} />
          <Quadro titulo="Previsto a mais" cor="text-amber-700 dark:text-amber-400" valor={num(r.previsto_a_mais.leituras)}
            texto={`leituras em ${num(r.previsto_a_mais.documentos)} notas com mais de 10%`} />
          <Quadro titulo="Real a mais" cor="text-blue-700 dark:text-blue-400" valor={num(r.real_a_mais.leituras)}
            texto={`leituras em ${num(r.real_a_mais.documentos)} notas com mais de 10%`} />
          <Quadro titulo="As 20 maiores" valor={`${num(r.parte_das_20_maiores)}%`} texto="de toda a diferença do período" />
        </div>
      )}

      {/* Filtros */}
      <div className="flex flex-wrap items-end gap-x-4 gap-y-2 mb-3 shrink-0">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Período">
          {PERIODOS.map((d) => (
            <Chip key={d} ativo={dias === d} onClick={() => mudar(() => setDias(d))} rotulo={`${d} dias`} />
          ))}
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Mostrar">
          {SENTIDOS.map((s) => (
            <Chip key={s.valor} ativo={sentido === s.valor} onClick={() => mudar(() => setSentido(s.valor))} rotulo={s.rotulo} />
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm text-ink min-h-[44px]">
          <input type="checkbox" checked={semMult} onChange={(e) => mudar(() => setSemMult(e.target.checked))} className="w-5 h-5" />
          Só com produto sem multiplicador
        </label>
        <label className="flex flex-col text-xs text-ink-muted">
          Ordem
          <select
            value={ordem}
            onChange={(e) => mudar(() => setOrdem(e.target.value as DiferencaOrdem))}
            className="mt-0.5 bg-surface-card border border-surface-border text-ink rounded-lg px-2 text-sm min-h-[44px]"
          >
            <option value="diferenca">Maior diferença em leituras</option>
            <option value="pct">Maior diferença em %</option>
            <option value="recentes">Mais recentes</option>
          </select>
        </label>
        <label className="flex flex-col text-xs text-ink-muted flex-1 min-w-[180px] max-w-sm">
          Procurar
          <input
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Nº, cliente ou conferente"
            className="mt-0.5 bg-surface-card border border-surface-border text-ink rounded-lg px-3 text-sm min-h-[44px]"
          />
        </label>
      </div>

      {erro && <p className="text-red-500 mb-3 shrink-0">{erro}</p>}
      {!dados && !erro && <p className="text-ink-muted">Montando o relatório… (pode levar alguns segundos)</p>}

      {dados && (
        <>
          <p className="text-sm text-ink-muted mb-2 shrink-0">
            <strong className="text-ink">{num(dados.total)}</strong> nota(s)
            {dados.paginas > 1 && <> · página {dados.pagina} de {dados.paginas}</>}
            {' · '}diferença = real − previsto:{' '}
            <span className="text-amber-700 dark:text-amber-400 font-semibold">negativa</span> = a regra previu leituras a mais,{' '}
            <span className="text-blue-700 dark:text-blue-400 font-semibold">positiva</span> = o conferente fez leituras a mais
          </p>

          {dados.linhas.length === 0 ? (
            <p className="text-ink-subtle text-sm py-6">Nenhuma nota com esses filtros.</p>
          ) : (
            <div className={`lg:flex-1 lg:min-h-0 overflow-auto bg-surface-card border border-surface-border rounded-xl ${carregando ? 'opacity-60' : ''}`}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-ink-muted whitespace-nowrap [&>th]:sticky [&>th]:top-0 [&>th]:z-10 [&>th]:bg-surface-elev [&>th]:shadow-[inset_0_-1px_0_rgb(var(--surface-border))]">
                    <th className="px-3 py-2 font-semibold">Documento</th>
                    <th className="px-3 py-2 font-semibold">Cliente</th>
                    <th className="px-3 py-2 font-semibold">Conferente</th>
                    <th className="px-3 py-2 font-semibold">Concluída</th>
                    <th className="px-3 py-2 font-semibold text-right">Peças</th>
                    <th className="px-3 py-2 font-semibold text-right">Previsto</th>
                    <th className="px-3 py-2 font-semibold text-right">Real</th>
                    <th className="px-3 py-2 font-semibold text-right">Diferença</th>
                    <th className="px-3 py-2 font-semibold text-right">Desfeitas</th>
                    <th className="px-3 py-2 font-semibold">Maior diferença</th>
                    <th className="px-3 py-2 font-semibold"><span className="sr-only">Histórico</span></th>
                  </tr>
                </thead>
                <tbody>
                  {dados.linhas.map((n) => (
                    <Fragment key={n.id}>
                      <tr
                        onClick={() => abrir(n)}
                        className={`border-b border-surface-border align-top cursor-pointer hover:bg-surface-elev ${aberta === n.id ? 'bg-surface-elev' : ''}`}
                      >
                        <td className="px-3 py-2 whitespace-nowrap">
                          <button
                            type="button"
                            aria-expanded={aberta === n.id}
                            className="font-bold text-ink text-left"
                            onClick={(e) => { e.stopPropagation(); abrir(n) }}
                          >
                            <span className="inline-block w-4 text-ink-subtle">{aberta === n.id ? '▾' : '▸'}</span>
                            {n.tipo === 'nota_fiscal' ? 'NF' : 'Pedido'} {n.numero}
                          </button>
                          {n.tipo !== 'nota_fiscal' && n.nf_numero && <div className="text-xs text-ink-subtle pl-4">NF {n.nf_numero}</div>}
                        </td>
                        <td className="px-3 py-2 text-ink min-w-[180px]">{n.cliente || '—'}</td>
                        <td className="px-3 py-2 text-ink whitespace-nowrap">{n.conferente || '—'}</td>
                        <td className="px-3 py-2 text-ink whitespace-nowrap tabular-nums">{fmt(n.concluida_em)}</td>
                        <td className="px-3 py-2 text-ink text-right tabular-nums">{num(n.pecas)}</td>
                        <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">
                          <div className="text-ink font-semibold">{num(n.prev.total)}</div>
                          <Partes ops={n.prev.ops} mult={n.prev.mult} unit={n.prev.unit} />
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">
                          <div className="text-ink font-semibold">{num(n.real.total)}</div>
                          <Partes ops={n.real.ops} mult={n.real.mult} unit={n.real.unit} />
                        </td>
                        <td className={`px-3 py-2 text-right tabular-nums whitespace-nowrap font-semibold ${corDif(n.dif)}`}>
                          {sinal(n.dif)}
                          <div className="text-xs font-normal">{n.pct > 0 ? '+' : ''}{num(n.pct, 1)}%</div>
                        </td>
                        <td className="px-3 py-2 text-ink text-right tabular-nums">{n.desfeitas ? num(n.desfeitas) : '—'}</td>
                        <td className="px-3 py-2 text-ink-muted min-w-[260px]">
                          {n.causa || '—'}
                          {n.produtos_com_diferenca > 1 && <span className="text-ink-subtle"> (+{n.produtos_com_diferenca - 1} produto{n.produtos_com_diferenca > 2 ? 's' : ''})</span>}
                        </td>
                        <td className="px-3 py-2"><HistoricoBotao pedidoId={n.id} /></td>
                      </tr>
                      {aberta === n.id && (
                        <tr className="border-b border-surface-border">
                          <td colSpan={11} className="px-3 py-3 bg-surface-elev/50">
                            <ProdutosDaNota produtos={produtos[n.id]} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {dados.paginas > 1 && (
            <div className="flex items-center justify-center gap-3 mt-2 shrink-0">
              <button
                onClick={() => { setPagina((p) => Math.max(1, p - 1)); setAberta(null) }}
                disabled={carregando || dados.pagina <= 1}
                className="px-4 min-h-[44px] rounded-lg border border-surface-border text-sm text-ink disabled:opacity-40"
              >
                ← Anterior
              </button>
              <span className="text-sm text-ink-muted tabular-nums">{dados.pagina} / {dados.paginas}</span>
              <button
                onClick={() => { setPagina((p) => Math.min(dados.paginas, p + 1)); setAberta(null) }}
                disabled={carregando || dados.pagina >= dados.paginas}
                className="px-4 min-h-[44px] rounded-lg border border-surface-border text-sm text-ink disabled:opacity-40"
              >
                Próxima →
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------

function ProdutosDaNota({ produtos }: { produtos: DiferencaProduto[] | 'erro' | undefined }) {
  if (!produtos) return <p className="text-sm text-ink-muted">Carregando os produtos…</p>
  if (produtos === 'erro') return <p className="text-sm text-red-600 dark:text-red-400">Não foi possível abrir a nota. Toque de novo.</p>
  if (!produtos.length) return <p className="text-sm text-ink-muted">Nota sem itens conferidos.</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-ink-muted whitespace-nowrap">
            <th className="px-2 py-1 font-semibold">Produto</th>
            <th className="px-2 py-1 font-semibold text-right">Peças</th>
            <th className="px-2 py-1 font-semibold">Cadastro</th>
            <th className="px-2 py-1 font-semibold text-right">Previsto</th>
            <th className="px-2 py-1 font-semibold text-right">Real</th>
            <th className="px-2 py-1 font-semibold">Como lançou</th>
            <th className="px-2 py-1 font-semibold text-right">Diferença</th>
            <th className="px-2 py-1 font-semibold">Observação</th>
          </tr>
        </thead>
        <tbody>
          {produtos.map((p) => (
            <tr key={p.sku} className="border-t border-surface-border align-top">
              <td className="px-2 py-1.5 min-w-[160px]">
                <div className="font-mono font-semibold text-ink">{p.sku}</div>
                {p.descricao && <div className="text-xs text-ink-subtle">{p.descricao}</div>}
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums text-ink">{num(p.pecas)}</td>
              <td className="px-2 py-1.5 whitespace-nowrap"><Cadastro p={p} /></td>
              <td className="px-2 py-1.5 text-right tabular-nums whitespace-nowrap">
                <div className="text-ink font-semibold">{num(p.prev.total)}</div>
                <Partes ops={p.prev.ops} mult={p.prev.mult} unit={p.prev.unit} />
                {(p.prev.fracao ?? 0) > 0 && <div className="text-xs text-ink-subtle">sobra do fardo: quantidade digitada</div>}
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums whitespace-nowrap">
                <div className="text-ink font-semibold">{num(p.real.total)}</div>
                <Partes ops={p.real.ops} mult={p.real.bips - p.real.de_uma} unit={p.real.de_uma} />
              </td>
              <td className="px-2 py-1.5 text-ink min-w-[160px]">
                {p.real.ops > 0 && <div>{num(p.real.ops)} OP ({num(p.real.pecas_op)} peças)</div>}
                {p.real.lancou.length > 0 ? lancouTexto(p.real.lancou) : p.real.ops > 0 ? null : p.real.pecas_op > 0 ? 'na OP de outro item' : '—'}
              </td>
              <td className={`px-2 py-1.5 text-right tabular-nums font-semibold ${corDif(p.dif)}`}>{p.dif ? sinal(p.dif) : '—'}</td>
              <td className="px-2 py-1.5 text-ink-muted min-w-[220px]">{p.obs || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Cadastro({ p }: { p: DiferencaProduto }) {
  const c = p.cadastro
  const partes: string[] = []
  if (c.fardo) partes.push('fardo misturado')
  if (c.caixa > 0) partes.push(`caixa de ${num(c.caixa)}`)
  partes.push(c.mult > 1 ? `×${c.mult}${c.qtdemb !== c.mult ? ` (QTDEMB ${num(c.qtdemb)})` : ''}` : `QTDEMB ${num(c.qtdemb)}`)
  return (
    <span className={p.sem_mult ? 'text-amber-700 dark:text-amber-400 font-semibold' : 'text-ink'}>
      {partes.join(' · ')}
      {p.sem_mult && <span className="block text-xs font-normal">sem multiplicador</span>}
    </span>
  )
}

/** As três formas de leitura, em letra pequena: OP · várias peças por leitura · uma a uma. */
function Partes({ ops, mult, unit }: { ops: number; mult: number; unit: number }) {
  return (
    <div className="text-xs text-ink-subtle" title="OP · leituras de várias peças · leituras de uma peça">
      {num(ops)} OP · {num(mult)} ×N · {num(unit)} de 1
    </div>
  )
}

function Quadro({ titulo, valor, texto, cor = 'text-ink' }: { titulo: string; valor: string; texto: string; cor?: string }) {
  return (
    <div className="rounded-xl border border-surface-border bg-surface-card px-3 py-2">
      <p className="text-xs text-ink-muted">{titulo}</p>
      <p className={`text-xl font-semibold tabular-nums ${cor}`}>{valor}</p>
      <p className="text-xs text-ink-subtle">{texto}</p>
    </div>
  )
}

function Chip({ ativo, onClick, rotulo }: { ativo: boolean; onClick: () => void; rotulo: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={ativo}
      className={`px-3 min-h-[44px] rounded-full border text-sm font-medium ${ativo ? 'bg-ink text-surface-card border-ink' : 'bg-surface-card text-ink border-surface-border hover:bg-surface-elev'}`}
    >
      {rotulo}
    </button>
  )
}
