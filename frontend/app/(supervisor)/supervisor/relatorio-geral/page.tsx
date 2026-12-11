'use client'
import { useCallback, useEffect, useState } from 'react'
import { relatorioGeralApi, type RelatorioGeral } from '@/lib/api'
import { COR_STATUS } from '@/components/pedidos/OndeEsta'
import { rotuloSequencia } from '@/lib/sequencia'
import { useToast } from '@/components/Toast'

/**
 * Gestão → Relatório geral (2026-12-11, pedido do usuário).
 * Todos os documentos (pedidos e notas) com a situação de cada um, filtrável pela situação.
 * 100 por página — são dezenas de milhares de documentos. Regra em apps/pedidos/relatorio_geral.py.
 */

function fmt(iso: string | null) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function duracao(s: number | null) {
  if (s === null) return '—'
  if (s < 60) return `${s}s`
  const min = Math.floor(s / 60)
  if (min < 60) return `${min}min`
  const h = Math.floor(min / 60)
  if (h < 24) return `${h}h${String(min % 60).padStart(2, '0')}`
  return `${Math.floor(h / 24)}d ${h % 24}h`
}

export default function RelatorioGeralPage() {
  const [situacao, setSituacao] = useState('')
  const [pagina, setPagina] = useState(1)
  // Emitido de/até (data de emissão no Senior — a mesma da ordem da lista)
  const [de, setDe] = useState('')
  const [ate, setAte] = useState('')
  const [dados, setDados] = useState<RelatorioGeral | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [erro, setErro] = useState('')
  const [exportando, setExportando] = useState<'' | 'xlsx' | 'pdf'>('')
  const toast = useToast()

  const carregar = useCallback(async () => {
    setCarregando(true)
    setErro('')
    try {
      setDados(await relatorioGeralApi.listar(situacao, pagina, de, ate))
    } catch {
      setErro('Erro ao carregar o relatório')
    } finally {
      setCarregando(false)
    }
  }, [situacao, pagina, de, ate])

  useEffect(() => { carregar() }, [carregar])

  const escolher = (s: string) => { setSituacao(s); setPagina(1) }
  const mudarDe = (v: string) => { setDe(v); setPagina(1) }
  const mudarAte = (v: string) => { setAte(v); setPagina(1) }
  // Atalho "Hoje": o dia local, não o UTC do toISOString (à noite cairia em amanhã)
  const hoje = () => {
    const d = new Date()
    const dia = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    setDe(dia); setAte(dia); setPagina(1)
  }

  // Excel e PDF levam a situação escolhida inteira, não só a página da tela
  const exportar = async (formato: 'xlsx' | 'pdf') => {
    setExportando(formato)
    try {
      const { arquivo, nome } = await relatorioGeralApi.exportar(situacao, formato, de, ate)
      const url = URL.createObjectURL(arquivo)
      const a = document.createElement('a')
      a.href = url
      a.download = nome
      a.click()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
    } catch {
      toast.erro('Não foi possível gerar o arquivo', { detalhe: 'Tente de novo. Se repetir, avise a TI.' })
    } finally {
      setExportando('')
    }
  }
  const totalGeral = dados?.situacoes.reduce((t, s) => t + s.qtd, 0) ?? 0

  // No computador (lg) a tela ocupa a altura que sobra embaixo do menu (h-14): título, filtros e o nome das colunas
  // ficam parados e só a tabela rola (pedido do usuário, 11/12).
  return (
    <div className="p-4 pb-2 flex flex-col lg:h-[calc(100dvh-3.5rem)]">
      <div className="flex flex-wrap items-center justify-between gap-x-2 mb-3 shrink-0">
        <h1 className="text-2xl font-semibold text-ink">Relatório geral</h1>
        <div className="flex items-center gap-2 ml-auto">
          <button
            onClick={carregar}
            disabled={carregando}
            className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2 disabled:opacity-50"
          >
            {carregando ? 'Atualizando…' : 'Atualizar'}
          </button>
          {(['xlsx', 'pdf'] as const).map((f) => (
            <button
              key={f}
              onClick={() => exportar(f)}
              disabled={!!exportando || !dados?.total}
              title={`Baixar ${dados?.total.toLocaleString('pt-BR') ?? ''} documento(s) da situação escolhida`}
              className="px-4 h-11 rounded-lg border border-surface-border text-sm font-semibold text-ink hover:bg-surface-elev disabled:opacity-50"
            >
              {exportando === f ? 'Gerando…' : f === 'xlsx' ? 'Excel' : 'PDF'}
            </button>
          ))}
        </div>
      </div>

      {/* Período pela data de emissão no Senior; vale para a lista, as quantidades e o Excel/PDF */}
      <div className="flex flex-wrap items-end gap-2 mb-3 shrink-0">
        <label className="flex flex-col text-xs text-ink-muted">
          Emitido de
          <input
            type="date"
            value={de}
            max={ate || undefined}
            onChange={(e) => mudarDe(e.target.value)}
            className="mt-0.5 bg-surface-card border border-surface-border text-ink rounded-lg px-2 text-sm min-h-[44px]"
          />
        </label>
        <label className="flex flex-col text-xs text-ink-muted">
          até
          <input
            type="date"
            value={ate}
            min={de || undefined}
            onChange={(e) => mudarAte(e.target.value)}
            className="mt-0.5 bg-surface-card border border-surface-border text-ink rounded-lg px-2 text-sm min-h-[44px]"
          />
        </label>
        <button type="button" onClick={hoje} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2">
          Hoje
        </button>
        {(de || ate) && (
          <button type="button" onClick={() => { setDe(''); setAte(''); setPagina(1) }} className="text-sm text-ink-muted min-h-[44px] px-2">
            Limpar
          </button>
        )}
      </div>

      {/* Filtro por situação, com a quantidade de cada uma */}
      <div className="flex flex-wrap gap-2 mb-3 shrink-0">
        <Chip ativo={situacao === ''} onClick={() => escolher('')} rotulo="Todas" qtd={totalGeral} />
        {dados?.situacoes.map((s) => (
          <Chip
            key={s.valor}
            ativo={situacao === s.valor}
            onClick={() => escolher(s.valor)}
            rotulo={s.rotulo}
            qtd={s.qtd}
            cor={COR_STATUS[s.valor]}
          />
        ))}
      </div>

      {erro && <p className="text-red-500 mb-3 shrink-0">{erro}</p>}

      {dados && (
        <>
          <p className="text-sm text-ink-muted mb-2 shrink-0">
            <strong className="text-ink">{dados.total.toLocaleString('pt-BR')}</strong> documento(s)
            {dados.paginas > 1 && <> · página {dados.pagina} de {dados.paginas}</>}
            {' · '}emissão mais recente primeiro
          </p>

          {dados.documentos.length === 0 ? (
            <p className="text-ink-subtle text-sm py-6">Nenhum documento nesta situação{de || ate ? ' e neste período' : ''}.</p>
          ) : (
            <div className="lg:flex-1 lg:min-h-0 overflow-auto bg-surface-card border border-surface-border rounded-xl">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-ink-muted whitespace-nowrap [&>th]:sticky [&>th]:top-0 [&>th]:z-10 [&>th]:bg-surface-elev [&>th]:shadow-[inset_0_-1px_0_rgb(var(--surface-border))]">
                    <th className="px-3 py-2 font-semibold">Sequência</th>
                    <th className="px-3 py-2 font-semibold">Documento</th>
                    <th className="px-3 py-2 font-semibold">Pedido</th>
                    <th className="px-3 py-2 font-semibold">Cliente</th>
                    <th className="px-3 py-2 font-semibold">Conferido em</th>
                    <th className="px-3 py-2 font-semibold">Conferente</th>
                    <th className="px-3 py-2 font-semibold">Separador</th>
                    <th className="px-3 py-2 font-semibold text-right">Volumes</th>
                    <th className="px-3 py-2 font-semibold">Tipos de volume</th>
                    <th className="px-3 py-2 font-semibold">Embarcado em</th>
                    <th className="px-3 py-2 font-semibold">Situação</th>
                    <th className="px-3 py-2 font-semibold text-right">Tempo de conferência</th>
                  </tr>
                </thead>
                <tbody>
                  {dados.documentos.map((d) => (
                    <tr key={d.id} className="border-b border-surface-border last:border-b-0 align-top">
                      <td className="px-3 py-2 text-ink whitespace-nowrap">
                        {d.sequencia ? rotuloSequencia(d.sequencia) : '—'}
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        {d.documento ? (
                          <span className="font-bold text-ink">{d.documento}</span>
                        ) : (
                          <span className="text-ink-subtle">—</span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-ink whitespace-nowrap">
                        {d.pedidos.length ? d.pedidos.join(', ') : '—'}
                      </td>
                      <td className="px-3 py-2 text-ink min-w-[200px]">{d.cliente || '—'}</td>
                      <td className="px-3 py-2 text-ink whitespace-nowrap tabular-nums">{fmt(d.conferido_em)}</td>
                      <td className="px-3 py-2 text-ink whitespace-nowrap">{d.conferente ?? '—'}</td>
                      <td className="px-3 py-2 text-ink whitespace-nowrap">{d.separador ?? '—'}</td>
                      <td className="px-3 py-2 text-ink text-right tabular-nums">{d.volumes || '—'}</td>
                      <td className="px-3 py-2 text-ink">
                        {d.tipos_volumes.length
                          ? d.tipos_volumes.map((t) => `${t.qtd} ${t.tipo}`).join(' · ')
                          : '—'}
                      </td>
                      <td className="px-3 py-2 text-ink whitespace-nowrap tabular-nums">{fmt(d.embarcado_em)}</td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-semibold ${COR_STATUS[d.status] ?? 'bg-zinc-200 text-zinc-700'}`}>
                          {d.status_label}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-ink text-right whitespace-nowrap tabular-nums">{duracao(d.tempo_conferencia_s)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {dados.paginas > 1 && (
            <div className="flex items-center justify-center gap-3 mt-2 shrink-0">
              <button
                onClick={() => setPagina((p) => Math.max(1, p - 1))}
                disabled={carregando || dados.pagina <= 1}
                className="px-4 min-h-[44px] rounded-lg border border-surface-border text-sm text-ink disabled:opacity-40"
              >
                ← Anterior
              </button>
              <span className="text-sm text-ink-muted tabular-nums">{dados.pagina} / {dados.paginas}</span>
              <button
                onClick={() => setPagina((p) => Math.min(dados.paginas, p + 1))}
                disabled={carregando || dados.pagina >= dados.paginas}
                className="px-4 min-h-[44px] rounded-lg border border-surface-border text-sm text-ink disabled:opacity-40"
              >
                Próxima →
              </button>
            </div>
          )}
        </>
      )}
      {!dados && !erro && <p className="text-ink-muted">Carregando…</p>}
    </div>
  )
}

function Chip({ ativo, onClick, rotulo, qtd, cor }: { ativo: boolean; onClick: () => void; rotulo: string; qtd: number; cor?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`px-3 min-h-[40px] rounded-full text-sm whitespace-nowrap border transition-colors ${
        ativo
          ? 'bg-zinc-900 text-white border-zinc-900 dark:bg-zinc-100 dark:text-zinc-900 dark:border-zinc-100 font-semibold'
          : `border-surface-border hover:bg-surface-elev ${cor ? '' : 'text-ink-muted'}`
      }`}
    >
      {!ativo && cor && <span className={`inline-block w-2 h-2 rounded-full mr-1.5 align-middle ${cor.split(' ')[0]}`} />}
      {rotulo} <span className="tabular-nums opacity-70">{qtd.toLocaleString('pt-BR')}</span>
    </button>
  )
}
