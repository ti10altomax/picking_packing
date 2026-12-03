'use client'
import { useState } from 'react'
import { supervisorApi } from '@/lib/api'
import { useDialog } from '@/components/Dialog'
import { useToast } from '@/components/Toast'
import { usePodeConferidoFora } from '@/components/pedidos/ConferidoFora'

// Devolver para Vendas pelo Pátio (2026-12-03): documento Selecionado (na fila ou na sequência)
// ou Atribuído sem volume volta a Pendente — sai do Pátio, perde seleção, sequência e conferente.
// Sup. Pátio e admin (mesmos perfis do Conferido fora; regra em apps/pedidos/devolver_vendas.py).

/** Botão da barra de baixo (fila do Pátio e tela da sequência). */
export function DevolverVendasBotao({ ids, onFeito }: { ids: number[]; onFeito: () => void }) {
  const pode = usePodeConferidoFora()
  const dialog = useDialog()
  const toast = useToast()
  const [enviando, setEnviando] = useState(false)
  if (!pode) return null

  async function devolver() {
    const n = ids.length
    if (!n) return
    const ok = await dialog.confirm({
      title: n === 1 ? 'Devolver para Vendas?' : `Devolver ${n} documentos para Vendas?`,
      message: `${n === 1 ? 'O documento volta' : 'Os documentos voltam'} a Pendente na tela de Vendas: ${n === 1 ? 'sai' : 'saem'} do Pátio e da sequência e ${n === 1 ? 'perde' : 'perdem'} o conferente. Para entrar de novo, o Sup. Vendas precisa enviar outra vez. Só vale para o que ainda não tem volume aberto.`,
      confirmText: 'Devolver',
      variant: 'warning',
    })
    if (!ok) return
    setEnviando(true)
    try {
      const r = await supervisorApi.devolverParaVendas(ids)
      if (r.devolvidos.length) {
        toast.ok(r.devolvidos.length === 1 ? 'Devolvido para Vendas' : `${r.devolvidos.length} devolvidos para Vendas`)
      }
      if (r.recusados.length) {
        toast.aviso(`${r.recusados.length} não ${r.recusados.length === 1 ? 'pôde' : 'puderam'} ser devolvido${r.recusados.length === 1 ? '' : 's'}`, {
          detalhe: r.recusados.slice(0, 5).map((x) => x.erro).join(' · ') + (r.recusados.length > 5 ? ' …' : ''),
        })
      }
      if (r.devolvidos.length) onFeito()
    } catch (e: any) {
      toast.erro(e?.response?.data?.erro || 'Não deu para devolver')
    } finally {
      setEnviando(false)
    }
  }

  return (
    <button
      onClick={devolver}
      disabled={enviando || !ids.length}
      className="text-sm text-ink border border-surface-border rounded-lg px-3 py-2 min-h-[44px] hover:bg-surface-elev disabled:opacity-50"
    >
      Devolver para Vendas
    </button>
  )
}
