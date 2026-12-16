'use client'
import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { previsaoApi, type PrevisaoPainel, type PrevisaoSequencia } from '@/lib/api'
import { rotuloSequencia } from '@/lib/sequencia'
import {
  Calendario, curvaRestante, dataHoraTexto, diaTexto, duracaoTexto, horasPorDia, maiorDocumento, MAX_CONFERENTES, montarEquipe,
  sensibilidade, simular, turnoValido, type Ritmo, type Turno,
} from '@/lib/previsao'
import {
  CurvaRestante, Dispersao, FaixasConferentes, GanttSequencias, LeiturasPorSequencia, Sensibilidade,
} from '@/components/previsao/Graficos'
import { ColarListaBotao, FaixaListaColada } from '@/components/pedidos/ListaNotas'

/**
 * Gestão → Previsão da conferência (2026-12-04).
 *
 * Quanto tempo leva conferir o que está nas sequências do Pátio, com a quantidade de conferentes
 * e o horário que o usuário escolher. Leituras por documento e calibração vêm do servidor
 * (apps/pedidos/previsao.py); a simulação roda aqui (lib/previsao.ts) para os controles
 * responderem na hora. Preferências ficam no navegador.
 */

const CHAVE = 'previsao_config_v1'
const DIAS = [
  { d: 1, n: 'Seg' }, { d: 2, n: 'Ter' }, { d: 3, n: 'Qua' }, { d: 4, n: 'Qui' },
  { d: 5, n: 'Sex' }, { d: 6, n: 'Sáb' }, { d: 0, n: 'Dom' },
]
// Usados só quando o histórico não tem dado (servidor novo, nenhuma conferência em 30 dias)
const RITMO_PADRAO: Ritmo = { sLeitura: 13, sOp: 22, sDocumento: 265, aproveitamento: 0.6, fator: 1 }

interface Config {
  conferentes: number | null
  turno: Turno | null
  ritmo: Partial<Ritmo>          // só o que o usuário mudou; o resto vem do histórico
  aplicarFator: boolean
  excluidas: number[]
  ritmoHistorico: boolean        // contar só as horas por dia que a equipe costuma conferir
  juntas: number | null          // sequências ao mesmo tempo (null = média do histórico)
  // Operador por operador (2026-12-07): quem está desmarcado e quantas pessoas extras. `conferentes`
  // (o número) só vale quando o histórico não tem operadores.
  fora: number[]
  extras: number
}

const CONFIG_INICIAL: Config = { conferentes: null, turno: null, ritmo: {}, aplicarFator: true, excluidas: [], ritmoHistorico: false, juntas: null, fora: [], extras: 0 }

function lerConfig(): Config {
  try {
    const v = JSON.parse(localStorage.getItem(CHAVE) || 'null')
    if (!v) return CONFIG_INICIAL
    const c: Config = { ...CONFIG_INICIAL, ...v }
    if (!Array.isArray(c.fora)) c.fora = []
    c.extras = Math.max(0, Math.floor(Number(c.extras)) || 0)
    return c
  } catch { return CONFIG_INICIAL }
}

function agoraLocal() {
  const d = new Date()
  d.setSeconds(0, 0)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

/** "KELLY ROJAS DA SILVA" → "Kelly Rojas" (cabe no botão e no gráfico). */
function nomeCurto(nome: string): string {
  const partes = (nome || '').trim().split(/\s+/).filter(Boolean).slice(0, 2)
  const t = partes.map((x) => x.charAt(0).toUpperCase() + x.slice(1).toLowerCase()).join(' ')
  return t.length > 18 ? `${t.slice(0, 17)}…` : t || '—'
}
const ddmm = (iso: string) => iso.split('-').reverse().slice(0, 2).join('/')

const num = (n: number | null | undefined, casas = 0) =>
  n === null || n === undefined ? '—' : n.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas })

export default function PrevisaoPage() {
  const [dados, setDados] = useState<PrevisaoPainel | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [recalibrando, setRecalibrando] = useState(false)
  const [erro, setErro] = useState('')
  const [config, setConfig] = useState<Config>(CONFIG_INICIAL)
  const [comeco, setComeco] = useState(agoraLocal())
  const [comecoAgora, setComecoAgora] = useState(true)
  const [ajustesAbertos, setAjustesAbertos] = useState(false)
  const [equipeAberta, setEquipeAberta] = useState(false)
  // Filtro de notas (2026-12-04): o Pátio prioriza algumas notas entre as sequências — a lista
  // colada restringe a previsão a elas (ids dos documentos; não fica salvo no navegador).
  const [listaColada, setListaColada] = useState<number[] | null>(null)

  useEffect(() => { setConfig(lerConfig()) }, [])
  const mudar = (parcial: Partial<Config>) => setConfig((c) => {
    const novo = { ...c, ...parcial }
    try { localStorage.setItem(CHAVE, JSON.stringify(novo)) } catch { /* navegador sem storage */ }
    return novo
  })

  const carregar = useCallback(async (recalibrar = false) => {
    recalibrar ? setRecalibrando(true) : setCarregando(true)
    setErro('')
    try {
      setDados(await previsaoApi.painel(recalibrar))
      if (comecoAgora) setComeco(agoraLocal())
    } catch (e: any) {
      setErro(e?.response?.status === 403 ? 'Só o Supervisor de Pátio e o admin veem a previsão.' : 'Não foi possível montar a previsão.')
    } finally {
      setCarregando(false)
      setRecalibrando(false)
    }
  }, [comecoAgora])

  useEffect(() => { carregar() }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const cal = dados?.calibracao
  // Parâmetros efetivos: o que o usuário mudou > histórico > padrão
  const historico: Ritmo = useMemo(() => ({
    sLeitura: cal?.s_leitura ?? RITMO_PADRAO.sLeitura,
    sOp: cal?.s_op ?? RITMO_PADRAO.sOp,
    sDocumento: cal?.s_documento ?? RITMO_PADRAO.sDocumento,
    aproveitamento: cal?.aproveitamento ?? RITMO_PADRAO.aproveitamento,
    fator: cal?.backtest?.fator ?? RITMO_PADRAO.fator,
  }), [cal])
  const ritmo: Ritmo = { ...historico, ...config.ritmo }
  const turno: Turno = config.turno ?? {
    inicio: cal?.inicio_tipico ?? '08:00', fim: cal?.fim_tipico ?? '18:00',
    pausaInicio: '12:00', pausaFim: '13:00', dias: [1, 2, 3, 4, 5],
  }
  // Operador por operador: quem conferiu em dia de semana nos últimos dias fechados, cada um com as
  // suas horas e os dias em que veio. Sem isso (histórico vazio, calibração antiga) valem N iguais.
  const ops = cal?.operadores?.usada && cal.operadores.pessoas.length > 0 ? cal.operadores : null
  const pessoas = useMemo(() => (ops?.pessoas ?? []).map((o) => ({ ...o, nome: nomeCurto(o.nome) })), [ops])
  const marcados = useMemo(() => pessoas.filter((o) => !config.fora.includes(o.id)), [pessoas, config.fora])
  const desmarcados = useMemo(() => pessoas.filter((o) => config.fora.includes(o.id)), [pessoas, config.fora])
  // nunca equipe vazia: com todos desmarcados entra uma pessoa extra
  const extras = ops ? Math.min(MAX_CONFERENTES - marcados.length, Math.max(config.extras, marcados.length ? 0 : 1)) : 0
  const conferentes = ops
    ? marcados.length + extras
    : Math.min(MAX_CONFERENTES, Math.max(1, config.conferentes ?? Math.round(cal?.conferentes_por_dia ?? 6)))
  const naLista = useMemo(() => (listaColada ? new Set(listaColada) : null), [listaColada])
  const idsNoPainel = useMemo(() => new Set((dados?.documentos ?? []).map((d) => d.id)), [dados])
  const docsLista = useMemo(
    () => (dados?.documentos ?? []).filter((d) => !naLista || naLista.has(d.id)),
    [dados, naLista],
  )
  // Com a lista colada, os números de cada sequência são só os das notas da lista
  const sequenciasTela = useMemo<PrevisaoSequencia[]>(() => {
    const todas = dados?.sequencias ?? []
    if (!naLista) return todas
    const m = new Map<number, PrevisaoSequencia>()
    for (const d of docsLista) {
      const base = todas.find((s) => s.id === d.s)
      if (!base) continue
      let s = m.get(d.s)
      if (!s) { s = { ...base, documentos: 0, em_conferencia: 0, pecas: 0, ops: 0, mult: 0, unit: 0, conferentes: [] }; m.set(d.s, s) }
      s.documentos++; s.pecas += d.p; s.ops += d.o; s.mult += d.m; s.unit += d.u
      if (d.st === 'conferindo') s.em_conferencia++
      if (d.cf && !s.conferentes.includes(d.cf)) s.conferentes.push(d.cf)
    }
    return todas.filter((s) => m.has(s.id)).map((s) => m.get(s.id)!)
  }, [dados, naLista, docsLista])
  const totalSequencias = new Set(docsLista.map((d) => d.s)).size
  const juntas = Math.max(1, config.juntas ?? Math.round(cal?.sequencias_por_dia ?? 1))
  const erroTurno = turnoValido(turno)
  const hDia = horasPorDia(turno)
  // No histórico cada conferente fica só parte do turno conferindo no Separa. A equipe entra na
  // simulação como uma velocidade por pessoa: com a opção ligada, horas dela ÷ horas do turno; e,
  // nos dois casos, a parte dos dias em que ela veio (quem veio 3 de 5 dias vale 0,6 pessoa) — a
  // equipe inteira marcada reproduz o que foi entregue no período.
  const hHist = cal?.horas_presentes_por_dia ?? null
  const fracaoHist = hHist && hDia > 0 ? Math.min(hHist / hDia, 1) : 1
  const equipeDe = (n: number, soHoras: boolean) => ops
    ? montarEquipe(marcados, extras, desmarcados, n, ops.dias_uteis, hDia, soHoras, hHist)
    : { velocidades: new Array(Math.max(1, n)).fill(soHoras ? fracaoHist : 1) as number[], rotulos: [] as string[], equivalentes: n }
  const eqRitmo = equipeDe(conferentes, true), eqTurno = equipeDe(conferentes, false)
  const equipe = config.ritmoHistorico ? eqRitmo : eqTurno
  const soma = (v: number[]) => v.reduce((a, b) => a + b, 0)
  const temRitmo = hHist != null && soma(eqRitmo.velocidades) < soma(eqTurno.velocidades) - 1e-6
  const chaveEquipe = `${eqRitmo.velocidades.join(',')}|${eqTurno.velocidades.join(',')}`
  const diasRitmo = ops ? ops.dias : (cal?.dias ?? 30)
  const origemRitmo = ops
    ? `todos os conferentes, dias de semana de ${ddmm(ops.de)} a ${ddmm(ops.ate)} (últimos ${ops.dias} dias fechados)`
    : `todos os conferentes, últimos ${cal?.dias ?? 30} dias`
  const alternar = (id: number) => {
    const sai = !config.fora.includes(id)
    if (sai && marcados.length <= 1 && extras === 0) return   // alguém tem que ficar
    mudar({ fora: sai ? [...config.fora, id] : config.fora.filter((x) => x !== id) })
  }
  // − tira uma pessoa extra ou, sem extras, quem contribui menos; + traz de volta um desmarcado ou põe uma extra
  const menosUm = () => {
    if (!ops) return mudar({ conferentes: Math.max(1, conferentes - 1) })
    if (conferentes <= 1) return
    if (extras > 0) return mudar({ extras: extras - 1 })
    mudar({ fora: [...config.fora, marcados[marcados.length - 1].id] })
  }
  const maisUm = () => {
    if (!ops) return mudar({ conferentes: Math.min(MAX_CONFERENTES, conferentes + 1) })
    if (conferentes >= MAX_CONFERENTES) return
    if (desmarcados.length) return mudar({ fora: config.fora.filter((x) => x !== desmarcados[0].id) })
    mudar({ extras: extras + 1 })
  }

  const seqPorId = useMemo(() => new Map(sequenciasTela.map((s) => [s.id, s])), [sequenciasTela])
  const docs = useMemo(
    () => docsLista.filter((d) => !config.excluidas.includes(d.s)),
    [docsLista, config.excluidas],
  )
  const hSab = turno.dias.includes(6) && turno.sabadoAte ? horasPorDia(turno, 6) : null
  const soLista = naLista ? ` · só ${docsLista.length === 1 ? '1 nota' : `${num(docsLista.length)} notas`} da lista` : ''

  const r = useMemo(() => {
    if (!dados || erroTurno) return null
    const inicio = comecoAgora ? new Date() : new Date(comeco)
    if (isNaN(inicio.getTime())) return null
    const calendario = new Calendario(inicio, turno)
    const sim = simular(docs, equipe.velocidades, ritmo, config.aplicarFator, juntas)
    // a outra leitura, para o quadro ao lado do "Termina"
    const alternativo = temRitmo
      ? simular(docs, (config.ritmoHistorico ? eqTurno : eqRitmo).velocidades, ritmo, config.aplicarFator, juntas).fim
      : null
    const curva = curvaRestante(sim)
    // faixa em volta da escolha (com 1 conferente a escala engoliria as diferenças)
    const deSens = Math.max(1, Math.ceil(conferentes / 2))
    const sens = sensibilidade(docs, deSens, Math.max(deSens + 8, conferentes * 2), ritmo, config.aplicarFator, juntas,
      (n) => equipeDe(n, config.ritmoHistorico).velocidades)
    // sozinho, com a pessoa mais rápida da equipe
    const maior = maiorDocumento(docs, { ...ritmo, aproveitamento: ritmo.aproveitamento * Math.max(...equipe.velocidades) }, config.aplicarFator)
    const dias = calendario.inicioDosDias(Math.max(sim.fim, 1))
    return { calendario, sim, curva, sens, dias, inicio, maior, alternativo }
  }, [dados, docs, conferentes, JSON.stringify(ritmo), JSON.stringify(turno), config.aplicarFator, config.ritmoHistorico, chaveEquipe, juntas, comeco, comecoAgora, erroTurno])  // eslint-disable-line react-hooks/exhaustive-deps

  const dataDe = (s: number) => dataHoraTexto(r?.calendario.data(s) ?? null)
  const duracao = (s: number) => duracaoTexto(s, hDia)

  const totais = useMemo(() => {
    const t = { pecas: 0, ops: 0, mult: 0, unit: 0, docs: 0 }
    for (const d of docs) { t.pecas += d.p; t.ops += d.o; t.mult += d.m; t.unit += d.u; t.docs++ }
    return t
  }, [docs])

  const rotulo = (s: PrevisaoSequencia | undefined) => s ? rotuloSequencia({ numero: s.numero, descricao: s.descricao }, true) : '—'

  return (
    <div>
      <div className="flex items-start justify-between gap-3 flex-wrap mb-4 print:mb-2">
        <div>
          <h1 className="text-xl font-bold">Previsão da conferência</h1>
          <p className="text-sm text-ink-muted">
            Quanto tempo leva conferir o que está nas sequências do Pátio, com a equipe e o horário que você escolher.
          </p>
          {naLista && (
            <p className="text-sm font-semibold text-blue-800 dark:text-blue-300 hidden print:block">
              Previsão só das notas da lista colada: {num(docsLista.length)} de {num(dados?.documentos.length)} documentos nas sequências.
            </p>
          )}
        </div>
        <div className="flex items-center gap-1 print:hidden">
          <ColarListaBotao nomeTela="Previsão" naTela={(d) => idsNoPainel.has(d.id)} onFiltrar={setListaColada} />
          <button onClick={() => carregar()} disabled={carregando} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2 disabled:opacity-50">Atualizar</button>
          <button onClick={() => window.print()} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2">Imprimir</button>
        </div>
      </div>

      {carregando && !dados ? (
        <p className="text-ink-muted">Montando a previsão… (a primeira vez do dia pode levar alguns segundos)</p>
      ) : erro ? (
        <p className="text-red-600 dark:text-red-400">{erro}</p>
      ) : dados ? (
        <div className={carregando ? 'opacity-60 transition-opacity' : 'transition-opacity'}>
          <FaixaListaColada ids={listaColada} mostrando={docsLista.length} onLimpar={() => setListaColada(null)} />
          {/* Controles */}
          <div className="rounded-xl border border-surface-border bg-surface-card p-3 mb-4 print:hidden">
            <div className="flex flex-wrap items-end gap-x-5 gap-y-3">
              <Campo rotulo="Conferentes">
                <div className="flex items-center gap-1">
                  <BotaoPasso onClick={menosUm} aria="Menos um conferente">−</BotaoPasso>
                  {ops ? (
                    <span className="w-16 min-h-[44px] px-2 rounded-lg border border-surface-border bg-surface-card text-ink text-center tabular-nums flex items-center justify-center" aria-live="polite">{conferentes}</span>
                  ) : (
                    <input
                      type="number" min={1} max={MAX_CONFERENTES} value={conferentes}
                      onChange={(e) => mudar({ conferentes: Math.max(1, Math.min(MAX_CONFERENTES, Number(e.target.value) || 1)) })}
                      className="w-16 min-h-[44px] px-2 rounded-lg border border-surface-border bg-surface-card text-ink text-center tabular-nums"
                    />
                  )}
                  <BotaoPasso onClick={maisUm} aria="Mais um conferente">+</BotaoPasso>
                  {ops && (
                    <button onClick={() => setEquipeAberta((v) => !v)} aria-expanded={equipeAberta} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2">
                      {equipeAberta ? 'Esconder nomes' : 'Quem confere…'}
                    </button>
                  )}
                </div>
              </Campo>
              <Campo rotulo="Sequências ao mesmo tempo">
                <div className="flex items-center gap-1">
                  <BotaoPasso onClick={() => mudar({ juntas: Math.max(1, juntas - 1) })} aria="Menos uma sequência ao mesmo tempo">−</BotaoPasso>
                  <input
                    type="number" min={1} max={Math.max(totalSequencias, 1)} value={juntas}
                    onChange={(e) => mudar({ juntas: Math.max(1, Math.min(MAX_CONFERENTES, Number(e.target.value) || 1)) })}
                    className="w-16 min-h-[44px] px-2 rounded-lg border border-surface-border bg-surface-card text-ink text-center tabular-nums"
                  />
                  <BotaoPasso onClick={() => mudar({ juntas: Math.min(Math.max(totalSequencias, 1), juntas + 1) })} aria="Mais uma sequência ao mesmo tempo">+</BotaoPasso>
                </div>
              </Campo>
              <Campo rotulo="Turno">
                <div className="flex items-center gap-1">
                  <Hora valor={turno.inicio} onChange={(v) => mudar({ turno: { ...turno, inicio: v } })} />
                  <span className="text-ink-muted text-sm">às</span>
                  <Hora valor={turno.fim} onChange={(v) => mudar({ turno: { ...turno, fim: v } })} />
                </div>
              </Campo>
              <Campo rotulo="Intervalo">
                <div className="flex items-center gap-1">
                  <Hora valor={turno.pausaInicio} onChange={(v) => mudar({ turno: { ...turno, pausaInicio: v } })} />
                  <span className="text-ink-muted text-sm">às</span>
                  <Hora valor={turno.pausaFim} onChange={(v) => mudar({ turno: { ...turno, pausaFim: v } })} />
                </div>
              </Campo>
              <Campo rotulo="Dias de trabalho">
                <div className="flex flex-wrap gap-1">
                  {DIAS.map(({ d, n }) => {
                    const on = turno.dias.includes(d)
                    return (
                      <button
                        key={d}
                        onClick={() => mudar({ turno: { ...turno, dias: on ? turno.dias.filter((x) => x !== d) : [...turno.dias, d] } })}
                        className={`min-h-[44px] min-w-[44px] px-2 rounded-lg border text-sm ${on ? 'bg-blue-600 border-blue-600 text-white' : 'border-surface-border bg-surface-card text-ink-muted'}`}
                        aria-pressed={on}
                      >{n}</button>
                    )
                  })}
                  {turno.dias.includes(6) && (
                    <label className="flex items-center gap-2 text-sm min-h-[44px] pl-2">
                      <input type="checkbox" checked={!!turno.sabadoAte} className="w-5 h-5 shrink-0"
                        onChange={(e) => mudar({ turno: { ...turno, sabadoAte: e.target.checked ? '12:00' : null } })} />
                      <span>Sábado só até</span>
                      {turno.sabadoAte && <Hora valor={turno.sabadoAte} onChange={(v) => mudar({ turno: { ...turno, sabadoAte: v } })} />}
                    </label>
                  )}
                </div>
              </Campo>
              <Campo rotulo="Começar">
                <div className="flex items-center gap-2">
                  <label className="flex items-center gap-1 text-sm min-h-[44px]">
                    <input type="checkbox" checked={comecoAgora} onChange={(e) => { setComecoAgora(e.target.checked); if (e.target.checked) setComeco(agoraLocal()) }} className="w-5 h-5" />
                    agora
                  </label>
                  {!comecoAgora && (
                    <input type="datetime-local" value={comeco} onChange={(e) => setComeco(e.target.value)}
                      className="min-h-[44px] px-2 rounded-lg border border-surface-border bg-surface-card text-ink text-sm" />
                  )}
                </div>
              </Campo>
              {temRitmo && (
                <label className="flex items-center gap-2 text-sm min-h-[44px] max-w-[300px]">
                  <input type="checkbox" checked={config.ritmoHistorico} onChange={(e) => mudar({ ritmoHistorico: e.target.checked })} className="w-5 h-5 shrink-0" />
                  <span>{ops
                    ? `Contar só as horas que cada conferente costuma conferir por dia (média de ${num(hHist, 1)} h)`
                    : `Contar só ${num(hHist, 1)} h por dia de conferência por pessoa, como no histórico`}</span>
                </label>
              )}
              <button onClick={() => setAjustesAbertos((v) => !v)} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-1">
                {ajustesAbertos ? 'Esconder ritmo' : 'Ritmo da equipe…'}
              </button>
              {(config.conferentes !== null || config.turno !== null || Object.keys(config.ritmo).length > 0 || config.fora.length > 0 || config.extras > 0) && (
                <button onClick={() => mudar({ conferentes: null, turno: null, ritmo: {}, juntas: null, fora: [], extras: 0 })} className="text-sm text-ink-muted underline underline-offset-2 min-h-[44px] px-1">
                  Voltar ao histórico
                </button>
              )}
            </div>

            {ops && equipeAberta && (
              <div className="mt-3 pt-3 border-t border-surface-border">
                <p className="text-xs text-ink-muted mb-2">
                  Quem conferiu de {ddmm(ops.de)} a {ddmm(ops.ate)} (dias de semana), com as horas por dia nos dias em que veio e em quantos
                  dos {ops.dias_uteis} dias veio. Toque para tirar ou pôr na conta. Quem veio só em parte dos dias conta na mesma proporção.
                </p>
                <div className="flex flex-wrap gap-1">
                  {pessoas.map((o) => {
                    const on = !config.fora.includes(o.id)
                    return (
                      <button
                        key={o.id} onClick={() => alternar(o.id)} aria-pressed={on}
                        className={`min-h-[44px] px-3 rounded-lg border text-sm text-left ${on ? 'bg-blue-600 border-blue-600 text-white' : 'border-surface-border bg-surface-card text-ink-muted line-through'}`}
                      >
                        <span className="font-semibold">{o.nome}</span>
                        <span className="tabular-nums"> · {num(o.horas, 1)} h · {o.dias} de {ops.dias_uteis}</span>
                      </button>
                    )
                  })}
                </div>
                <div className="flex items-center gap-2 mt-3">
                  <span className="text-sm text-ink-muted">Pessoas extras</span>
                  <BotaoPasso onClick={() => mudar({ extras: Math.max(0, extras - 1) })} aria="Menos uma pessoa extra">−</BotaoPasso>
                  <span className="w-10 text-center tabular-nums">{extras}</span>
                  <BotaoPasso onClick={() => mudar({ extras: Math.min(MAX_CONFERENTES - marcados.length, extras + 1) })} aria="Mais uma pessoa extra">+</BotaoPasso>
                  <span className="text-xs text-ink-muted">cada uma vem todo dia e confere {num(hHist, 1)} h (a média da equipe)</span>
                </div>
              </div>
            )}
            {ajustesAbertos && (
              <div className="mt-3 pt-3 border-t border-surface-border">
                <p className="text-xs text-ink-muted mb-2">
                  Calculado pelo histórico de {cal?.dias ?? 30} dias ({num(cal?.conferencias)} conferências). Mude um número para simular; o campo
                  mudado fica em negrito.
                </p>
                <div className="flex flex-wrap gap-x-5 gap-y-3 items-end">
                  <Ajuste rotulo="Segundos por leitura" valor={ritmo.sLeitura} historico={historico.sLeitura} passo={0.5}
                    onChange={(v) => mudar({ ritmo: { ...config.ritmo, sLeitura: v } })} />
                  <Ajuste rotulo="Segundos por OP" valor={ritmo.sOp} historico={historico.sOp} passo={0.5}
                    onChange={(v) => mudar({ ritmo: { ...config.ritmo, sOp: v } })} />
                  <Ajuste rotulo="Segundos fixos por documento" valor={ritmo.sDocumento} historico={historico.sDocumento} passo={5}
                    onChange={(v) => mudar({ ritmo: { ...config.ritmo, sDocumento: v } })} />
                  <Ajuste rotulo="Aproveitamento (%)" valor={Math.round(ritmo.aproveitamento * 100)} historico={Math.round(historico.aproveitamento * 100)} passo={1}
                    onChange={(v) => mudar({ ritmo: { ...config.ritmo, aproveitamento: Math.min(Math.max(v, 5), 100) / 100 } })} />
                  <label className="flex items-center gap-2 text-sm min-h-[44px]">
                    <input type="checkbox" checked={config.aplicarFator} onChange={(e) => mudar({ aplicarFator: e.target.checked })} className="w-5 h-5" />
                    Corrigir leituras pelo histórico (× {num(historico.fator, 2)})
                  </label>
                </div>
              </div>
            )}
            {erroTurno && <p className="mt-2 text-sm text-red-600 dark:text-red-400">{erroTurno}</p>}
          </div>

          {/* Avisos */}
          <div className="space-y-2 mb-4">
            {dados.espelho_vazio && (
              <Aviso>Ainda não há multiplicadores e caixas do Senior copiados: tudo está sendo contado uma peça por leitura. Tente Atualizar em alguns minutos.</Aviso>
            )}
            {config.excluidas.length > 0 && (
              <Aviso>
                {config.excluidas.length} sequência{config.excluidas.length > 1 ? 's' : ''} fora da conta (desmarcada{config.excluidas.length > 1 ? 's' : ''} na tabela).{' '}
                <button onClick={() => mudar({ excluidas: [] })} className="underline underline-offset-2">Incluir todas</button>
              </Aviso>
            )}
          </div>

          {/* Quadros */}
          {r && (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-2 mb-4">
              <Cartao destaque rotulo={(config.ritmoHistorico ? (ops ? 'Termina (cada um com as suas horas)' : `Termina (${num(hHist, 1)} h/dia por pessoa)`) : 'Termina (turno inteiro conferindo)') + soLista}
                valor={dataDe(r.sim.fim)} detalhe={`${duracao(r.sim.fim)} de trabalho`} />
              {r.alternativo !== null && (
                <Cartao rotulo={config.ritmoHistorico ? 'Com o turno inteiro conferindo' : ops ? `No ritmo de cada conferente (últimos ${diasRitmo} dias)` : `No ritmo dos últimos ${diasRitmo} dias (${num(hHist, 1)} h/dia)`}
                  valor={dataDe(r.alternativo)} detalhe={config.ritmoHistorico ? 'se a equipe só conferir' : 'cada um costuma conferir só parte do turno'} aviso={!config.ritmoHistorico} />
              )}
              <Cartao rotulo="Conferentes" valor={num(conferentes)} detalhe={`${ops ? `≈ ${num(equipe.equivalentes, 1)} por dia · ` : ''}${num(hDia, 1)} h ${ops ? 'de turno' : 'por dia'}${hSab !== null ? ` · sáb. ${num(hSab, 1)} h` : ''}`} />
              <Cartao rotulo="Horas de pessoa" valor={num(r.sim.horasPessoa, 0)} detalhe={`aproveitamento de ${num(ritmo.aproveitamento * 100)}%`} />
              <Cartao rotulo="Peças a conferir" valor={num(totais.pecas)} detalhe={`${num(totais.docs)} documentos`} />
              <Cartao rotulo="Leituras previstas" valor={num(totais.ops + totais.mult + totais.unit)} detalhe={`${num(totais.ops)} OPs · ${num(totais.mult)} com mult.`} />
              <Cartao rotulo="Sequências" valor={num(sequenciasTela.length - config.excluidas.filter((id) => seqPorId.has(id)).length)}
                detalhe={dados.a_sequenciar.documentos ? `+ ${num(dados.a_sequenciar.documentos)} a sequenciar (fora)` : 'nada a sequenciar'} />
            </div>
          )}

          {r && docs.length > 0 ? (
            <>
              <Secao titulo="Linha do tempo das sequências" legenda={`Quando cada sequência começa e termina. ${juntas === 1 ? 'Uma sequência de cada vez, na ordem do Pátio' : `${juntas} sequências andam ao mesmo tempo (as mais antigas); quando uma acaba, a próxima entra`}; as notas que já estão em conferência continuam agora (trecho claro), mesmo fora da vez da sequência. O eixo mostra só o horário de trabalho; as linhas pontilhadas separam os dias.`}>
                <GanttSequencias
                  fimTotal={r.sim.fim} dias={r.dias} rotuloDia={diaTexto}
                  linhas={r.sim.sequencias.map((s) => {
                    const seq = seqPorId.get(s.id)
                    const ec = s.emConferencia, nv = s.naVez
                    const linhasDica: string[] = []
                    if (ec) linhasDica.push(`${ec.n === 1 ? '1 nota já em conferência' : `${num(ec.n)} notas já em conferência`}: até ${dataDe(ec.fim)}`)
                    if (nv) linhasDica.push(`${ec ? (nv.n === 1 ? 'A outra' : `As outras ${num(nv.n)}`) : (nv.n === 1 ? '1 nota' : `${num(nv.n)} notas`)}: começa ${dataDe(nv.ini)}`)
                    return {
                      id: s.id, rotulo: rotulo(seq), ini: s.ini, fim: s.fim,
                      fimTexto: dataDe(s.fim), emConferencia: ec, naVez: nv, linhasDica,
                      detalhe: `${num(s.documentos)} documentos · ${num(s.pecas)} peças${seq?.em_conferencia ? ` · ${seq.em_conferencia} em conferência` : ''}`,
                    }
                  })}
                />
              </Secao>

              <Secao titulo="Quanto falta ao longo do tempo" legenda="Peças que ainda faltam conferir; dentro de cada documento elas vão saindo aos poucos. Passe o mouse para ver a data e hora.">
                <CurvaRestante
                  pontos={r.curva} fimTotal={r.sim.fim} dias={r.dias} rotuloDia={diaTexto} dataTexto={dataDe}
                  marcas={r.sim.sequencias.map((s) => ({ s: s.fim, rotulo: rotulo(seqPorId.get(s.id)) }))}
                />
              </Secao>

              <div className="grid lg:grid-cols-2 gap-x-4">
                <Secao titulo="E com mais ou menos gente?" legenda={`Tempo de trabalho até terminar tudo para cada quantidade de conferentes. O ponto maior é a escolha atual (${conferentes}).${ops ? ' Com menos gente sai primeiro quem confere menos; com mais, voltam os desmarcados e depois entram pessoas extras.' : ''}`}>
                  <Sensibilidade pontos={r.sens} escolhido={conferentes} horasDia={hDia} dataTexto={dataDe} duracao={duracao} />
                  <p className="text-xs text-ink-subtle mt-1">
                    A curva achata porque cada documento é conferido por uma pessoa só.
                    {r.maior && <> O maior agora é {r.maior.doc.nf ? 'a NF' : 'o pedido'} <b>{r.maior.doc.n}</b> ({num(r.maior.doc.p)} peças, {rotulo(seqPorId.get(r.maior.doc.s))}): sozinho leva {duracao(r.maior.s)}, e nenhuma equipe termina antes disso.</>}
                  </p>
                </Secao>
                <Secao titulo="Leituras previstas por sequência" legenda="Como a mercadoria vai ser lida: OP (uma leitura por fardo ou caixa fechada), com multiplicador (×2 a ×12, ou a quantidade digitada na sobra de um fardo com tamanhos misturados) ou uma a uma.">
                  <LeiturasPorSequencia linhas={sequenciasTela.filter((s) => !config.excluidas.includes(s.id)).map((s) => ({
                    id: s.id, rotulo: rotulo(s), ops: s.ops, mult: s.mult, unit: s.unit, pecas: s.pecas,
                  }))} />
                </Secao>
              </div>

              <Secao titulo="Linha do tempo por conferente" legenda={`Cada barra é um documento. O documento vai para quem ${ops ? 'termina primeiro (quem confere menos horas pega menos notas)' : 'fica livre primeiro'}, na ordem das sequências; os tons alternam de uma sequência para a outra. É uma simulação: não diz quem vai pegar o quê.`}>
                <FaixasConferentes
                  rotulos={ops ? equipe.rotulos : undefined}
                  conferentes={ops ? conferentes : Math.min(conferentes, Math.max(docs.length, 1))} fimTotal={r.sim.fim} dias={r.dias} rotuloDia={diaTexto}
                  segmentos={(() => {
                    const indice = new Map(r.sim.sequencias.map((s, i) => [s.id, i]))
                    return r.sim.agendados.map((a) => ({
                      conferente: a.conferente, ini: a.ini, fim: a.fim, seqIndice: indice.get(a.doc.s) ?? 0,
                      titulo: `${a.doc.nf ? 'NF' : 'Pedido'} ${a.doc.n}`,
                      detalhe: `${a.doc.c}\n${rotulo(seqPorId.get(a.doc.s))}\n${num(a.doc.p)} peças · ${num(a.doc.o + a.doc.m + a.doc.u)} leituras\n${dataDe(a.ini)} → ${dataDe(a.fim)}${a.doc.cf ? `\nhoje com ${a.doc.cf}` : ''}`,
                    }))
                  })()}
                />
              </Secao>

              <Secao titulo="Por sequência" legenda="Desmarque uma sequência para tirá-la da conta (fica salvo neste navegador).">
                <TabelaSequencias
                  sequencias={sequenciasTela} excluidas={config.excluidas} resultado={r.sim.sequencias} dataDe={dataDe} rotulo={rotulo}
                  alternar={(id) => mudar({ excluidas: config.excluidas.includes(id) ? config.excluidas.filter((x) => x !== id) : [...config.excluidas, id] })}
                />
              </Secao>
            </>
          ) : r ? (
            <p className="text-ink-muted mb-4">{naLista && docsLista.length === 0 ? 'Nenhuma nota da lista colada está nas sequências esperando conferência.' : `Nada para conferir nas sequências${config.excluidas.length ? ' marcadas' : ''}.`}</p>
          ) : null}

          {/* Calibração */}
          {cal && (
            <Secao titulo="De onde vêm os números" legenda={`Histórico de ${cal.de.split('-').reverse().join('/')} a ${cal.ate.split('-').reverse().join('/')}, recalculado a cada hora.`}>
              <div className="grid lg:grid-cols-2 gap-4">
                <div className="text-sm space-y-2">
                  <Linha rotulo="Segundos por leitura" valor={`${num(cal.s_leitura, 1)} s`} texto="intervalo médio de trabalho que termina num bip" />
                  <Linha rotulo="Segundos por OP" valor={`${num(cal.s_op, 1)} s`} texto="o mesmo, quando a leitura é a OP de um fardo ou caixa" />
                  <Linha rotulo="Segundos fixos por documento" valor={`${num(cal.s_documento)} s`} texto="abrir volume, escolher embalagem, concluir — o tempo da conferência que não é leitura" />
                  <Linha rotulo="Aproveitamento" valor={`${num((cal.aproveitamento ?? 0) * 100)}%`} texto={`tempo conferindo ÷ tempo presente (trocar de nota, paradas curtas e conversa ficam aqui; pausas acima de 30 min, como o almoço, não contam) — ${origemRitmo}${ops && cal.geral?.aproveitamento != null ? `; em ${cal.dias} dias: ${num(cal.geral.aproveitamento * 100)}%` : ''}`} />
                  {cal.sequencias_por_dia != null && (
                    <Linha rotulo="Sequências por dia" valor={num(cal.sequencias_por_dia, 1)}
                      texto='quantas sequências tiveram leitura no mesmo dia, em média, nos últimos 7 dias com trabalho — é o valor inicial de "Sequências ao mesmo tempo"' />
                  )}
                  <Linha rotulo="Conferentes por dia" valor={num(cal.conferentes_por_dia, 1)} texto={`${ops ? `${ops.pessoas.length} nomes, contando cada um pelos dias em que veio — ` : ''}${origemRitmo}${ops && cal.geral?.conferentes_por_dia != null ? `; em ${cal.dias} dias: ${num(cal.geral.conferentes_por_dia, 1)}` : ''} · turno típico ${cal.inicio_tipico ?? '—'} às ${cal.fim_tipico ?? '—'} (todos, ${cal.dias} dias)`} />
                  {cal.horas_presentes_por_dia != null && (
                    <Linha rotulo="Horas conferindo por dia" valor={`${num(cal.horas_presentes_por_dia, 1)} h`}
                      texto={`cada conferente ficou, em média, esse tempo por dia trabalhando no Separa (o resto do turno foi outra tarefa ou pausa longa) — ${origemRitmo}${ops && cal.geral?.horas_presentes_por_dia != null ? `; em ${cal.dias} dias: ${num(cal.geral.horas_presentes_por_dia, 1)} h` : ''}. ${ops ? `É a média; na simulação cada um entra com as suas horas (toque em "Quem confere…"). A equipe inteira somou ${num(ops.horas_equipe_por_dia, 1)} h por dia. ` : ''}Sem a opção "Contar só…", a previsão conta o turno inteiro (${num(hDia, 1)} h)`} />
                  )}
                  {cal.operadores && !cal.operadores.usada && (
                    <p className="text-xs text-amber-700 dark:text-amber-400">
                      Ninguém conferiu em dia de semana nos últimos {cal.operadores.dias} dias: aproveitamento, horas e conferentes por dia estão
                      saindo de todos os conferentes em {cal.dias} dias, e a simulação trata os conferentes como iguais.
                    </p>
                  )}
                  <Linha rotulo="Correção das leituras" valor={`× ${num(cal.backtest.fator, 2)}`} texto={`nas ${num(cal.backtest.documentos)} conferências do período a regra previu ${num(cal.backtest.previsto)} leituras e foram ${num(cal.backtest.real)} (às vezes a caixa inteira entra pelo Qtd em vez da OP)`} />
                  <p className="text-xs text-ink-subtle pt-1">
                    {dados.fardos_cadastrados} fardo{dados.fardos_cadastrados === 1 ? '' : 's'} com tamanhos misturados no cadastro (Django Admin → Fardos com tamanhos misturados).
                    {dados.itens_sem_cadastro > 0 && ` ${num(dados.itens_sem_cadastro)} ${dados.itens_sem_cadastro === 1 ? 'item sem multiplicador nem caixa no Senior conta' : 'itens sem multiplicador nem caixa no Senior contam'} uma peça por leitura.`}
                    {dados.nao_conformes_em_sequencia > 0 && ` ${num(dados.nao_conformes_em_sequencia)} não conforme${dados.nao_conformes_em_sequencia > 1 ? 's' : ''} nas sequências ficam fora (esperam o Pátio).`}
                  </p>
                  <button onClick={() => carregar(true)} disabled={recalibrando} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] print:hidden disabled:opacity-50">
                    {recalibrando ? 'Recalculando… (alguns segundos)' : 'Recalcular agora'}
                  </button>
                </div>
                <div>
                  <p className="text-sm font-semibold mb-1">Previsto × real, por documento já conferido</p>
                  <p className="text-xs text-ink-muted mb-2">
                    Cada ponto é uma conferência. Na linha tracejada a previsão acertou em cheio. Erro mediano: <b>{num(cal.backtest.erro_mediano_pct, 1)}%</b>.
                  </p>
                  {cal.backtest.pontos.length ? <Dispersao pontos={cal.backtest.pontos} /> : <p className="text-sm text-ink-muted">Sem conferências no período.</p>}
                  {/* a lista por trás dos pontos (2026-12-15, pedido da chefia) */}
                  <Link href="/supervisor/previsao/diferencas" className="inline-flex items-center text-sm font-semibold text-blue-600 dark:text-blue-400 min-h-[44px] print:hidden">
                    Ver as notas com diferença →
                  </Link>
                </div>
              </div>
            </Secao>
          )}
        </div>
      ) : null}
    </div>
  )
}

// ---------------------------------------------------------------------------

function TabelaSequencias({ sequencias, excluidas, resultado, dataDe, rotulo, alternar }: {
  sequencias: PrevisaoSequencia[]; excluidas: number[]
  resultado: { id: number; ini: number; fim: number }[]
  dataDe: (s: number) => string; rotulo: (s: PrevisaoSequencia) => string; alternar: (id: number) => void
}) {
  const res = new Map(resultado.map((x) => [x.id, x]))
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-ink-muted border-b border-surface-border">
            <th className="py-2 pr-2 print:hidden"><span className="sr-only">Incluir</span></th>
            <th className="py-2 pr-3">Sequência</th>
            <th className="py-2 pr-3 text-right">Documentos</th>
            <th className="py-2 pr-3 text-right">Peças</th>
            <th className="py-2 pr-3 text-right">OPs</th>
            <th className="py-2 pr-3 text-right">Com mult.</th>
            <th className="py-2 pr-3 text-right">Uma a uma</th>
            <th className="py-2 pr-3">Começa</th>
            <th className="py-2 pr-3">Termina</th>
            <th className="py-2 pr-3">Conferentes hoje</th>
          </tr>
        </thead>
        <tbody>
          {sequencias.map((s) => {
            const fora = excluidas.includes(s.id)
            const x = res.get(s.id)
            return (
              <tr key={s.id} className={`border-b border-surface-border/60 ${fora ? 'opacity-50 print:hidden' : ''}`}>
                <td className="py-1 pr-2 print:hidden">
                  <input type="checkbox" checked={!fora} onChange={() => alternar(s.id)} className="w-5 h-5" aria-label={`Incluir ${rotulo(s)}`} />
                </td>
                <td className="py-2 pr-3 font-medium">
                  <Link href={`/supervisor/patio/${s.id}`} className="hover:underline underline-offset-2">{rotulo(s)}</Link>
                  {s.em_conferencia > 0 && <span className="ml-2 text-xs text-blue-700 dark:text-blue-300">{s.em_conferencia} em conferência</span>}
                </td>
                <td className="py-2 pr-3 text-right tabular-nums">{num(s.documentos)}</td>
                <td className="py-2 pr-3 text-right tabular-nums">{num(s.pecas)}</td>
                <td className="py-2 pr-3 text-right tabular-nums">{num(s.ops)}</td>
                <td className="py-2 pr-3 text-right tabular-nums">{num(s.mult)}</td>
                <td className="py-2 pr-3 text-right tabular-nums">{num(s.unit)}</td>
                <td className="py-2 pr-3 whitespace-nowrap">{x && !fora ? dataDe(x.ini) : '—'}</td>
                <td className="py-2 pr-3 whitespace-nowrap font-medium">{x && !fora ? dataDe(x.fim) : '—'}</td>
                <td className="py-2 pr-3 text-ink-muted">{s.conferentes.join(', ') || '—'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Campo({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs text-ink-muted mb-1">{rotulo}</div>
      {children}
    </div>
  )
}

function BotaoPasso({ onClick, aria, children }: { onClick: () => void; aria: string; children: React.ReactNode }) {
  return (
    <button onClick={onClick} aria-label={aria} className="min-h-[44px] min-w-[44px] rounded-lg border border-surface-border bg-surface-card text-ink text-lg hover:bg-surface-elev">
      {children}
    </button>
  )
}

function Hora({ valor, onChange }: { valor: string; onChange: (v: string) => void }) {
  return (
    <input type="time" value={valor} onChange={(e) => e.target.value && onChange(e.target.value)}
      className="min-h-[44px] px-2 rounded-lg border border-surface-border bg-surface-card text-ink text-sm" />
  )
}

function Ajuste({ rotulo, valor, historico, passo, onChange }: {
  rotulo: string; valor: number; historico: number; passo: number; onChange: (v: number) => void
}) {
  const mudado = Math.abs(valor - historico) > 1e-9
  return (
    <Campo rotulo={rotulo}>
      <input
        type="number" step={passo} min={0} value={Number(valor.toFixed(2))}
        onChange={(e) => { const v = Number(e.target.value); if (!isNaN(v) && v >= 0) onChange(v) }}
        className={`w-28 min-h-[44px] px-2 rounded-lg border border-surface-border bg-surface-card text-ink text-sm tabular-nums ${mudado ? 'font-bold' : ''}`}
        title={`histórico: ${historico.toLocaleString('pt-BR')}`}
      />
    </Campo>
  )
}

function Cartao({ rotulo, valor, detalhe, destaque, aviso }: { rotulo: string; valor: string; detalhe?: string; destaque?: boolean; aviso?: boolean }) {
  const cor = destaque ? 'border-blue-300 bg-blue-50 dark:border-blue-500/40 dark:bg-blue-500/10'
    : aviso ? 'border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10'
    : 'border-surface-border bg-surface-card'
  return (
    <div className={`rounded-xl border px-3 py-2 ${cor}`}>
      <div className="text-xs text-ink-muted">{rotulo}</div>
      <div className={`font-bold tabular-nums ${destaque || aviso ? 'text-lg' : 'text-xl'}`}>{valor}</div>
      {detalhe && <div className="text-xs text-ink-subtle">{detalhe}</div>}
    </div>
  )
}

function Secao({ titulo, legenda, children }: { titulo: string; legenda?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-surface-border bg-surface-card p-3 mb-4 break-inside-avoid">
      <h2 className="text-base font-semibold">{titulo}</h2>
      {legenda && <p className="text-xs text-ink-muted mb-2">{legenda}</p>}
      {children}
    </section>
  )
}

function Aviso({ children }: { children: React.ReactNode }) {
  return (
    <p className="rounded-xl border border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10 px-3 py-2 text-sm text-amber-900 dark:text-amber-200">
      {children}
    </p>
  )
}

function Linha({ rotulo, valor, texto }: { rotulo: string; valor: string; texto: string }) {
  return (
    <div className="flex gap-3">
      <div className="w-24 shrink-0 text-right font-semibold tabular-nums">{valor}</div>
      <div><div className="font-medium">{rotulo}</div><div className="text-xs text-ink-muted">{texto}</div></div>
    </div>
  )
}
