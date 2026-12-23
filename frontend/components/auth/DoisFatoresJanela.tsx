'use client'
import { useEffect, useRef, useState } from 'react'
import QRCode from 'qrcode'
import { authApi, type DesafioDoisFatores, type TokensLogin } from '@/lib/api'
import { CodigoSeisDigitos, TAMANHO_CODIGO, type CodigoHandle, type EstadoCodigo } from './CodigoSeisDigitos'

/** Janela da segunda etapa do login (2026-12-23): o código de 6 dígitos do aplicativo
 *  autenticador. Abre por cima da tela de entrada depois que usuário e senha conferem, só para
 *  admin e supervisores e só com os dois fatores ligados (Django Admin → Configurações).
 *
 *  Duas caras: `verificar` (quem já cadastrou o aplicativo: só o código) e `cadastrar`
 *  (primeiro acesso: QR Code para ler no aplicativo + o primeiro código, que confirma).
 *  Quem decide se o código vale é o servidor — esta janela só coleta e mostra a resposta.
 */

type Props = {
  desafio: DesafioDoisFatores
  /** código aceito: os tokens de sempre */
  onEntrar: (tokens: TokensLogin) => void
  /** fechar e voltar para usuário e senha; `mensagem` quando foi o servidor que mandou voltar */
  onVoltar: (mensagem?: string) => void
}

type RespostaErro = { response?: { status?: number; data?: { erro?: string; codigo?: string; tentativas_restantes?: number } } }

export function DoisFatoresJanela({ desafio, onEntrar, onVoltar }: Props) {
  const cadastro = desafio.dois_fatores === 'cadastrar'
  const [valor, setValor] = useState('')
  const [estado, setEstado] = useState<EstadoCodigo>('normal')
  const [erro, setErro] = useState('')
  const [tremor, setTremor] = useState(0)
  const campo = useRef<CodigoHandle>(null)
  const enviando = useRef(false)   // guarda na hora: o estado do React chega um instante depois

  useEffect(() => { campo.current?.focar() }, [])
  // código recusado: o campo volta vazio e já com o foco, pronto para digitar de novo
  useEffect(() => { if (estado === 'erro') campo.current?.focar() }, [estado, tremor])

  useEffect(() => {
    const tecla = (e: KeyboardEvent) => { if (e.key === 'Escape' && !enviando.current) onVoltar() }
    window.addEventListener('keydown', tecla)
    return () => window.removeEventListener('keydown', tecla)
  }, [onVoltar])

  async function enviar(codigo: string) {
    if (enviando.current || codigo.length !== TAMANHO_CODIGO) return
    enviando.current = true
    setErro('')
    setEstado('enviando')
    try {
      const tokens = await authApi.verificarCodigo(desafio.desafio, codigo)
      setEstado('ok')
      // um instante de verde antes de trocar de tela — a pessoa vê que deu certo
      window.setTimeout(() => onEntrar(tokens), 450)
      return
    } catch (e) {
      const resposta = (e as RespostaErro).response
      const dados = resposta?.data
      if (!resposta) {
        // sem rede: o código continua valendo por alguns segundos, fica no lugar para tentar de novo
        setErro('Sem resposta do servidor. Confira a rede e toque em Confirmar.')
        setEstado('erro')
      } else if (dados?.codigo === 'desafio_vencido' || dados?.codigo === 'bloqueado') {
        onVoltar(dados.erro)
        return
      } else {
        const restam = dados?.tentativas_restantes
        setErro(
          (dados?.erro ?? 'Não foi possível conferir o código. Tente de novo.') +
          (restam !== undefined && restam <= 2 ? ` ${restam === 1 ? 'Resta 1 tentativa.' : `Restam ${restam} tentativas.`}` : ''),
        )
        setValor('')
        setTremor((t) => t + 1)
        setEstado('erro')
      }
    } finally {
      enviando.current = false
    }
  }

  function mudar(novo: string) {
    setValor(novo)
    if (estado === 'erro') { setEstado('normal'); if (novo) setErro('') }
  }

  const ocupado = estado === 'enviando' || estado === 'ok'

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/65 backdrop-blur-sm janela-fundo"
      role="dialog"
      aria-modal="true"
      aria-labelledby="dois-fatores-titulo"
    >
      {/* no computador o cadastro abre em duas colunas (QR à esquerda) para caber sem rolar;
          no celular fica uma coluna só e rola dentro da janela */}
      <div className={`janela-entrada janela-rolagem relative w-full max-h-full overflow-y-auto rounded-3xl border border-white/15 bg-zinc-900/85 backdrop-blur-xl shadow-2xl shadow-black/60 text-white ${cadastro ? 'max-w-sm md:max-w-[46rem]' : 'max-w-sm'}`}>
        {/* brilho no alto, só enfeite */}
        <div aria-hidden className="pointer-events-none absolute -top-24 left-1/2 -translate-x-1/2 w-72 h-48 rounded-full bg-sky-400/20 blur-3xl" />

        <form
          className="relative p-6 sm:p-7"
          onSubmit={(e) => { e.preventDefault(); enviar(valor) }}
        >
          <div className="flex flex-col items-center text-center">
            <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-sky-400/30 to-violet-500/30 ring-1 ring-white/25 flex items-center justify-center shadow-lg shadow-sky-500/10">
              <Escudo ok={estado === 'ok'} />
            </div>
            <h2 id="dois-fatores-titulo" className="mt-4 text-xl font-semibold tracking-tight">
              {cadastro ? 'Proteja a sua conta' : 'Verificação em duas etapas'}
            </h2>
            <p className="mt-1.5 text-sm text-white/65 leading-relaxed max-w-md">
              {cadastro
                ? <>A partir de agora, <strong className="text-white/90 font-medium">{desafio.usuario}</strong> entra com a senha e com um código do celular. Só precisa cadastrar uma vez.</>
                : 'Abra o aplicativo autenticador no celular e digite o código de 6 dígitos do Separa.'}
            </p>
          </div>

          <div className={cadastro ? 'mt-5 md:mt-6 md:grid md:grid-cols-[15rem_1fr] md:gap-x-8 md:items-start' : ''}>
            {cadastro && (
              <>
                <div className="space-y-3 text-sm text-white/80 md:col-start-2 md:row-start-1">
                  <p><Numero n={1} /> No celular, instale um aplicativo autenticador: <span className="text-white">Google Authenticator</span> ou <span className="text-white">Microsoft Authenticator</span>.</p>
                  <p><Numero n={2} /> No aplicativo, toque em <span className="text-white">+</span> e leia este QR Code.</p>
                </div>
                <div className="mt-3 md:mt-0 md:col-start-1 md:row-start-1 md:row-span-2">
                  <QrDoCadastro uri={desafio.uri ?? ''} segredo={desafio.segredo ?? ''} />
                </div>
              </>
            )}

            <div className={cadastro ? 'mt-5 md:mt-4 md:col-start-2 md:row-start-2' : 'mt-6'}>
              {cadastro && (
                <p className="mb-2.5 text-sm text-white/80">
                  <Numero n={3} /> Digite o código de 6 dígitos que o aplicativo mostra:
                </p>
              )}
              <CodigoSeisDigitos
                ref={campo}
                valor={valor}
                onChange={mudar}
                onCompleto={enviar}
                estado={estado}
                tremor={tremor}
              />

              <div className="mt-3 min-h-[2.75rem]" aria-live="polite">
                {erro ? (
                  <p className="text-red-200 text-sm bg-red-500/20 border border-red-400/40 rounded-lg px-3 py-2">{erro}</p>
                ) : estado === 'enviando' ? (
                  <p className="text-sm text-white/60 text-center pt-2">Conferindo o código…</p>
                ) : estado === 'ok' ? (
                  <p className="text-sm text-emerald-300 text-center pt-2">{cadastro ? 'Aplicativo cadastrado. Entrando…' : 'Código certo. Entrando…'}</p>
                ) : (
                  <p className="text-xs text-white/45 text-center pt-2">O código muda a cada 30 segundos. Pode colar os 6 dígitos de uma vez.</p>
                )}
              </div>

              <button
                type="submit"
                disabled={ocupado || valor.length !== TAMANHO_CODIGO}
                className="mt-2 w-full h-12 bg-white hover:bg-white/90 text-black rounded-xl font-semibold text-base disabled:opacity-40 active:scale-[0.98] transition-all shadow-lg shadow-black/30"
              >
                {estado === 'enviando' ? 'Conferindo…' : 'Confirmar'}
              </button>
              <button
                type="button"
                disabled={ocupado}
                onClick={() => onVoltar()}
                className="mt-2 w-full h-11 rounded-xl text-sm text-white/60 hover:text-white hover:bg-white/5 disabled:opacity-40 transition-colors"
              >
                ← Voltar para usuário e senha
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  )
}

function Numero({ n }: { n: number }) {
  return (
    <span className="inline-flex items-center justify-center w-5 h-5 mr-1.5 rounded-full bg-white/15 text-[11px] font-semibold text-white align-[1px]">
      {n}
    </span>
  )
}

/** Primeiro acesso: o QR Code e a chave para digitar à mão no aplicativo. */
function QrDoCadastro({ uri, segredo }: { uri: string; segredo: string }) {
  const [qr, setQr] = useState('')
  const [copiado, setCopiado] = useState(false)

  useEffect(() => {
    let vivo = true
    QRCode.toDataURL(uri, { errorCorrectionLevel: 'M', margin: 1, width: 416 })
      .then((url) => { if (vivo) setQr(url) })
      .catch(() => { if (vivo) setQr('') })
    return () => { vivo = false }
  }, [uri])

  const emGrupos = segredo.replace(/(.{4})/g, '$1 ').trim()

  async function copiar() {
    try {
      await navigator.clipboard.writeText(segredo)
      setCopiado(true)
      window.setTimeout(() => setCopiado(false), 2000)
    } catch { /* sem permissão de área de transferência: a chave está na tela para digitar */ }
  }

  return (
    <div className="flex flex-col items-center gap-3">
      <div className="w-44 h-44 md:w-56 md:h-56 rounded-2xl bg-white p-2 shadow-lg shadow-black/40 flex items-center justify-center">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {qr ? <img src={qr} alt="QR Code para cadastrar o Separa no aplicativo autenticador" className="w-full h-full" />
            : <span className="text-xs text-zinc-500">Gerando…</span>}
      </div>
      <div className="w-full rounded-xl border border-white/15 bg-white/5 px-3 py-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-white/55">Não deu para ler? Digite esta chave:</span>
          <button type="button" onClick={copiar} className="shrink-0 text-xs text-sky-300 hover:text-sky-200 px-1.5 py-0.5 rounded">
            {copiado ? 'Copiada ✓' : 'Copiar'}
          </button>
        </div>
        <p className="mt-1 font-mono text-[13px] tracking-wide text-white break-words select-all">{emGrupos}</p>
      </div>
    </div>
  )
}

function Escudo({ ok }: { ok: boolean }) {
  return (
    <svg viewBox="0 0 24 24" className={`w-7 h-7 transition-colors duration-300 ${ok ? 'text-emerald-300' : 'text-white'}`} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M12 3l7 3v5.5c0 4.4-2.9 8-7 9.5-4.1-1.5-7-5.1-7-9.5V6l7-3z" />
      {ok
        ? <path d="M8.8 12.2l2.3 2.3 4.2-4.6" />
        : <><rect x="9.2" y="11" width="5.6" height="4.4" rx="1" /><path d="M10.4 11V9.8a1.6 1.6 0 013.2 0V11" /></>}
    </svg>
  )
}
