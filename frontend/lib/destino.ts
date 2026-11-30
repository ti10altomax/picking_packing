import type { Perfil } from '@/stores/authStore'

export function destinoPorPerfil(perfil?: Perfil | string | null): string {
  switch (perfil) {
    case 'admin': return '/admin'
    case 'supervisor_vendas': return '/supervisor/vendas'
    case 'supervisor_patio': return '/supervisor/patio'
    case 'etiquetador': return '/etiquetador' // CONGELADO
    case 'conferente': return '/conferencia'
    case 'embarcador': return '/supervisor/embarques'   // 2026-11-28
    default: return '/login'
  }
}
