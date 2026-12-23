'use client'
import { forwardRef, useImperativeHandle, useRef, useState } from 'react'

/** Campo do código de verificação: seis quadrinhos, um dígito em cada (2026-12-23).
 *
 *  Por baixo é UM campo de texto só, invisível, estendido por cima dos seis quadrinhos — os
 *  quadrinhos só desenham o que ele tem. É isso que faz tudo funcionar igual no computador e
 *  no celular sem tratar tecla por tecla:
 *  - colar os 6 de uma vez (Ctrl+V, botão direito, segurar o dedo → Colar) preenche tudo,
 *    mesmo com espaço ou traço no meio ("123 456");
 *  - Backspace vai apagando de trás para frente;
 *  - o teclado do celular oferece o código copiado (`autoComplete="one-time-code"`);
 *  - leitor de tela enxerga um campo só, com nome.
 *  Com os 6 dígitos no lugar chama `onCompleto` (a janela envia sozinha).
 */

export const TAMANHO_CODIGO = 6

export type EstadoCodigo = 'normal' | 'enviando' | 'erro' | 'ok'
export type CodigoHandle = { focar: () => void }

type Props = {
  valor: string
  onChange: (valor: string) => void
  onCompleto?: (valor: string) => void
  estado?: EstadoCodigo
  /** muda a cada erro para o tremor repetir */
  tremor?: number
  rotulo?: string
}

const soDigitos = (texto: string) => texto.replace(/\D/g, '')

export const CodigoSeisDigitos = forwardRef<CodigoHandle, Props>(function CodigoSeisDigitos(
  { valor, onChange, onCompleto, estado = 'normal', tremor = 0, rotulo = 'Código de verificação de 6 dígitos' },
  ref,
) {
  const campo = useRef<HTMLInputElement>(null)
  const [focado, setFocado] = useState(false)
  const travado = estado === 'enviando' || estado === 'ok'

  useImperativeHandle(ref, () => ({ focar: () => campo.current?.focus() }), [])

  function aplicar(bruto: string) {
    const novo = soDigitos(bruto).slice(0, TAMANHO_CODIGO)
    if (novo === valor) return
    onChange(novo)
    if (novo.length === TAMANHO_CODIGO) onCompleto?.(novo)
  }

  // o cursor fica sempre no fim: digitar acrescenta, Backspace tira o último
  function cursorNoFim() {
    const el = campo.current
    if (!el) return
    const fim = el.value.length
    try { el.setSelectionRange(fim, fim) } catch { /* tipo de campo sem seleção */ }
  }

  const ativo = focado && !travado ? Math.min(valor.length, TAMANHO_CODIGO - 1) : -1

  return (
    <div className="relative">
      <div key={tremor} aria-hidden className={`flex items-center gap-1.5 sm:gap-2 ${tremor ? 'codigo-tremer' : ''}`}>
        {Array.from({ length: TAMANHO_CODIGO }, (_, i) => {
          const digito = valor[i] ?? ''
          const noFoco = i === ativo
          const cor =
            estado === 'erro' ? 'border-red-400/80 bg-red-500/10 text-red-100'
            : estado === 'ok' ? 'border-emerald-400/80 bg-emerald-500/15 text-emerald-100'
            : noFoco ? 'border-white/80 bg-white/[0.14] text-white ring-4 ring-white/15'
            : digito ? 'border-white/40 bg-white/10 text-white'
            : 'border-white/20 bg-white/5 text-white'
          return (
            <div key={i} className="contents">
              {i === TAMANHO_CODIGO / 2 && <span className="w-2 sm:w-3 h-0.5 rounded-full bg-white/30 shrink-0" />}
              <div
                className={`relative flex-1 min-w-0 h-14 sm:h-16 rounded-xl border flex items-center justify-center
                  font-mono text-2xl sm:text-3xl font-semibold tabular-nums transition-all duration-150 ${cor}
                  ${estado === 'enviando' ? 'opacity-60' : ''}`}
              >
                {digito
                  ? <span key={digito + i} className="codigo-digito">{digito}</span>
                  : noFoco && <span className="codigo-cursor w-0.5 h-7 rounded-full bg-white/90" />}
              </div>
            </div>
          )
        })}
      </div>

      <input
        ref={campo}
        type="text"
        inputMode="numeric"
        pattern="[0-9]*"
        autoComplete="one-time-code"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        aria-label={rotulo}
        aria-invalid={estado === 'erro'}
        // só leitura (e não desabilitado) enquanto confere: desabilitar tira o foco do campo,
        // e depois de um código errado a pessoa teria de clicar de novo para digitar
        readOnly={travado}
        value={valor}
        onChange={(e) => { if (!travado) aplicar(e.target.value) }}
        onPaste={(e) => {
          // por aqui e não pelo onChange: "123 456" colado não pode perder o último dígito
          e.preventDefault()
          if (travado) return
          const colado = soDigitos(e.clipboardData.getData('text'))
          if (!colado) return
          aplicar(colado.length >= TAMANHO_CODIGO ? colado : valor + colado)
        }}
        onFocus={() => { setFocado(true); cursorNoFim() }}
        onBlur={() => setFocado(false)}
        onSelect={cursorNoFim}
        onClick={cursorNoFim}
        // texto e cursor transparentes (e não opacity 0): o campo continua "de verdade" para o
        // menu Colar do celular e para o preenchimento automático; 16px evita o zoom do iOS
        className="codigo-campo absolute inset-0 w-full h-full bg-transparent text-transparent caret-transparent
          border-0 outline-none cursor-text text-[16px] selection:bg-transparent read-only:cursor-default"
      />
    </div>
  )
})
