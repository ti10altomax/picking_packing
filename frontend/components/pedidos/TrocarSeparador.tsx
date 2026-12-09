'use client'
// Trocar o separador de um documento Conferido (2026-12-09) — Sup. Pátio e admin, só web.
// O conferente só troca durante a conferência; aqui corrige depois. As sobras/faltas do
// documento (erros de separação) passam para o separador novo no servidor.
import { useEffect, useState } from 'react'
import { separadoresApi, supervisorApi, type SeparadorCadastro } from '@/lib/api'
import { useToast } from '@/components/Toast'

type Valor = number | 'nao_identificado'

export function TrocarSeparador({
  pedidoId, numero, atual, naoIdentificado, onTrocado,
}: {
  pedidoId: number
  numero: string
  atual: number | null
  naoIdentificado: boolean
  onTrocado: (r: { separado_por: number | null; separado_por_nome: string; separador_nao_identificado: boolean }) => void
}) {
  const [aberto, setAberto] = useState(false)
  return (
    <>
      <button
        type="button"
        onClick={() => setAberto(true)}
        title="O separador apontado está errado? Troque aqui; as sobras e faltas do documento vão junto"
        className="mt-3 ml-2 inline-flex items-center gap-1.5 text-xs font-semibold text-ink border border-surface-border rounded-lg px-3 min-h-[36px] bg-surface-card hover:bg-surface-elev transition-colors"
      >
        Trocar separador
      </button>
      {aberto && (
        <ModalTrocar
          pedidoId={pedidoId}
          numero={numero}
          atual={naoIdentificado ? 'nao_identificado' : atual}
          onFechar={() => setAberto(false)}
          onTrocado={(r) => { setAberto(false); onTrocado(r) }}
        />
      )}
    </>
  )
}

function ModalTrocar({
  pedidoId, numero, atual, onFechar, onTrocado,
}: {
  pedidoId: number
  numero: string
  atual: Valor | null
  onFechar: () => void
  onTrocado: (r: { separado_por: number | null; separado_por_nome: string; separador_nao_identificado: boolean }) => void
}) {
  const toast = useToast()
  const [separadores, setSeparadores] = useState<SeparadorCadastro[] | null>(null)
  const [erroLista, setErroLista] = useState(false)
  const [busca, setBusca] = useState('')
  const [valor, setValor] = useState<Valor | null>(atual)
  const [salvando, setSalvando] = useState(false)

  useEffect(() => {
    separadoresApi.listar({ ativos: '1' })
      .then((l) => setSeparadores(l.filter((s) => s.ativo)))
      .catch(() => setErroLista(true))
  }, [])

  const termo = busca.trim().toLowerCase()
  const visiveis = (separadores ?? []).filter((s) =>
    !termo || s.nome.toLowerCase().includes(termo) || (s.apelido || '').toLowerCase().includes(termo))

  async function salvar() {
    if (valor === null || valor === atual) return
    setSalvando(true)
    try {
      const r = await supervisorApi.trocarSeparadorConferido(
        pedidoId, valor === 'nao_identificado' ? { nao_identificado: true } : { separado_por: valor },
      )
      toast.ok(`Separador de ${numero}: ${r.separado_por_nome}`, {
        detalhe: r.erros_separacao_movidos
          ? `${r.erros_separacao_movidos} erro(s) de separação passaram para o separador novo.`
          : undefined,
      })
      onTrocado(r)
    } catch (e: unknown) {
      const msg = (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro
      toast.erro('Não deu para trocar o separador', { detalhe: msg })
      setSalvando(false)
    }
  }

  const opcao = (v: Valor, rotulo: string, sub?: string) => {
    const marcado = valor === v
    return (
      <button
        key={String(v)}
        type="button"
        onClick={() => setValor(v)}
        className={`w-full text-left px-3 min-h-[44px] rounded-lg border text-sm transition-colors ${
          marcado
            ? 'border-emerald-600 bg-emerald-50 dark:bg-emerald-500/15 font-semibold'
            : 'border-surface-border hover:bg-surface-elev'
        }`}
      >
        {rotulo}
        {sub && <span className="text-xs text-ink-subtle"> · {sub}</span>}
        {v === atual && <span className="text-xs text-ink-subtle"> · atual</span>}
      </button>
    )
  }

  return (
    <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onFechar} />
      <div className="relative bg-surface-card text-ink rounded-t-2xl sm:rounded-2xl w-full max-w-md p-6 pb-8 border border-surface-border shadow-2xl max-h-[90vh] flex flex-col">
        <h2 className="font-bold text-lg">Quem separou {numero}?</h2>
        <p className="text-sm text-ink-muted mb-3">As sobras e faltas registradas neste documento passam para o separador escolhido.</p>
        <input
          type="text"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Procurar pelo nome"
          className="mb-3 bg-surface-card border border-surface-border text-ink placeholder:text-ink-subtle rounded-lg px-3 py-2 text-sm min-h-[44px] focus:outline-none focus:ring-2 focus:ring-zinc-900 dark:focus:ring-zinc-300"
        />
        <div className="overflow-y-auto -mx-1 px-1 space-y-1.5 mb-4">
          {erroLista ? (
            <p className="text-sm text-red-600 dark:text-red-400">Não deu para carregar os separadores.</p>
          ) : separadores === null ? (
            <p className="text-sm text-ink-subtle">Carregando…</p>
          ) : (
            <>
              {visiveis.map((s) => opcao(s.id, s.apelido || s.nome, s.apelido ? s.nome : undefined))}
              {visiveis.length === 0 && <p className="text-sm text-ink-subtle">Nenhum separador ativo com esse nome.</p>}
              {opcao('nao_identificado', 'Não identificado')}
            </>
          )}
        </div>
        <div className="flex gap-3">
          <button
            type="button"
            onClick={onFechar}
            className="flex-1 h-12 bg-surface-elev text-ink rounded-xl font-medium hover:bg-surface-border transition-colors"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={salvar}
            disabled={valor === null || valor === atual || salvando}
            className="flex-1 h-12 bg-zinc-900 hover:bg-zinc-800 dark:bg-zinc-100 dark:hover:bg-zinc-300 text-white dark:text-zinc-900 rounded-xl font-bold transition-colors disabled:opacity-40"
          >
            {salvando ? 'Salvando…' : 'Salvar'}
          </button>
        </div>
      </div>
    </div>
  )
}
