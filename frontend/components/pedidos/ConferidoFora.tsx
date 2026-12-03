'use client'
import { useState } from 'react'
import { supervisorApi } from '@/lib/api'
import { useAuthStore } from '@/stores/authStore'
import { useDialog } from '@/components/Dialog'
import { useToast } from '@/components/Toast'

// Conferido fora do Separa (2026-12-03): o galpão conferiu a nota sem o Separa. A situação existe
// só no Separa; o documento sai de Vendas e do Pátio e conta como finalizado na sequência.
// Sup. Pátio e admin (regra no backend: apps/pedidos/conferido_fora.py).

export const PERFIS_CONFERIDO_FORA = ['supervisor_patio', 'admin']

export function usePodeConferidoFora(): boolean {
  const perfil = useAuthStore((s) => s.user?.perfil)
  return !!perfil && PERFIS_CONFERIDO_FORA.includes(perfil)
}

/** Pergunta e marca `ids` como conferidos fora. Devolve true quando marcou pelo menos um. */
export function useMarcarConferidoFora() {
  const dialog = useDialog()
  const toast = useToast()
  return async function marcar(ids: number[], motivo = ''): Promise<boolean> {
    if (!ids.length) return false
    const n = ids.length
    const ok = await dialog.confirm({
      title: n === 1 ? 'Marcar como conferido fora do Separa?' : `Marcar ${n} documentos como conferidos fora do Separa?`,
      message: (
        <>
          {n === 1 ? 'O documento sai' : 'Os documentos saem'} de Vendas e do Pátio e {n === 1 ? 'conta' : 'contam'} como
          finalizado na sequência. A etiqueta de volume não sai pelo Separa. Dá para desfazer em
          Gestão → Conferidos fora.
          {motivo.trim() && <><br /><br />Motivo: <strong>{motivo.trim()}</strong></>}
        </>
      ),
      confirmText: 'Marcar',
      variant: 'warning',
    })
    if (!ok) return false
    try {
      const r = await supervisorApi.marcarConferidoFora(ids, motivo.trim())
      if (r.marcados.length) {
        toast.ok(r.marcados.length === 1 ? 'Marcado como conferido fora' : `${r.marcados.length} marcados como conferidos fora`)
      }
      if (r.recusados.length) {
        toast.aviso(`${r.recusados.length} não ${r.recusados.length === 1 ? 'pôde' : 'puderam'} ser marcado${r.recusados.length === 1 ? '' : 's'}`, {
          detalhe: r.recusados.slice(0, 5).map((x) => x.erro).join(' · ') + (r.recusados.length > 5 ? ' …' : ''),
        })
      }
      return r.marcados.length > 0
    } catch (e: any) {
      toast.erro(e?.response?.data?.erro || 'Não deu para marcar')
      return false
    }
  }
}

/** Botão da barra inferior (fila do Pátio e tela da sequência). */
export function ConferidoForaBotao({ ids, onFeito }: { ids: number[]; onFeito: () => void }) {
  const pode = usePodeConferidoFora()
  const marcar = useMarcarConferidoFora()
  const [enviando, setEnviando] = useState(false)
  if (!pode) return null
  return (
    <button
      onClick={async () => {
        setEnviando(true)
        try {
          if (await marcar(ids)) onFeito()
        } finally {
          setEnviando(false)
        }
      }}
      disabled={enviando || !ids.length}
      className="text-sm text-slate-700 dark:text-slate-300 border border-surface-border rounded-lg px-3 py-2 min-h-[44px] hover:bg-surface-elev disabled:opacity-50"
    >
      Conferido fora do Separa
    </button>
  )
}
