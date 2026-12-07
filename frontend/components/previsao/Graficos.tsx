'use client'
import { useRef, useState, type ReactNode } from 'react'

/**
 * Gráficos da Gestão → Previsão (2026-12-04). SVG desenhado à mão como o resto do projeto (sem
 * biblioteca). Eixo do tempo = só o horário de trabalho ("segundos de trabalho"), com a divisão
 * dos dias marcada — noites e fins de semana não ocupam espaço.
 *
 * Cores: azul / laranja / água da paleta validada (skill dataviz), passos próprios no escuro.
 * Uma cor só para sequências (podem passar de 8): a identidade vem do rótulo, não da cor.
 */

export const COR = {
  azul: 'fill-[#257de0] dark:fill-[#338ced]',
  azulClaro: 'fill-[#84b9f3] dark:fill-[#1b64be]',
  laranja: 'fill-[#f47230] dark:fill-[#e76624]',
  agua: 'fill-[#00b894] dark:fill-[#00a888]',
  linhaAzul: 'stroke-[#257de0] dark:stroke-[#338ced]',
}

const num = (n: number) => Math.round(n).toLocaleString('pt-BR')

/** Passo "redondo" para ~`alvo` divisões (1, 2, 5, 10, 20, 50…). */
function passoRedondo(max: number, alvo = 5): number {
  const bruto = Math.max(max / alvo, 1e-9)
  const pot = Math.pow(10, Math.floor(Math.log10(bruto)))
  for (const m of [1, 2, 5, 10]) if (m * pot >= bruto) return m * pot
  return 10 * pot
}

// ---------------------------------------------------------------------------
// Dica (tooltip) que segue o mouse dentro do gráfico
// ---------------------------------------------------------------------------

type DicaEstado = { x: number; y: number; conteudo: ReactNode } | null

function useDica() {
  const caixa = useRef<HTMLDivElement>(null)
  const [dica, setDica] = useState<DicaEstado>(null)
  const mostrar = (e: React.MouseEvent, conteudo: ReactNode) => {
    const r = caixa.current?.getBoundingClientRect()
    if (!r) return
    setDica({ x: e.clientX - r.left, y: e.clientY - r.top, conteudo })
  }
  const esconder = () => setDica(null)
  const largura = caixa.current?.clientWidth ?? 0
  const elemento = dica && (
    <div
      className="pointer-events-none absolute z-10 rounded-lg border border-surface-border bg-surface-card px-2.5 py-1.5 text-xs text-ink shadow-lg max-w-[260px]"
      style={{ left: Math.min(dica.x + 12, Math.max(largura - 270, 0)), top: dica.y + 14 }}
    >
      {dica.conteudo}
    </div>
  )
  return { caixa, mostrar, esconder, elemento }
}

// ---------------------------------------------------------------------------
// Eixo de tempo de trabalho (divisões dos dias)
// ---------------------------------------------------------------------------

function EixoDias({ dias, x, topo, base, rotulo }: {
  dias: { s: number; dia: Date }[]; x: (s: number) => number; topo: number; base: number; rotulo: (d: Date) => string
}) {
  // rótulo só onde cabe: começando à tarde, o 1º dia é estreito e o rótulo dele encostaria no do 2º
  const ESPACO = 64
  const comRotulo = new Set<number>()
  let ultimo = -Infinity
  dias.forEach((d, i) => {
    const px = x(d.s)
    const proximo = i + 1 < dias.length ? x(dias[i + 1].s) : Infinity
    if (px - ultimo >= ESPACO && (i > 0 || proximo - px >= ESPACO)) { comRotulo.add(i); ultimo = px }
  })
  return (
    <g>
      {dias.map((d, i) => (
        <g key={d.s}>
          <line x1={x(d.s)} x2={x(d.s)} y1={topo} y2={base} className="stroke-surface-border" strokeWidth="1" strokeDasharray={i === 0 ? undefined : '3 3'} />
          {comRotulo.has(i) && (
            <text x={x(d.s) + 3} y={topo - 4} fontSize="11" className="fill-ink-subtle">{rotulo(d.dia)}</text>
          )}
        </g>
      ))}
    </g>
  )
}

// ---------------------------------------------------------------------------
// 1. Linha do tempo das sequências (Gantt)
// ---------------------------------------------------------------------------

export interface LinhaGantt {
  id: number; rotulo: string; ini: number; fim: number; fimTexto: string; detalhe: string
  emConferencia: { ini: number; fim: number } | null   // trecho claro: notas que já estão em conferência
  naVez: { ini: number; fim: number } | null           // trecho cheio: quando chega a vez da sequência
  linhasDica: string[]
}

export function GanttSequencias({ linhas, fimTotal, dias, rotuloDia }: {
  linhas: LinhaGantt[]; fimTotal: number; dias: { s: number; dia: Date }[]; rotuloDia: (d: Date) => string
}) {
  const { caixa, mostrar, esconder, elemento } = useDica()
  const L = 960, esq = 190, dir = 118, topo = 26, linha = 26
  const A = topo + linhas.length * linha + 8
  const larg = L - esq - dir
  const x = (s: number) => esq + (fimTotal > 0 ? (s / fimTotal) * larg : 0)
  return (
    <div ref={caixa} className="relative overflow-x-auto" onMouseLeave={esconder}>
      {linhas.some((l) => l.emConferencia) && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-muted mb-1">
          <span className="inline-flex items-center gap-1.5"><svg width="14" height="8"><rect width="14" height="8" rx="2" className={COR.azulClaro} /></svg>notas que já estão em conferência</span>
          <span className="inline-flex items-center gap-1.5"><svg width="14" height="12"><rect width="14" height="12" rx="3" className={COR.azul} /></svg>vez da sequência</span>
        </div>
      )}
      <svg viewBox={`0 0 ${L} ${A}`} className="w-full min-w-[640px]" role="img" aria-label="Linha do tempo das sequências">
        <EixoDias dias={dias} x={x} topo={topo} base={A - 6} rotulo={rotuloDia} />
        {linhas.map((l, i) => {
          const y = topo + i * linha
          const w = Math.max(x(l.fim) - x(l.ini), 3)
          return (
            <g key={l.id} onMouseMove={(e) => mostrar(e, <>
              <div className="font-semibold">{l.rotulo}</div>
              {l.linhasDica.map((t, k) => <div key={k}>{t}</div>)}
              <div>Termina <b>{l.fimTexto}</b></div>
              <div className="text-ink-muted">{l.detalhe}</div>
            </>)}>
              <rect x={0} y={y} width={L} height={linha} fill="transparent" />
              <text x={esq - 8} y={y + linha / 2 + 4} textAnchor="end" fontSize="12" className="fill-ink">{l.rotulo.length > 28 ? l.rotulo.slice(0, 27) + '…' : l.rotulo}</text>
              {l.emConferencia && (
                <rect x={x(l.emConferencia.ini)} y={y + 9} width={Math.max(x(l.emConferencia.fim) - x(l.emConferencia.ini), 3)}
                  height={linha - 18} rx="3" className={COR.azulClaro} />
              )}
              {l.naVez && (
                <rect x={x(l.naVez.ini)} y={y + 6} width={Math.max(x(l.naVez.fim) - x(l.naVez.ini), 3)}
                  height={linha - 12} rx="4" className={COR.azul} />
              )}
              <text x={x(l.ini) + w + 6} y={y + linha / 2 + 4} fontSize="11" className="fill-ink-muted">{l.fimTexto}</text>
            </g>
          )
        })}
      </svg>
      {elemento}
    </div>
  )
}

// ---------------------------------------------------------------------------
// 2. Linha do tempo por conferente (cada barra = um documento)
// ---------------------------------------------------------------------------

export interface SegmentoConferente { conferente: number; ini: number; fim: number; seqIndice: number; titulo: string; detalhe: string }

export function FaixasConferentes({ segmentos, conferentes, fimTotal, dias, rotuloDia, rotulos }: {
  segmentos: SegmentoConferente[]; conferentes: number; fimTotal: number; dias: { s: number; dia: Date }[]; rotuloDia: (d: Date) => string
  rotulos?: string[]   // nome de cada linha (operador por operador); sem isso, "Conf. N"
}) {
  const { caixa, mostrar, esconder, elemento } = useDica()
  const L = 960, esq = rotulos ? 124 : 70, dir = 16, topo = 26
  const linha = conferentes > 24 ? 12 : conferentes > 12 ? 16 : 22
  const A = topo + conferentes * linha + 8
  const larg = L - esq - dir
  const x = (s: number) => esq + (fimTotal > 0 ? (s / fimTotal) * larg : 0)
  return (
    <div ref={caixa} className="relative overflow-x-auto" onMouseLeave={esconder}>
      <svg viewBox={`0 0 ${L} ${A}`} className="w-full min-w-[640px]" role="img" aria-label="Linha do tempo por conferente">
        <EixoDias dias={dias} x={x} topo={topo} base={A - 6} rotulo={rotuloDia} />
        {Array.from({ length: conferentes }, (_, i) => (
          <text key={i} x={esq - 8} y={topo + i * linha + linha / 2 + 4} textAnchor="end" fontSize="11" className="fill-ink-muted">
            {rotulos ? (rotulos[i] ?? '') : conferentes > 24 && i % 2 ? '' : `Conf. ${i + 1}`}
          </text>
        ))}
        {segmentos.map((g, k) => {
          const x0 = x(g.ini), x1 = x(g.fim)
          const w = x1 - x0 > 3 ? x1 - x0 - 2 : Math.max(x1 - x0, 1)   // 2 px de folga entre documentos
          return (
            <rect
              key={k} x={x0} y={topo + g.conferente * linha + 2} width={w} height={linha - 4} rx={linha > 14 ? 3 : 1.5}
              className={g.seqIndice % 2 ? COR.azulClaro : COR.azul}
              onMouseMove={(e) => mostrar(e, <><div className="font-semibold">{g.titulo}</div><div className="text-ink-muted whitespace-pre-line">{g.detalhe}</div></>)}
            />
          )
        })}
      </svg>
      {elemento}
    </div>
  )
}

// ---------------------------------------------------------------------------
// 3. Quanto falta ao longo do tempo (degraus)
// ---------------------------------------------------------------------------

export function CurvaRestante({ pontos, fimTotal, dias, rotuloDia, dataTexto, marcas }: {
  pontos: { s: number; pecas: number }[]; fimTotal: number; dias: { s: number; dia: Date }[]
  rotuloDia: (d: Date) => string; dataTexto: (s: number) => string
  marcas: { s: number; rotulo: string }[]
}) {
  const { caixa, mostrar, esconder, elemento } = useDica()
  const [cursor, setCursor] = useState<number | null>(null)
  const L = 960, A = 280, e = 70, d = 20, t = 26, b = 28
  const larg = L - e - d, alt = A - t - b
  const max = Math.max(1, pontos[0]?.pecas ?? 1)
  const x = (s: number) => e + (fimTotal > 0 ? (s / fimTotal) * larg : 0)
  const y = (v: number) => t + alt - (v / max) * alt
  let caminho = ''
  pontos.forEach((p, i) => {
    caminho += `${i === 0 ? "M" : "L"}${x(p.s)},${y(p.pecas)}`
  })
  const area = caminho + `H${x(fimTotal)}V${y(0)}H${x(0)}Z`
  const valorEm = (s: number) => {
    let v = pontos[0]?.pecas ?? 0
    for (const p of pontos) { if (p.s <= s) v = p.pecas; else break }
    return v
  }
  const mover = (ev: React.MouseEvent<SVGSVGElement>) => {
    const r = (ev.currentTarget as SVGSVGElement).getBoundingClientRect()
    const px = ((ev.clientX - r.left) / r.width) * L
    const s = Math.min(Math.max(((px - e) / larg) * fimTotal, 0), fimTotal)
    setCursor(s)
    mostrar(ev, <><div className="font-semibold">{dataTexto(s)}</div><div>Faltam <b>{num(valorEm(s))}</b> peças</div></>)
  }
  return (
    <div ref={caixa} className="relative overflow-x-auto" onMouseLeave={() => { esconder(); setCursor(null) }}>
      <svg viewBox={`0 0 ${L} ${A}`} className="w-full min-w-[640px]" role="img" aria-label="Peças que faltam conferir ao longo do tempo" onMouseMove={mover}>
        {[0, 0.25, 0.5, 0.75, 1].map((f) => (
          <g key={f}>
            <line x1={e} x2={L - d} y1={y(max * f)} y2={y(max * f)} className="stroke-surface-border" strokeWidth="1" />
            <text x={e - 6} y={y(max * f) + 4} textAnchor="end" fontSize="11" className="fill-ink-subtle">{num(max * f)}</text>
          </g>
        ))}
        <EixoDias dias={dias} x={x} topo={t} base={t + alt} rotulo={rotuloDia} />
        <path d={area} className="fill-[#257de0]/10 dark:fill-[#338ced]/15" />
        <path d={caminho} fill="none" className={COR.linhaAzul} strokeWidth="2" strokeLinejoin="round" />
        {marcas.map((m) => (
          <g key={m.s + m.rotulo}>
            <circle cx={x(m.s)} cy={y(valorEm(m.s))} r="4" className={`${COR.azul} stroke-surface-card`} strokeWidth="2" />
          </g>
        ))}
        {cursor !== null && (
          <g>
            <line x1={x(cursor)} x2={x(cursor)} y1={t} y2={t + alt} className="stroke-ink-subtle" strokeWidth="1" />
            <circle cx={x(cursor)} cy={y(valorEm(cursor))} r="5" className={`${COR.azul} stroke-surface-card`} strokeWidth="2" />
          </g>
        )}
        <text x={e} y={A - 8} fontSize="11" className="fill-ink-subtle">Só o horário de trabalho · cada ponto = fim de uma sequência</text>
      </svg>
      {elemento}
    </div>
  )
}

// ---------------------------------------------------------------------------
// 4. Término × quantidade de conferentes
// ---------------------------------------------------------------------------

export function Sensibilidade({ pontos, escolhido, horasDia, dataTexto, duracao }: {
  pontos: { n: number; fim: number }[]; escolhido: number; horasDia: number
  dataTexto: (s: number) => string; duracao: (s: number) => string
}) {
  const { caixa, mostrar, esconder, elemento } = useDica()
  const L = 620, A = 280, e = 52, d = 20, t = 26, b = 36
  const larg = L - e - d, alt = A - t - b
  const maxH = Math.max(1, ...pontos.map((p) => p.fim / 3600))
  // em dias de trabalho quando passa de um dia e meio, senão em horas
  const emDias = horasDia > 0 && maxH > horasDia * 1.5
  const unidade = emDias ? horasDia : 1
  const passoH = passoRedondo(maxH / unidade) * unidade
  const linhasH: number[] = []
  for (let h = 0; h <= maxH + passoH * 0.999; h += passoH) linhasH.push(h)
  const topoH = linhasH[linhasH.length - 1] || maxH
  const x = (n: number) => e + (pontos.length > 1 ? ((n - pontos[0].n) / (pontos[pontos.length - 1].n - pontos[0].n)) * larg : larg / 2)
  const y = (h: number) => t + alt - (h / topoH) * alt
  const linha = pontos.map((p) => `${x(p.n)},${y(p.fim / 3600)}`).join(' ')
  return (
    <div ref={caixa} className="relative overflow-x-auto" onMouseLeave={esconder}>
      <svg viewBox={`0 0 ${L} ${A}`} className="w-full min-w-[420px]" role="img" aria-label="Tempo até terminar conforme a quantidade de conferentes">
        {linhasH.map((h) => (
          <g key={h}>
            <line x1={e} x2={L - d} y1={y(h)} y2={y(h)} className="stroke-surface-border" strokeWidth="1" />
            <text x={e - 6} y={y(h) + 4} textAnchor="end" fontSize="11" className="fill-ink-subtle">
              {emDias ? `${num(h / horasDia)} d` : `${num(h)} h`}
            </text>
          </g>
        ))}
        <polyline points={linha} fill="none" className={COR.linhaAzul} strokeWidth="2" strokeLinejoin="round" />
        {pontos.map((p) => {
          const sel = p.n === escolhido
          return (
            <g key={p.n} onMouseMove={(ev) => mostrar(ev, <><div className="font-semibold">{p.n} conferente{p.n > 1 ? 's' : ''}</div><div>{duracao(p.fim)} de trabalho</div><div>Termina {dataTexto(p.fim)}</div></>)}>
              <rect x={x(p.n) - 12} y={t} width={24} height={alt} fill="transparent" />
              <circle cx={x(p.n)} cy={y(p.fim / 3600)} r={sel ? 7 : 4} className={`${COR.azul} stroke-surface-card`} strokeWidth="2" />
              <text x={x(p.n)} y={A - b + 18} textAnchor="middle" fontSize="11" className={sel ? 'fill-ink font-semibold' : 'fill-ink-subtle'}>{p.n}</text>
              {sel && (
                <text x={x(p.n)} y={y(p.fim / 3600) - 12} textAnchor="middle" fontSize="12" fontWeight="600" className="fill-ink stroke-surface-card" strokeWidth="3" paintOrder="stroke">
                  {dataTexto(p.fim)}
                </text>
              )}
            </g>
          )
        })}
        <text x={e + larg / 2} y={A - 4} textAnchor="middle" fontSize="11" className="fill-ink-subtle">conferentes</text>
      </svg>
      {elemento}
    </div>
  )
}

// ---------------------------------------------------------------------------
// 5. Leituras por sequência (barras empilhadas)
// ---------------------------------------------------------------------------

export interface LinhaLeituras { id: number; rotulo: string; ops: number; mult: number; unit: number; pecas: number }

const PARTES = [
  { chave: 'ops' as const, nome: 'OP (fardo ou caixa fechada)', cor: COR.azul, legenda: 'bg-[#257de0] dark:bg-[#338ced]' },
  { chave: 'mult' as const, nome: 'Com multiplicador', cor: COR.laranja, legenda: 'bg-[#f47230] dark:bg-[#e76624]' },
  { chave: 'unit' as const, nome: 'Uma a uma', cor: COR.agua, legenda: 'bg-[#00b894] dark:bg-[#00a888]' },
]

export function LeiturasPorSequencia({ linhas }: { linhas: LinhaLeituras[] }) {
  const { caixa, mostrar, esconder, elemento } = useDica()
  const L = 640, esq = 150, dir = 56, topo = 6, linha = 24
  const A = topo + linhas.length * linha + 6
  const larg = L - esq - dir
  const max = Math.max(1, ...linhas.map((l) => l.ops + l.mult + l.unit))
  return (
    <div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-muted mb-2">
        {PARTES.map((p) => <span key={p.chave}><span className={`inline-block w-3 h-3 rounded-sm align-middle mr-1 ${p.legenda}`} />{p.nome}</span>)}
      </div>
      <div ref={caixa} className="relative overflow-x-auto" onMouseLeave={esconder}>
        <svg viewBox={`0 0 ${L} ${A}`} className="w-full min-w-[420px]" role="img" aria-label="Leituras previstas por sequência">
          {linhas.map((l, i) => {
            const y = topo + i * linha
            let cx = esq
            const total = l.ops + l.mult + l.unit
            return (
              <g key={l.id}>
                <text x={esq - 8} y={y + linha / 2 + 4} textAnchor="end" fontSize="12" className="fill-ink">{l.rotulo.length > 22 ? l.rotulo.slice(0, 21) + '…' : l.rotulo}</text>
                {PARTES.map((p) => {
                  const v = l[p.chave]
                  if (!v) return null
                  const w = (v / max) * larg
                  const r = (
                    <rect
                      key={p.chave} x={cx} y={y + 5} width={Math.max(w - 2, 1)} height={linha - 10} rx="3" className={p.cor}
                      onMouseMove={(e) => mostrar(e, <><div className="font-semibold">{l.rotulo}</div><div>{p.nome}: <b>{num(v)}</b> leituras</div><div className="text-ink-muted">{num(total)} leituras · {num(l.pecas)} peças</div></>)}
                    />
                  )
                  cx += w
                  return r
                })}
                <text x={cx + 4} y={y + linha / 2 + 4} fontSize="11" className="fill-ink-muted">{num(total)}</text>
              </g>
            )
          })}
        </svg>
        {elemento}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// 6. Previsto × real (conferências do histórico), escala logarítmica
// ---------------------------------------------------------------------------

export function Dispersao({ pontos }: { pontos: [number, number][] }) {
  const { caixa, mostrar, esconder, elemento } = useDica()
  const L = 520, A = 360, e = 56, d = 16, t = 14, b = 40
  const larg = L - e - d, alt = A - t - b
  const max = Math.max(10, ...pontos.flat())
  const lmax = Math.log10(max) * 1.02
  const x = (v: number) => e + (Math.log10(Math.max(v, 1)) / lmax) * larg
  const y = (v: number) => t + alt - (Math.log10(Math.max(v, 1)) / lmax) * alt
  const marcas = [1, 10, 100, 1000, 10000].filter((m) => m <= max * 1.05)
  return (
    <div ref={caixa} className="relative overflow-x-auto" onMouseLeave={esconder}>
      <svg viewBox={`0 0 ${L} ${A}`} className="w-full max-w-[560px] min-w-[320px]" role="img" aria-label="Leituras previstas e reais por documento conferido">
        {marcas.map((m) => (
          <g key={m}>
            <line x1={e} x2={L - d} y1={y(m)} y2={y(m)} className="stroke-surface-border" strokeWidth="1" />
            <line x1={x(m)} x2={x(m)} y1={t} y2={t + alt} className="stroke-surface-border" strokeWidth="1" />
            <text x={e - 6} y={y(m) + 4} textAnchor="end" fontSize="11" className="fill-ink-subtle">{num(m)}</text>
            <text x={x(m)} y={t + alt + 16} textAnchor="middle" fontSize="11" className="fill-ink-subtle">{num(m)}</text>
          </g>
        ))}
        <line x1={x(1)} y1={y(1)} x2={x(max)} y2={y(max)} className="stroke-ink-subtle" strokeWidth="1.5" strokeDasharray="5 4" />
        {pontos.map(([p, r], i) => (
          <circle
            key={i} cx={x(p)} cy={y(r)} r="3" className={`${COR.azul} opacity-50`}
            onMouseMove={(ev) => mostrar(ev, <><div>Previsto: <b>{num(p)}</b> leituras</div><div>Real: <b>{num(r)}</b></div></>)}
          />
        ))}
        <text x={e + larg / 2} y={A - 6} textAnchor="middle" fontSize="11" className="fill-ink-subtle">leituras previstas</text>
        <text x={14} y={t + alt / 2} textAnchor="middle" fontSize="11" className="fill-ink-subtle" transform={`rotate(-90 14 ${t + alt / 2})`}>leituras reais</text>
      </svg>
      {elemento}
    </div>
  )
}
