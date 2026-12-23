'use client'
import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { authApi, type DesafioDoisFatores, type TokensLogin } from '@/lib/api'
import { DoisFatoresJanela } from '@/components/auth/DoisFatoresJanela'
import { useAuthStore } from '@/stores/authStore'
import { destinoPorPerfil } from '@/lib/destino'

function parseJwt(token: string) {
  const base64 = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
  const json = decodeURIComponent(
    atob(base64).split('').map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2)).join('')
  )
  return JSON.parse(json)
}

export default function LoginPage() {
  const router = useRouter()
  const setAuth = useAuthStore((s) => s.setAuth)
  const hydrate = useAuthStore((s) => s.hydrate)
  const [form, setForm] = useState({ username: '', password: '' })
  const [erro, setErro] = useState('')
  const [loading, setLoading] = useState(false)
  const [verificandoSessao, setVerificandoSessao] = useState(true)
  // segunda etapa (2026-12-23): senha certa de admin/supervisor com os dois fatores ligados
  const [desafio, setDesafio] = useState<DesafioDoisFatores | null>(null)
  const [senhaVisivel, setSenhaVisivel] = useState(false)
  const [capsLock, setCapsLock] = useState(false)

  // Se já tem sessão válida, redireciona pro perfil sem mostrar o form
  useEffect(() => {
    hydrate()
    const token = typeof window !== 'undefined' ? localStorage.getItem('access_token') : null
    const raw = typeof window !== 'undefined' ? localStorage.getItem('user') : null
    if (token && raw) {
      try {
        const user = JSON.parse(raw)
        router.replace(destinoPorPerfil(user.perfil))
        return
      } catch { /* segue pro form */ }
    }
    setVerificandoSessao(false)
  }, [hydrate, router])

  if (verificandoSessao) return null

  function entrar(tokens: TokensLogin) {
    const payload = parseJwt(tokens.access)
    setAuth(tokens.access, tokens.refresh, {
      id: payload.user_id,
      username: payload.username ?? form.username,
      perfil: payload.perfil ?? 'conferente',
    })
    router.push(destinoPorPerfil(payload.perfil))
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setErro('')
    setLoading(true)
    try {
      const data = await authApi.login(form.username, form.password)
      if ('dois_fatores' in data) {
        setDesafio(data)   // falta o código: abre a janela; os tokens só vêm depois dele
      } else {
        entrar(data)
      }
    } catch (e) {
      const resposta = (e as { response?: { status?: number; data?: { detail?: string } } }).response
      if (!resposta) setErro('Sem resposta do servidor. Confira a rede e tente de novo.')
      else if (resposta.status === 401) setErro('Usuário ou senha incorretos.')
      else setErro(resposta.data?.detail ?? 'Não foi possível entrar. Tente de novo.')
    } finally {
      setLoading(false)
    }
  }

  const campo =
    'input-glass w-full h-12 pl-11 bg-white/5 border border-white/15 rounded-xl text-base text-white ' +
    'placeholder:text-white/35 focus:outline-none focus:ring-4 focus:ring-white/10 focus:bg-white/10 ' +
    'focus:border-white/50 transition-all'

  return (
    <main className="relative min-h-screen overflow-hidden bg-black text-white flex flex-col lg:flex-row">
      {/* fundo: dois brilhos suaves e uma vinheta — só enfeite */}
      <div aria-hidden className="pointer-events-none absolute -top-40 -left-32 w-[36rem] h-[36rem] rounded-full bg-sky-500/15 blur-3xl" />
      <div aria-hidden className="pointer-events-none absolute -bottom-48 right-[-8rem] w-[40rem] h-[40rem] rounded-full bg-violet-600/15 blur-3xl" />
      <div aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_55%,rgba(0,0,0,0.55)_100%)]" />

      {/* A marca fica ao lado (em cima, no celular) e não mais atrás do formulário: até 23/12 o
          cartão era de vidro sobre o "SEPARAMAX" gigante e as letras borradas apareciam atrás dos campos. */}
      <section className="relative flex items-center justify-center px-6 pt-8 pb-4 lg:flex-1 lg:p-16">
        <div className="login-marca w-full max-w-3xl text-center select-none">
          <div aria-hidden className="mx-auto h-px w-full max-w-[18rem] sm:max-w-md lg:max-w-none bg-gradient-to-r from-transparent via-white/80 to-transparent" />
          <h1 className="font-marca font-normal leading-none tracking-[0.16em] pl-[0.16em] py-4 lg:py-7 text-[2.1rem] sm:text-5xl lg:text-6xl xl:text-7xl 2xl:text-8xl">
            SEPARAMAX
          </h1>
          <div aria-hidden className="mx-auto h-px w-full max-w-[18rem] sm:max-w-md lg:max-w-none bg-gradient-to-r from-transparent via-white/80 to-transparent" />
          <p className="hidden sm:block mt-4 lg:mt-6 text-[11px] sm:text-xs tracking-[0.32em] pl-[0.32em] uppercase text-white/50">
            Altomax · Sistema de separação
          </p>
        </div>
      </section>

      <section className="relative flex flex-1 items-start justify-center px-4 pt-4 pb-6 lg:flex-none lg:w-[32rem] xl:w-[36rem] lg:items-center lg:p-12 lg:border-l lg:border-white/10 lg:bg-white/[0.025]">
        <div className="janela-entrada w-full max-w-sm rounded-3xl border border-white/15 bg-zinc-900/70 backdrop-blur-xl shadow-2xl shadow-black/60 p-7 sm:p-8">
          {/* logo da Altomax no alto do formulário, como na tela antiga (lá era o SVG em fundo preto;
              aqui é texto na fonte da marca, com as mesmas duas linhas) */}
          <div className="mb-5 sm:mb-6 text-center select-none" aria-label="Altomax">
            <div aria-hidden className="mx-auto h-px w-44 bg-gradient-to-r from-transparent via-white/70 to-transparent" />
            <div aria-hidden className="font-marca text-[1.7rem] leading-none tracking-[0.22em] pl-[0.22em] py-3">
              ALTOMAX
            </div>
            <div aria-hidden className="mx-auto h-px w-44 bg-gradient-to-r from-transparent via-white/70 to-transparent" />
          </div>

          <h2 className="sr-only">Entrar</h2>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="login-usuario" className="block text-sm font-medium text-white/80 mb-1.5">Usuário</label>
              <div className="relative">
                <IconeUsuario />
                <input
                  id="login-usuario"
                  type="text"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoFocus
                  required
                  className={campo + ' pr-4'}
                  value={form.username}
                  onChange={(e) => setForm({ ...form, username: e.target.value })}
                />
              </div>
            </div>
            <div>
              <label htmlFor="login-senha" className="block text-sm font-medium text-white/80 mb-1.5">Senha</label>
              <div className="relative">
                <IconeCadeado />
                <input
                  id="login-senha"
                  type={senhaVisivel ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  className={campo + ' pr-12'}
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  onKeyUp={(e) => setCapsLock(e.getModifierState('CapsLock'))}
                  onBlur={() => setCapsLock(false)}
                />
                <button
                  type="button"
                  onClick={() => setSenhaVisivel((v) => !v)}
                  aria-label={senhaVisivel ? 'Esconder a senha' : 'Mostrar a senha'}
                  aria-pressed={senhaVisivel}
                  className="absolute right-1 top-1 h-10 w-10 rounded-lg flex items-center justify-center text-white/50 hover:text-white hover:bg-white/10 transition-colors"
                >
                  <IconeOlho aberto={!senhaVisivel} />
                </button>
              </div>
              {capsLock && <p className="mt-1.5 text-xs text-amber-200">A tecla Caps Lock está ligada.</p>}
            </div>

            {erro && (
              <p role="alert" className="text-red-200 text-sm bg-red-500/20 border border-red-400/40 rounded-lg px-3 py-2">
                {erro}
              </p>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full h-12 bg-white hover:bg-white/90 text-black rounded-xl font-semibold text-base disabled:opacity-60 active:scale-[0.98] transition-all shadow-lg shadow-black/30 flex items-center justify-center gap-2"
            >
              {loading && <span aria-hidden className="w-4 h-4 rounded-full border-2 border-black/25 border-t-black animate-spin" />}
              {loading ? 'Entrando…' : 'Entrar'}
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-white/40">
            Uso interno ·{' '}
            <a href="/ajuda#login" className="text-white/60 underline underline-offset-2 hover:text-white">Como entrar</a>
          </p>
        </div>
      </section>

      {desafio && (
        <DoisFatoresJanela
          desafio={desafio}
          onEntrar={entrar}
          onVoltar={(mensagem) => {
            setDesafio(null)
            setForm((f) => ({ ...f, password: '' }))
            setErro(mensagem ?? '')
          }}
        />
      )}
    </main>
  )
}

const tracoIcone = 'pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 w-[18px] h-[18px] text-white/45'

function IconeUsuario() {
  return (
    <svg viewBox="0 0 24 24" className={tracoIcone} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <circle cx="12" cy="8" r="3.6" />
      <path d="M4.5 20c.8-3.6 3.8-5.6 7.5-5.6s6.700 2 7.500 5.600" />
    </svg>
  )
}

function IconeCadeado() {
  return (
    <svg viewBox="0 0 24 24" className={tracoIcone} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <rect x="5" y="10.500" width="14" height="9.500" rx="2.200" />
      <path d="M8.300 10.500V8a3.700 3.700 0 017.400 0v2.500" />
    </svg>
  )
}

function IconeOlho({ aberto }: { aberto: boolean }) {
  return (
    <svg viewBox="0 0 24 24" className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z" />
      <circle cx="12" cy="12" r="2.800" />
      {!aberto && <path d="M4 4l16 16" />}
    </svg>
  )
}
