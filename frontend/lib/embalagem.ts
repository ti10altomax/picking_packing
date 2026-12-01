'use client'
import { useEffect, useState } from 'react'
import { conferenciaApi } from '@/lib/api'

/**
 * Embalagens do Senior (E059EMB) na conferência (2026-12-01).
 *
 * O conferente escolhe a embalagem ao abrir cada volume (obrigatório); o sistema deixa
 * marcada a do produto (E075DER.CODEMB → `codemb` do item no detalhe). Na tela do conferente
 * o volume é só "Volume N"; a embalagem real aparece em Conferidos para a cotação de frete.
 */
export type Embalagem = {
  codigo: number
  descricao: string
  abreviacao: string
  tipo: 'caixa' | 'fardo' | 'outro'
  comprimento: number | null
  largura: number | null
  altura: number | null
}

/** "60 × 38 × 28 cm" (ou vazio sem as três medidas) */
export function medidasEmbalagem(e: Pick<Embalagem, 'comprimento' | 'largura' | 'altura'> | null | undefined) {
  if (!e || !e.comprimento || !e.largura || !e.altura) return ''
  const n = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(1).replace('.', ','))
  return `${n(e.comprimento)} × ${n(e.largura)} × ${n(e.altura)} cm`
}

type ItemComEmbalagem = { codemb?: number | null; qtd_pedida: number; qtd_separada: number; status: string }

/**
 * Embalagem a deixar marcada: a do produto bipado (`preferida`), senão a dos itens que
 * ainda faltam com mais peças; null quando nenhum item tem embalagem no cadastro.
 */
export function sugerirEmbalagem(
  itens: ItemComEmbalagem[], embalagens: Embalagem[], preferida?: number | null,
): number | null {
  const ativas = new Set(embalagens.map((e) => e.codigo))
  if (preferida && ativas.has(preferida)) return preferida
  const faltam = new Map<number, number>()
  for (const i of itens) {
    if (i.status !== 'ok' || !i.codemb || !ativas.has(i.codemb)) continue
    const resto = i.qtd_pedida - i.qtd_separada
    if (resto > 0) faltam.set(i.codemb, (faltam.get(i.codemb) ?? 0) + resto)
  }
  let melhor: number | null = null
  faltam.forEach((q, c) => { if (melhor === null || q > (faltam.get(melhor) ?? 0)) melhor = c })
  return melhor
}

// A lista muda pouco (beat a cada 30 min): guarda por 10 min; lista vazia ou erro nunca
// fica guardado (com a escolha obrigatória, lista vazia = ninguém abre volume)
const VALIDADE_MS = 10 * 60 * 1000
let cache: { quando: number; promessa: Promise<Embalagem[]> } | null = null

function buscar(forcar = false) {
  if (forcar || !cache || Date.now() - cache.quando > VALIDADE_MS) {
    const promessa = conferenciaApi.embalagens().then((l) => {
      if (!l.length) throw new Error('lista de embalagens vazia')
      return l
    })
    cache = { quando: Date.now(), promessa }
    promessa.catch(() => { if (cache?.promessa === promessa) cache = null })
  }
  return cache.promessa
}

export function useEmbalagens() {
  const [lista, setLista] = useState<Embalagem[]>([])
  const [erro, setErro] = useState(false)
  const [tentativa, setTentativa] = useState(0)
  useEffect(() => {
    let vivo = true
    setErro(false)
    buscar(tentativa > 0)
      .then((l) => { if (vivo) setLista(l) })
      .catch(() => { if (vivo) setErro(true) })
    return () => { vivo = false }
  }, [tentativa])
  return { embalagens: lista, erro, recarregar: () => setTentativa((t) => t + 1) }
}
