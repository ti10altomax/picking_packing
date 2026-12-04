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
  horasPessoa: number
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

/** Lista de tarefas: cada documento vai para o conferente que fica livre primeiro. */
export function simular(docs: PrevisaoDocumento[], conferentes: number, r: Ritmo, aplicarFator: boolean, juntas = 1): Simulacao {
  const n = Math.max(1, Math.min(MAX_CONFERENTES, Math.floor(conferentes) || 1))
  const livre = new Array(n).fill(0) as number[]
  const agendados: Agendado[] = []
  const seqs = new Map<number, ResultadoSequencia>()
  let total = 0
  for (const doc of ordemDeTrabalho(docs, juntas)) {
    let k = 0
    for (let i = 1; i < n; i++) if (livre[i] < livre[k]) k = i
    const dur = duracaoDocumento(doc, r, aplicarFator)
    const ini = livre[k], fim = ini + dur
    livre[k] = fim
    total += dur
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

/** Término (segundos de trabalho) para `de`..`ate` conferentes. */
export function sensibilidade(docs: PrevisaoDocumento[], de: number, ate: number, r: Ritmo, aplicarFator: boolean, juntas = 1): { n: number; fim: number }[] {
  const out: { n: number; fim: number }[] = []
  for (let n = Math.max(1, de); n <= Math.min(ate, MAX_CONFERENTES); n++) out.push({ n, fim: simular(docs, n, r, aplicarFator, juntas).fim })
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
