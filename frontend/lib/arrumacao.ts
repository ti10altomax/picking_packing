/**
 * Arrumação aproximada das caixas no baú (2026-12-02, tela da doca). Não é a arrumação real —
 * fardo amassa, a carga vai pela ordem de entrega — é para ver "cabe ou não cabe" e quanto
 * sobra. Funções puras (testáveis) usadas pelo desenho 3D.
 *
 * `arrumar` (desde 02/12 à tarde, ideia tirada de uma simulação feita no Gemini):
 * pontos extremos — cada caixa vai para o canto livre mais ao fundo, mais baixo e mais à
 * esquerda onde cabe sem bater em outra e com pelo menos 65% da base apoiada (no chão ou em
 * caixas). Aproveita os buracos entre caixas de tamanhos diferentes. Caixa sempre em pé, pode
 * girar no chão. O que já está na doca entra primeiro (fica no fundo); dentro de cada grupo,
 * as maiores primeiro. A ordem de `posicionadas` é a ordem de carregamento (passo a passo).
 *
 * Custo cresce com o quadrado do número de caixas: acima de `LIMITE_PONTOS_EXTREMOS` usa a
 * arrumação antiga por colunas (`arrumarColunas`), que é linear.
 *
 * Medidas em cm. Eixos: x = comprimento do baú (fundo → porta), y = altura, z = largura.
 */

export type Bau = { comprimento: number; largura: number; altura: number }
export type Caixa = { id: number; comprimento: number; largura: number; altura: number; naDoca: boolean }
export type Posicionada = {
  id: number; naDoca: boolean
  x: number; y: number; z: number      // canto mais perto do fundo/chão/lado esquerdo
  dx: number; dy: number; dz: number   // tamanho nos eixos
}
export type Arrumacao = {
  posicionadas: Posicionada[]
  naoCouberam: number[]
  comprimentoUsado: number            // até onde a carga chegou (cm, do fundo)
  metodo: 'pontos_extremos' | 'colunas'
}

export const LIMITE_PONTOS_EXTREMOS = 700
const EPS = 0.01
const APOIO_MINIMO = 0.65

export function arrumar(bau: Bau, caixas: Caixa[]): Arrumacao {
  if (caixas.length > LIMITE_PONTOS_EXTREMOS) return arrumarColunas(bau, caixas)
  const posicionadas: Posicionada[] = []
  const naoCouberam: number[] = []
  let pontos: { x: number; y: number; z: number }[] = [{ x: 0, y: 0, z: 0 }]

  const ordem = [...caixas].sort((a, b) => {
    if (a.naDoca !== b.naDoca) return a.naDoca ? -1 : 1
    const ba = a.comprimento * a.largura, bb = b.comprimento * b.largura
    if (Math.abs(bb - ba) > 1) return bb - ba
    return b.altura - a.altura
  })

  const bate = (c: Posicionada) => posicionadas.some((p) =>
    c.x < p.x + p.dx - EPS && p.x < c.x + c.dx - EPS
    && c.y < p.y + p.dy - EPS && p.y < c.y + c.dy - EPS
    && c.z < p.z + p.dz - EPS && p.z < c.z + c.dz - EPS)

  const apoiada = (c: Posicionada) => {
    if (c.y <= EPS) return true
    let area = 0
    for (const p of posicionadas) {
      if (Math.abs(p.y + p.dy - c.y) > 0.5) continue
      const ox = Math.min(c.x + c.dx, p.x + p.dx) - Math.max(c.x, p.x)
      const oz = Math.min(c.z + c.dz, p.z + p.dz) - Math.max(c.z, p.z)
      if (ox > 0 && oz > 0) area += ox * oz
    }
    return area >= c.dx * c.dz * APOIO_MINIMO
  }

  for (const cx of ordem) {
    const giros: [number, number][] = [[cx.comprimento, cx.largura]]
    if (cx.comprimento !== cx.largura) giros.push([cx.largura, cx.comprimento])
    pontos.sort((a, b) => (Math.abs(a.x - b.x) > 1 ? a.x - b.x : Math.abs(a.y - b.y) > 1 ? a.y - b.y : a.z - b.z))
    let melhor: Posicionada | null = null
    let melhorNota = Infinity
    for (const pt of pontos) {
      // os pontos estão em ordem de x: depois de achar um lugar, não adianta olhar muito à frente
      if (melhor && pt.x > melhor.x + 120) break
      for (const [dx, dz] of giros) {
        if (pt.x + dx > bau.comprimento + EPS || pt.y + cx.altura > bau.altura + EPS || pt.z + dz > bau.largura + EPS) continue
        const c: Posicionada = { id: cx.id, naDoca: cx.naDoca, x: pt.x, y: pt.y, z: pt.z, dx, dy: cx.altura, dz }
        const nota = c.x * 10000 + c.y * 100 + c.z
        if (nota >= melhorNota || bate(c) || !apoiada(c)) continue
        melhor = c
        melhorNota = nota
      }
    }
    if (!melhor) { naoCouberam.push(cx.id); continue }
    posicionadas.push(melhor)
    for (const np of [
      { x: melhor.x + melhor.dx, y: melhor.y, z: melhor.z },
      { x: melhor.x, y: melhor.y + melhor.dy, z: melhor.z },
      { x: melhor.x, y: melhor.y, z: melhor.z + melhor.dz },
    ]) {
      if (np.x >= bau.comprimento - 5 || np.y >= bau.altura - 5 || np.z >= bau.largura - 5) continue
      if (!pontos.some((p) => Math.abs(p.x - np.x) < 0.5 && Math.abs(p.y - np.y) < 0.5 && Math.abs(p.z - np.z) < 0.5)) pontos.push(np)
    }
    // ponto que ficou dentro de uma caixa não serve mais
    pontos = pontos.filter((p) => !(p.x >= melhor!.x - EPS && p.x < melhor!.x + melhor!.dx - EPS
      && p.y >= melhor!.y - EPS && p.y < melhor!.y + melhor!.dy - EPS
      && p.z >= melhor!.z - EPS && p.z < melhor!.z + melhor!.dz - EPS))
  }
  const comprimentoUsado = posicionadas.reduce((m, p) => Math.max(m, p.x + p.dx), 0)
  return { posicionadas, naoCouberam, comprimentoUsado, metodo: 'pontos_extremos' }
}

// ---------------------------------------------------------------------------
// Arrumação antiga por colunas (linear) — para muitas caixas
// ---------------------------------------------------------------------------

type Coluna = { base: [number, number]; naDoca: boolean; caixas: Caixa[]; altura: number }

const chaveBase = (c: Caixa) => {
  const [a, b] = c.comprimento >= c.largura ? [c.comprimento, c.largura] : [c.largura, c.comprimento]
  return { base: [a, b] as [number, number], chave: `${a}x${b}` }
}

function montarColunas(caixas: Caixa[], tetoAltura: number, naDoca: boolean): { colunas: Coluna[]; altas: Caixa[] } {
  const colunas: Coluna[] = []
  const abertas = new Map<string, Coluna>()
  const altas: Caixa[] = []
  for (const c of [...caixas].sort((a, b) => b.altura - a.altura)) {
    if (c.altura > tetoAltura) { altas.push(c); continue }
    const { base, chave } = chaveBase(c)
    let col = abertas.get(chave)
    if (!col || col.altura + c.altura > tetoAltura) {
      col = { base, naDoca, caixas: [], altura: 0 }
      colunas.push(col)
      abertas.set(chave, col)
    }
    col.caixas.push(c)
    col.altura += c.altura
  }
  colunas.sort((a, b) => b.base[0] * b.base[1] - a.base[0] * a.base[1])
  return { colunas, altas }
}

export function arrumarColunas(bau: Bau, caixas: Caixa[]): Arrumacao {
  const posicionadas: Posicionada[] = []
  const naoCouberam: number[] = []
  let xFileira = 0
  let profFileira = 0
  let zCursor = 0

  const colocarColuna = (col: Coluna): boolean => {
    const opcoes: [number, number][] = [[col.base[1], col.base[0]], [col.base[0], col.base[1]]]
    for (const novaFileira of [false, true]) {
      const x0 = novaFileira ? xFileira + profFileira : xFileira
      const z0 = novaFileira ? 0 : zCursor
      for (const [dx, dz] of [...opcoes].sort((a, b) => a[0] - b[0])) {
        if (z0 + dz > bau.largura + EPS || x0 + dx > bau.comprimento + EPS) continue
        if (novaFileira) { xFileira = x0; profFileira = 0 }
        profFileira = Math.max(profFileira, dx)
        zCursor = z0 + dz
        let y = 0
        for (const c of col.caixas) {
          posicionadas.push({ id: c.id, naDoca: col.naDoca, x: xFileira, y, z: z0, dx, dy: c.altura, dz })
          y += c.altura
        }
        return true
      }
    }
    return false
  }

  for (const grupo of [true, false]) {
    const { colunas, altas } = montarColunas(caixas.filter((c) => c.naDoca === grupo), bau.altura, grupo)
    naoCouberam.push(...altas.map((c) => c.id))
    for (const col of colunas) {
      if (!colocarColuna(col)) naoCouberam.push(...col.caixas.map((c) => c.id))
    }
  }
  const comprimentoUsado = posicionadas.reduce((m, p) => Math.max(m, p.x + p.dx), 0)
  return { posicionadas, naoCouberam, comprimentoUsado, metodo: 'colunas' }
}

/** Conferência da arrumação (usada no teste): nada sai do baú, nada se sobrepõe e nada flutua. */
export function conferir(bau: Bau, a: Arrumacao): string[] {
  const erros: string[] = []
  const ps = a.posicionadas
  for (const p of ps) {
    if (p.x < -EPS || p.y < -EPS || p.z < -EPS || p.x + p.dx > bau.comprimento + EPS
      || p.y + p.dy > bau.altura + EPS || p.z + p.dz > bau.largura + EPS) erros.push(`caixa ${p.id} fora do baú`)
  }
  for (let i = 0; i < ps.length; i++) {
    for (let j = i + 1; j < ps.length; j++) {
      const p = ps[i], q = ps[j]
      if (p.x < q.x + q.dx - EPS && q.x < p.x + p.dx - EPS && p.y < q.y + q.dy - EPS && q.y < p.y + p.dy - EPS
        && p.z < q.z + q.dz - EPS && q.z < p.z + p.dz - EPS) erros.push(`caixas ${p.id} e ${q.id} sobrepostas`)
    }
    const p = ps[i]
    if (p.y > EPS) {
      const apoio = ps.some((q) => Math.abs(q.y + q.dy - p.y) <= 0.5
        && Math.min(p.x + p.dx, q.x + q.dx) > Math.max(p.x, q.x) && Math.min(p.z + p.dz, q.z + q.dz) > Math.max(p.z, q.z))
      if (!apoio) erros.push(`caixa ${p.id} flutuando`)
    }
  }
  return erros
}

/** Atalhos de tamanho de caminhão (medidas internas típicas do baú; conferir no caminhão real). */
export const TAMANHOS_CAMINHAO: { nome: string; comprimento: number; largura: number; altura: number; pesoKg: number }[] = [
  { nome: 'Fiorino / VUC', comprimento: 320, largura: 180, altura: 190, pesoKg: 1500 },
  { nome: 'Toco', comprimento: 650, largura: 240, altura: 250, pesoKg: 6000 },
  { nome: 'Truck', comprimento: 850, largura: 245, altura: 260, pesoKg: 12000 },
  { nome: 'Carreta baú', comprimento: 1450, largura: 250, altura: 270, pesoKg: 25000 },
]
