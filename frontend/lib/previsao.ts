/**
 * Previsão de conferência — simulação no navegador (Gestão → Previsão, 2026-12-04).
 *
 * O servidor manda, por documento, as leituras previstas do que falta conferir (OPs, leituras com
 * multiplicador, leituras uma a uma — regra em backend/apps/pedidos/previsao.py) e os tempos
 * calibrados pelo histórico. Aqui:
 *
 *  - `duracaoDocumento`: OPs × s/OP + leituras × fator × s/leitura + s fixos, ÷ aproveitamento
 *    (tempo de pessoa presente, já com troca de documento e paradas curtas);
 *  - `simular`: N conferentes em paralelo, cada documento inteiro com uma pessoa, na ordem das
 *    sequências (o próximo documento vai para quem fica livre primeiro). O tempo é contado só
 *    dentro do horário de trabalho — "segundos de trabalho" — e `Calendario` converte em data;
 *  - desde 2026-12-07 a equipe pode ser **operador por operador** (`montarEquipe`): cada pessoa
 *    tem uma velocidade de 0 a 1 = parte do turno em que confere × parte dos dias em que vem; o
 *    documento demora `duração ÷ velocidade` com ela e vai para quem TERMINA primeiro (com todos
 *    iguais dá o mesmo que "quem fica livre primeiro");
 *  - nada aqui depende de React: é puro e protegido contra entrada inválida (zero conferentes,
 *    turno que termina antes de começar, nenhum dia marcado, horizonte máximo).
 */

export interface PrevisaoDocumento {
  id: number
  s: number          // sequência
  n: string          // número
  nf: boolean
  c: string          // cliente
  st: string         // status
  cf: string | null  // conferente
  p: number          // peças que faltam
  o: number          // leituras de OP (fardo/caixa fechada)
  m: number          // leituras com multiplicador
  u: number          // leituras uma a uma
}

export interface Turno {
  inicio: string        // 'HH:MM'
  fim: string
  pausaInicio: string   // intervalo (almoço); igual ao fim da pausa = sem intervalo
  pausaFim: string
  dias: number[]        // 0 = domingo … 6 = sábado
  sabadoAte?: string | null   // 'HH:MM': sábado só até esta hora (meio período); vazio = turno inteiro
}

export interface Ritmo {
  sLeitura: number
  sOp: number
  sDocumento: number
  aproveitamento: number   // 0–1
  fator: number            // leituras reais ÷ previstas (histórico)
}

export const HORIZONTE_DIAS = 400
export const MAX_CONFERENTES = 80
const VELOCIDADE_MINIMA = 0.02

/** Conferente do histórico: horas presentes por dia nos dias em que veio e em quantos dias veio. */
export interface Operador { id: number; nome: string; dias: number; horas: number }

/**
 * Velocidade (0–1] de uma pessoa na simulação. `diasUteis` = dias de semana do período em que
 * alguém conferiu: quem veio 3 de 5 dias vale 0,6 pessoa. Com `soHorasDela`, entra também a parte
 * do turno em que ela costuma conferir (horas dela ÷ horas do turno).
 */
export function velocidadeOperador(o: { dias: number; horas: number }, diasUteis: number, horasTurno: number, soHorasDela: boolean): number {
  const presenca = diasUteis > 0 ? Math.min(Math.max(o.dias, 0) / diasUteis, 1) : 1
  const fracao = soHorasDela && horasTurno > 0 ? Math.min(Math.max(o.horas, 0) / horasTurno, 1) : 1
  return Math.max(presenca * fracao, VELOCIDADE_MINIMA)
}

export interface Equipe { velocidades: number[]; rotulos: string[]; equivalentes: number }

/**
 * Os `n` primeiros da fila: os marcados (na ordem recebida — quem contribui mais primeiro), as
 * pessoas extras de agora, os desmarcados e, daí em diante, mais extras. A pessoa extra vem todo
 * dia e confere `horasExtra` por dia (a média da equipe). `equivalentes` = quantas pessoas de
 * todo dia isso dá (soma da presença).
 */
export function montarEquipe(
  marcados: Operador[], extras: number, desmarcados: Operador[], n: number,
  diasUteis: number, horasTurno: number, soHoras: boolean, horasExtra: number | null,
): Equipe {
  const total = Math.max(1, Math.min(MAX_CONFERENTES, Math.floor(n) || 1))
  const vExtra = soHoras && horasExtra && horasTurno > 0 ? Math.max(Math.min(horasExtra / horasTurno, 1), VELOCIDADE_MINIMA) : 1
  const eq: Equipe = { velocidades: [], rotulos: [], equivalentes: 0 }
  const pessoa = (o: Operador) => {
    eq.velocidades.push(velocidadeOperador(o, diasUteis, horasTurno, soHoras))
    eq.rotulos.push(o.nome)
    eq.equivalentes += diasUteis > 0 ? Math.min(o.dias / diasUteis, 1) : 1
  }
  let nExtra = 0
  const extra = () => { eq.velocidades.push(vExtra); eq.rotulos.push(`Extra ${++nExtra}`); eq.equivalentes += 1 }
  for (const o of marcados) { if (eq.velocidades.length >= total) return eq; pessoa(o) }
  for (let i = 0; i < Math.max(0, Math.floor(extras) || 0); i++) { if (eq.velocidades.length >= total) return eq; extra() }
  for (const o of desmarcados) { if (eq.velocidades.length >= total) return eq; pessoa(o) }
  while (eq.velocidades.length < total) extra()
  return eq
}

function minutos(hhmm: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm || '')
  if (!m) return null
  const v = Number(m[1]) * 60 + Number(m[2])
  return v >= 0 && v <= 24 * 60 ? v : null
}

/**
 * Faixas de trabalho de um dia, em minutos desde a meia-noite. Vazio = turno inválido.
 * `diaSemana` = 6 (sábado) com `sabadoAte` preenchido corta o dia nessa hora (meio período).
 */
export function faixasDoDia(t: Turno, diaSemana?: number): [number, number][] {
  const a = minutos(t.inicio), b = minutos(t.fim)
  if (a === null || b === null || b <= a) return []
  const pa = minutos(t.pausaInicio), pb = minutos(t.pausaFim)
  const faixas: [number, number][] = pa !== null && pb !== null && a < pa && pa < pb && pb < b ? [[a, pa], [pb, b]] : [[a, b]]
  const ate = diaSemana === 6 && t.sabadoAte ? minutos(t.sabadoAte) : null
  if (ate === null) return faixas
  return faixas.map(([x, y]) => [x, Math.min(y, ate)] as [number, number]).filter(([x, y]) => y > x)
}

export function turnoValido(t: Turno): string | null {
  if (minutos(t.inicio) === null || minutos(t.fim) === null) return 'Informe o horário de início e de fim.'
  if (faixasDoDia(t).length === 0) return 'O fim do turno tem que ser depois do início.'
  if (!t.dias.length) return 'Marque pelo menos um dia da semana.'
  if (t.dias.includes(6) && t.sabadoAte && faixasDoDia(t, 6).length === 0) return 'No sábado, o fim tem que ser depois do início do turno.'
  return null
}

/** Horas de trabalho num dia típico do turno (ou do dia da semana informado — sábado pode ser meio período). */
export function horasPorDia(t: Turno, diaSemana?: number): number {
  return faixasDoDia(t, diaSemana).reduce((s, [a, b]) => s + (b - a), 0) / 60
}

/**
 * Converte "segundos de trabalho a partir do começo" em data. As faixas são montadas sob
 * demanda até o horizonte; além dele, `data` devolve null.
 */
export class Calendario {
  private faixas: { ini: number; fim: number; acum: number }[] = []   // ms; acum = s de trabalho antes da faixa
  private diaCursor: Date
  private total = 0
  private esgotado = false
  readonly valido: boolean

  constructor(private comeco: Date, private turno: Turno) {
    this.valido = turnoValido(turno) === null
    this.diaCursor = new Date(comeco.getFullYear(), comeco.getMonth(), comeco.getDate())
  }

  private estender(ateSegundos: number) {
    if (!this.valido) { this.esgotado = true; return }
    const limite = new Date(this.comeco.getTime() + HORIZONTE_DIAS * 86400_000)
    while (this.total < ateSegundos && !this.esgotado) {
      if (this.diaCursor > limite) { this.esgotado = true; break }
      if (this.turno.dias.includes(this.diaCursor.getDay())) {
        for (const [a, b] of faixasDoDia(this.turno, this.diaCursor.getDay())) {
          const ini = new Date(this.diaCursor.getTime()); ini.setHours(0, a, 0, 0)
          const fim = new Date(this.diaCursor.getTime()); fim.setHours(0, b, 0, 0)
          const i = Math.max(ini.getTime(), this.comeco.getTime())
          if (fim.getTime() <= i) continue
          this.faixas.push({ ini: i, fim: fim.getTime(), acum: this.total })
          this.total += (fim.getTime() - i) / 1000
        }
      }
      this.diaCursor = new Date(this.diaCursor.getFullYear(), this.diaCursor.getMonth(), this.diaCursor.getDate() + 1)
    }
  }

  /** Data em que se completam `s` segundos de trabalho (null = além do horizonte). */
  data(s: number): Date | null {
    if (s <= 0) {
      this.estender(1)
      return this.faixas.length ? new Date(this.faixas[0].ini) : null
    }
    this.estender(s)
    if (this.total < s) return null
    let lo = 0, hi = this.faixas.length - 1
    while (lo < hi) {
      const meio = (lo + hi + 1) >> 1
      if (this.faixas[meio].acum < s) lo = meio; else hi = meio - 1
    }
    const f = this.faixas[lo]
    return new Date(f.ini + (s - f.acum) * 1000)
  }

  /** Começo de cada dia de trabalho até `s` segundos: [segundo de trabalho, data do dia]. */
  inicioDosDias(s: number): { s: number; dia: Date }[] {
    this.estender(s)
    const out: { s: number; dia: Date }[] = []
    let ultimo = ''
    for (const f of this.faixas) {
      if (f.acum > s) break
      const d = new Date(f.ini)
      const chave = d.toDateString()
      if (chave !== ultimo) { out.push({ s: f.acum, dia: d }); ultimo = chave }
    }
    return out
  }
}

export function duracaoDocumento(d: PrevisaoDocumento, r: Ritmo, aplicarFator: boolean): number {
  const leit = (d.m + d.u) * (aplicarFator ? r.fator : 1)
  const ativo = d.o * r.sOp + leit * r.sLeitura + r.sDocumento
  return ativo / Math.max(r.aproveitamento, 0.05)
}

export interface Agendado { doc: PrevisaoDocumento; conferente: number; ini: number; fim: number }
export interface Trecho { ini: number; fim: number; n: number }
export interface ResultadoSequencia {
  id: number; ini: number; fim: number; documentos: number; pecas: number
  emConferencia: Trecho | null   // notas que já estavam em conferência (seguem agora, fora da vez)
  naVez: Trecho | null           // as outras, quando chega a vez da sequência
}
export interface Simulacao {
  agendados: Agendado[]
  sequencias: ResultadoSequencia[]
  fim: number              // segundos de trabalho até terminar tudo
  horasPessoa: number      // soma das durações dos documentos (tempo de pessoa presente), igual para qualquer equipe
  conferentesUsados: number
}

/**
 * Ordem em que as notas são pegas com `juntas` sequências andando ao mesmo tempo: as notas em
 * conferência primeiro (já estão na mão de alguém), depois um rodízio entre as `juntas` sequências
 * mais antigas que ainda têm nota — quando uma acaba, a próxima da fila entra no lugar.
 * `juntas` = 1 é a ordem estrita do Pátio (uma sequência de cada vez).
 */
export function ordemDeTrabalho(docs: PrevisaoDocumento[], juntas: number): PrevisaoDocumento[] {
  const k = Math.max(1, Math.floor(juntas) || 1)
  const emConferencia = docs.filter((d) => d.st === 'conferindo')
  const filas = new Map<number, PrevisaoDocumento[]>()
  for (const d of docs) {
    if (d.st === 'conferindo') continue
    const f = filas.get(d.s)
    if (f) f.push(d); else filas.set(d.s, [d])
  }
  const pendentes = Array.from(filas.values())   // na ordem das sequências (o servidor já ordena)
  const ativas: PrevisaoDocumento[][] = []
  const out = [...emConferencia]
  let i = 0
  while (ativas.length < k && i < pendentes.length) ativas.push(pendentes[i++])
  let vez = 0
  while (ativas.length) {
    vez %= ativas.length
    const fila = ativas[vez]
    out.push(fila.shift()!)
    if (fila.length) vez++
    else if (i < pendentes.length) ativas[vez] = pendentes[i++]
    else ativas.splice(vez, 1)
  }
  return out
}

/**
 * Lista de tarefas. `conferentes` = quantidade (todos iguais) ou a velocidade de cada um (0–1].
 * Todos iguais: o documento vai para quem fica livre primeiro. Velocidades diferentes: para quem
 * o TERMINA primeiro — "livre primeiro" entregaria a nota de dois dias a quem confere 1 h por dia.
 */
export function simular(docs: PrevisaoDocumento[], conferentes: number | number[], r: Ritmo, aplicarFator: boolean, juntas = 1): Simulacao {
  const vel = Array.isArray(conferentes)
    ? (conferentes.length ? conferentes.slice(0, MAX_CONFERENTES).map((v) => Math.min(Math.max(Number(v) || 0, VELOCIDADE_MINIMA), 1)) : [1])
    : (new Array(Math.max(1, Math.min(MAX_CONFERENTES, Math.floor(conferentes) || 1))).fill(1) as number[])
  const n = vel.length
  const iguais = vel.every((v) => v === vel[0])
  const livre = new Array(n).fill(0) as number[]
  const agendados: Agendado[] = []
  const seqs = new Map<number, ResultadoSequencia>()
  let total = 0
  for (const doc of ordemDeTrabalho(docs, juntas)) {
    const base = duracaoDocumento(doc, r, aplicarFator)
    let k = 0
    if (iguais) { for (let i = 1; i < n; i++) if (livre[i] < livre[k]) k = i }
    else { for (let i = 1; i < n; i++) if (livre[i] + base / vel[i] < livre[k] + base / vel[k]) k = i }
    const dur = base / vel[k]
    const ini = livre[k], fim = ini + dur
    livre[k] = fim
    total += base   // horas de presença que o documento pede — não esticadas pela velocidade de quem pegou
    agendados.push({ doc, conferente: k, ini, fim })
    let s = seqs.get(doc.s)
    if (s) { s.ini = Math.min(s.ini, ini); s.fim = Math.max(s.fim, fim); s.documentos++; s.pecas += doc.p }
    else { s = { id: doc.s, ini, fim, documentos: 1, pecas: doc.p, emConferencia: null, naVez: null }; seqs.set(doc.s, s) }
    const chave = doc.st === 'conferindo' ? 'emConferencia' : 'naVez'
    const t = s[chave]
    if (t) { t.ini = Math.min(t.ini, ini); t.fim = Math.max(t.fim, fim); t.n++ }
    else s[chave] = { ini, fim, n: 1 }
  }
  const ordemSeq = new Map<number, number>()
  for (const d of docs) if (!ordemSeq.has(d.s)) ordemSeq.set(d.s, ordemSeq.size)
  return {
    agendados,
    sequencias: Array.from(seqs.values()).sort((a, b) => (ordemSeq.get(a.id)! - ordemSeq.get(b.id)!)),
    fim: agendados.length ? Math.max(...livre) : 0,
    horasPessoa: total / 3600,
    conferentesUsados: Math.min(n, docs.length),
  }
}

/**
 * Peças que faltam ao longo do tempo. Dentro de um documento as peças vão saindo aos poucos
 * (linear do começo ao fim dele) — com degrau no fim, um documento grande pareceria parado por
 * dias. `amostras` pontos + o fim de cada sequência.
 */
export function curvaRestante(sim: Simulacao, amostras = 360): { s: number; pecas: number }[] {
  const total = sim.agendados.reduce((a, x) => a + x.doc.p, 0)
  const tempos = new Set<number>()
  for (let i = 0; i <= amostras; i++) tempos.add((sim.fim * i) / amostras)
  for (const s of sim.sequencias) tempos.add(s.fim)
  const ordenados = Array.from(tempos).sort((a, b) => a - b)
  return ordenados.map((t) => {
    let feito = 0
    for (const a of sim.agendados) {
      if (t >= a.fim) feito += a.doc.p
      else if (t > a.ini) feito += a.doc.p * ((t - a.ini) / (a.fim - a.ini))
    }
    return { s: t, pecas: Math.max(total - feito, 0) }
  })
}

/** O documento que mais demora — ninguém termina antes dele, com qualquer equipe. */
export function maiorDocumento(docs: PrevisaoDocumento[], r: Ritmo, aplicarFator: boolean): { doc: PrevisaoDocumento; s: number } | null {
  let melhor: { doc: PrevisaoDocumento; s: number } | null = null
  for (const d of docs) {
    const s = duracaoDocumento(d, r, aplicarFator)
    if (!melhor || s > melhor.s) melhor = { doc: d, s }
  }
  return melhor
}

/** Término (segundos de trabalho) para `de`..`ate` conferentes; `equipeDe(n)` dá as velocidades da equipe de n pessoas. */
export function sensibilidade(
  docs: PrevisaoDocumento[], de: number, ate: number, r: Ritmo, aplicarFator: boolean, juntas = 1,
  equipeDe?: (n: number) => number[],
): { n: number; fim: number }[] {
  const out: { n: number; fim: number }[] = []
  for (let n = Math.max(1, de); n <= Math.min(ate, MAX_CONFERENTES); n++) out.push({ n, fim: simular(docs, equipeDe ? equipeDe(n) : n, r, aplicarFator, juntas).fim })
  return out
}

/** "3 d 4 h" / "5 h 20 min" / "12 min" em horas de trabalho (dia = horas do turno). */
export function duracaoTexto(segundos: number, horasDia: number): string {
  const min = Math.round(segundos / 60)
  if (min < 60) return `${min} min`
  const h = segundos / 3600
  if (horasDia > 0 && h >= horasDia) {
    const dias = Math.floor(h / horasDia)
    const resto = Math.round(h - dias * horasDia)
    return resto ? `${dias} d ${resto} h` : `${dias} d`
  }
  const hh = Math.floor(min / 60), mm = min % 60
  return mm ? `${hh} h ${mm} min` : `${hh} h`
}

const DIAS_CURTOS = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb']

export function dataHoraTexto(d: Date | null): string {
  if (!d) return 'além de 1 ano'
  const dd = String(d.getDate()).padStart(2, '0'), mm = String(d.getMonth() + 1).padStart(2, '0')
  const h = String(d.getHours()).padStart(2, '0'), mi = String(d.getMinutes()).padStart(2, '0')
  return `${DIAS_CURTOS[d.getDay()]} ${dd}/${mm} ${h}:${mi}`
}

export function diaTexto(d: Date): string {
  return `${DIAS_CURTOS[d.getDay()]} ${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}`
}
