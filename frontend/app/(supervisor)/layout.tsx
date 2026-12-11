'use client'
import { useEffect, useState } from 'react'
import { useRouter, usePathname } from 'next/navigation'
import Link from 'next/link'
import { useAuthStore } from '@/stores/authStore'
import { destinoPorPerfil } from '@/lib/destino'
import { useExitGuard } from '@/lib/useExitGuard'
import { useCcePermissao } from '@/lib/useCcePermissao'
import { FullscreenOnFirstTap, FullscreenToggle } from '@/components/FullscreenLayer'
import { ThemeToggle } from '@/components/ThemeToggle'
import { Marca } from '@/components/Marca'
import { AjudaBotao } from '@/components/Ajuda'

// embarcador (2026-11-28): só vê Embarques (conferência de volumes no embarque) e, desde 2026-12-02, a Doca
const PERFIS_PERMITIDOS = ['supervisor_vendas', 'supervisor_patio', 'admin', 'embarcador']

// Páginas de gestão/relatórios — agrupadas num dropdown pra nav não estourar
const GESTAO_ITEMS: { href: string; label: string; soPatio?: boolean; soCce?: boolean }[] = [
  { href: '/supervisor/agora', label: 'Agora' },
  { href: '/supervisor/desempenho', label: 'Desempenho', soPatio: true },   // dos conferentes, por período (2026-12-03)
  { href: '/supervisor/previsao', label: 'Previsão', soPatio: true },   // tempo para conferir as sequências (2026-12-04)
  { href: '/supervisor/nao-conformes', label: 'Não conformes' },
  { href: '/supervisor/cancelados', label: 'Cancelados' },
  { href: '/supervisor/devolucoes', label: 'Devoluções' },   // só no Separa (2026-12-01)
  { href: '/supervisor/conferidos-fora', label: 'Conferidos fora', soPatio: true },   // só no Separa (2026-12-03)
  { href: '/supervisor/divergencias', label: 'Divergências' },
  { href: '/supervisor/fechamentos', label: 'Fechamentos', soPatio: true },
  { href: '/supervisor/etiquetas', label: 'Etiquetas' },
  { href: '/supervisor/cartas', label: 'Cartas de correção', soCce: true },   // quem pode: Configuracao.cce_perfis (Django Admin)
  { href: '/supervisor/erros', label: 'Erros de separação' },
  { href: '/supervisor/conferidos', label: 'Conferidos' },
  { href: '/supervisor/embarcados', label: 'Embarcados' },   // nota num embarque do Senior (2026-11-24)
  { href: '/supervisor/relatorio-geral', label: 'Relatório geral' },   // todos os documentos com a situação (2026-12-11)
]

export default function SupervisorLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const pathname = usePathname()
  const { token, user, hydrate, logout } = useAuthStore()
  const [ready, setReady] = useState(false)
  const [gestaoAberta, setGestaoAberta] = useState(false)
  const podeCce = useCcePermissao() === true

  // Fecha o dropdown ao navegar
  useEffect(() => { setGestaoAberta(false) }, [pathname])

  useExitGuard()

  useEffect(() => {
    hydrate()
    setReady(true)
  }, [])

  useEffect(() => {
    if (!ready) return
    if (!token) { router.replace('/login'); return }
    if (user && !PERFIS_PERMITIDOS.includes(user.perfil)) {
      router.replace('/login')
    }
  }, [ready, token, user])

  if (!ready || !token) return null

  const podeVendas = user?.perfil === 'supervisor_vendas' || user?.perfil === 'admin'
  const podePatio = user?.perfil === 'supervisor_patio' || user?.perfil === 'admin'
  const podeNaoConformes = podeVendas || podePatio
  const podeEmbarque = podePatio || user?.perfil === 'embarcador'

  return (
    <div className="min-h-screen bg-surface-bg text-ink flex flex-col">
      <FullscreenOnFirstTap />
      <header className="bg-surface-card border-b border-surface-border px-4 h-14 flex items-center justify-between sticky top-0 z-10 shadow-sm dark:shadow-none print:hidden">
        <div className="flex items-center gap-3">
          <Marca href={destinoPorPerfil(user?.perfil)} />
          <nav className="flex items-center gap-1 ml-2">
            {podeVendas && (
              <NavLink href="/supervisor/vendas" ativo={pathname?.startsWith('/supervisor/vendas')}>
                Vendas
              </NavLink>
            )}
            {podePatio && (
              <NavLink href="/supervisor/patio" ativo={pathname?.startsWith('/supervisor/patio')}>
                Pátio
              </NavLink>
            )}
            {podePatio && (
              <NavLink href="/supervisor/separadores" ativo={pathname?.startsWith('/supervisor/separadores')}>
                Separadores
              </NavLink>
            )}
            {podeEmbarque && (
              <NavLink href="/supervisor/embarques" ativo={pathname?.startsWith('/supervisor/embarques')}>
                Embarques
              </NavLink>
            )}
            {podeEmbarque && (
              <NavLink href="/supervisor/doca" ativo={pathname?.startsWith('/supervisor/doca')}>
                Doca
              </NavLink>
            )}
            {podeNaoConformes && (
              <div className="relative">
                <button
                  onClick={() => setGestaoAberta((v) => !v)}
                  className={`text-sm px-3 py-1.5 rounded-lg min-h-[40px] inline-flex items-center gap-1 transition-colors ${
                    GESTAO_ITEMS.some((i) => pathname?.startsWith(i.href))
                      ? 'bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900'
                      : 'text-ink-muted hover:bg-surface-elev hover:text-ink'
                  }`}
                >
                  Gestão
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className={`transition-transform ${gestaoAberta ? 'rotate-180' : ''}`}>
                    <polyline points="6 9 12 15 18 9" />
                  </svg>
                </button>

                {gestaoAberta && (
                  <>
                    <div className="fixed inset-0 z-20" onClick={() => setGestaoAberta(false)} />
                    <div className="absolute left-0 top-full mt-1 z-30 min-w-[200px] bg-surface-card border border-surface-border rounded-xl shadow-xl dark:shadow-black/40 py-1 overflow-hidden">
                      {GESTAO_ITEMS.filter((i) => (!i.soPatio || podePatio) && (!i.soCce || podeCce)).map((i) => {
                        const ativo = pathname?.startsWith(i.href)
                        return (
                          <Link
                            key={i.href}
                            href={i.href}
                            className={`block px-4 py-2.5 text-sm min-h-[44px] flex items-center transition-colors ${
                              ativo
                                ? 'bg-surface-elev text-ink font-semibold'
                                : 'text-ink-muted hover:bg-surface-elev hover:text-ink'
                            }`}
                          >
                            {i.label}
                          </Link>
                        )
                      })}
                    </div>
                  </>
                )}
              </div>
            )}
          </nav>
        </div>
        <div className="flex items-center gap-2">
          <AjudaBotao />
          <ThemeToggle />
          <FullscreenToggle />
          <span className="text-sm text-ink-muted">{user?.username}</span>
          <button
            onClick={() => { logout(); router.push('/login') }}
            className="text-sm text-ink-subtle hover:text-ink min-h-[44px] px-2 transition-colors"
          >
            Sair
          </button>
        </div>
      </header>
      <main className="flex-1 overflow-hidden">{children}</main>
    </div>
  )
}

function NavLink({ href, ativo, children }: { href: string; ativo?: boolean; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className={`text-sm px-3 py-1.5 rounded-lg min-h-[40px] inline-flex items-center transition-colors ${
        ativo
          ? 'bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900'
          : 'text-ink-muted hover:bg-surface-elev hover:text-ink'
      }`}
    >
      {children}
    </Link>
  )
}
