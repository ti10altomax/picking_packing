'use client'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import dynamic from 'next/dynamic'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { docaApi, type DocaDetalhe, type DocaNota, type Veiculo } from '@/lib/api'
import { useToast } from '@/components/Toast'
import { useDialog } from '@/components/Dialog'
import { useThemeStore } from '@/stores/themeStore'
import { Ocupacao, m3 } from '@/components/doca/Ocupacao'
import { arrumar, LIMITE_PONTOS_EXTREMOS, TAMANHOS_CAMINHAO, type Caixa } from '@/lib/arrumacao'
import type { InfoCaixa } from '@/components/doca/Bau3D'

// cor de cada nota no 3D (a mesma nota, a mesma cor); o que está na separação fica cinza
const CORES_NOTA = ['#2563eb', '#d97706', '#059669', '#db2777', '#7c3aed', '#0891b2', '#ca8a04', '#dc2626', '#4f46e5', '#16a34a', '#ea580c', '#0d9488']

/**
 * Doca de uma transportadora (2026-12-02): o caminhão (placa + medidas do baú, informadas na hora
 * e lembradas pela placa), o gráfico de ocupação, o baú em 3D e as notas com as caixas que já
 * chegaram e as que faltam trazer da separação.
 */

// three.js só nesta tela e só no navegador — não pesa nas outras páginas
const Bau3D = dynamic(() => import('@/components/doca/Bau3D'), {
  ssr: false,
  loading: () => <div className="h-[420px] rounded-xl border border-surface-border grid place-items-center text-sm text-ink-muted">Montando o 3D…</div>,
})

function rotuloNota(n: { tipo: string; numero_externo: string; nf_numero?: string }) {
  return n.tipo === 'nota_fiscal' ? `NF ${n.numero_externo}` : `Pedido ${n.numero_externo}${n.nf_numero ? ` · NF ${n.nf_numero}` : ''}`
}

function hora(iso: string | null) {
  return iso ? new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : ''
}

const INPUT = 'h-10 px-3 rounded-lg border border-surface-border bg-surface-card text-sm text-ink outline-none focus:border-blue-500'

export default function DocaTransportadoraPage() {
  const { codtra: param } = useParams<{ codtra: string }>()
  const codtra = decodeURIComponent(param)
  const toast = useToast()
  const dialog = useDialog()
  const escuro = useThemeStore((s) => s.resolved) === 'dark'
  const [dados, setDados] = useState<DocaDetalhe | null>(null)
  const [aberta, setAberta] = useState<number | null>(null)
  const [ver3d, setVer3d] = useState(false)

  const carregar = useCallback(async () => {
    try {
      setDados(await docaApi.transportadora(codtra))
    } catch {
      toast.erro('Não deu para carregar a transportadora')
    }
  }, [codtra, toast])

  useEffect(() => {
    carregar()
    const t = setInterval(() => { if (document.visibilityState === 'visible') carregar() }, 30_000)
    return () => clearInterval(t)
  }, [carregar])

  const [veiculo, setVeiculo] = useState<Veiculo | null>(null)

  // A atualização de 30 s traz um objeto novo mesmo sem mudança: a lista de caixas só muda de
  // identidade quando o conteúdo muda — senão o 3D seria remontado (e a câmera voltaria) a cada 30 s.
  const assinatura = (dados?.notas ?? []).flatMap((n) => n.volumes
    .filter((v) => v.medidas)
    .map((v) => `${v.id}:${v.na_doca ? 1 : 0}:${v.medidas!.comprimento}x${v.medidas!.largura}x${v.medidas!.altura}`)).join('|')
  const caixas: Caixa[] = useMemo(() => assinatura ? assinatura.split('|').map((t) => {
    const [id, doca, med] = t.split(':')
    const [c, l, a] = med.split('x').map(Number)
    return { id: Number(id), comprimento: c, largura: l, altura: a, naDoca: doca === '1' }
  }) : [], [assinatura])
  const bau = useMemo(() => veiculo ? { comprimento: veiculo.comprimento_cm, largura: veiculo.largura_cm, altura: veiculo.altura_cm } : null, [veiculo])
  const arrumacao = useMemo(() => (bau ? arrumar(bau, caixas) : null), [bau, caixas])
  // texto e cor de cada caixa no 3D (mouse em cima) — também só muda quando o conteúdo muda
  const infoChave = (dados?.notas ?? []).map((n) => `${n.pedido_id}:${n.cliente}:${n.volumes.map((v) => `${v.id}.${v.na_doca ? 1 : 0}.${v.tipo}.${v.embalagem}`).join(',')}`).join('|')
  const info = useMemo(() => {
    const r: Record<number, InfoCaixa> = {}
    ;(dados?.notas ?? []).forEach((n, i) => {
      n.volumes.forEach((v) => {
        if (!v.medidas) return
        r[v.id] = {
          titulo: `${rotuloNota(n)} · volume ${v.numero}/${n.total}`,
          detalhe: `${n.cliente || '—'}
${v.embalagem} · ${v.medidas.comprimento} × ${v.medidas.largura} × ${v.medidas.altura} cm
${v.na_doca ? `na doca${v.lido_por ? ` (${v.lido_por})` : ''}` : 'ainda na separação'}`,
          cor: CORES_NOTA[i % CORES_NOTA.length],
          fardo: v.tipo === 'fardo',
        }
      })
    })
    return r
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [infoChave])

  async function tirarVolume(id: number) {
    try {
      const r = await docaApi.tirarVolume(id)
      setDados((d) => d && { ...d, notas: d.notas.map((n) => (n.pedido_id === r.nota.pedido_id ? r.nota : n)) })
      carregar()
    } catch {
      toast.erro('Não deu para tirar a caixa da doca')
    }
  }

  async function tirarNota(n: DocaNota) {
    const ok = await dialog.confirm({ title: `Tirar ${rotuloNota(n)} da doca?`, message: 'Todas as caixas desta nota voltam a contar como na separação.', variant: 'warning', confirmText: 'Tirar' })
    if (!ok) return
    try {
      await docaApi.tirarNota(n.pedido_id)
      carregar()
    } catch {
      toast.erro('Não deu para tirar a nota da doca')
    }
  }

  if (!dados) return <p className="p-4 text-ink-muted">Carregando…</p>
  const t = dados.totais

  return (
    <div className="p-4">
      <p className="text-sm"><Link href="/supervisor/doca" className="text-blue-600 dark:text-blue-400">← Doca</Link></p>
      <h1 className="text-2xl font-semibold text-ink">{dados.transportadora || 'Sem transportadora'}</h1>
      <p className="text-sm text-ink-muted mb-4">
        {t.notas} nota(s) · {t.volumes_na_doca} de {t.volumes} caixa(s) na doca · {t.notas_completas} nota(s) completa(s)
      </p>

      <Caminhao codtra={codtra} veiculo={veiculo} onVeiculo={setVeiculo} />

      <div className="mt-3"><Ocupacao totais={t} veiculo={veiculo} /></div>

      {bau && arrumacao && (
        <div className="mt-3 bg-surface-card border border-surface-border rounded-xl p-4">
          <div className="flex items-center justify-between gap-3 flex-wrap mb-2">
            <div>
              <p className="text-sm font-semibold text-ink">Arrumação no baú (estimativa)</p>
              <p className="text-xs text-ink-muted">
                {arrumacao.metodo === 'pontos_extremos'
                  ? 'Cada caixa vai para o canto livre mais ao fundo e mais baixo, em pé e com a base apoiada; o que já está na doca vai primeiro.'
                  : `Mais de ${LIMITE_PONTOS_EXTREMOS} caixas: arrumação rápida por colunas (empilhadas por tipo, do fundo para a porta).`}
                A carga chega a {m3(arrumacao.comprimentoUsado / 100)} m de {m3(bau.comprimento / 100)} m do baú.
                {arrumacao.naoCouberam.length > 0 && <strong className="text-red-700 dark:text-red-300"> Nesta arrumação simples, {arrumacao.naoCouberam.length} caixa(s) ficaram de fora — arrumando à mão pode caber mais; confira a % do gráfico.</strong>}
              </p>
            </div>
            <button onClick={() => setVer3d((v) => !v)} className="h-10 px-4 rounded-lg border border-surface-border text-sm hover:bg-surface-elev">
              {ver3d ? 'Esconder 3D' : 'Ver em 3D'}
            </button>
          </div>
          {ver3d && (
            <>
              <Bau3D bau={bau} arrumacao={arrumacao} info={info} escuro={escuro} />
              <p className="mt-1 text-xs text-ink-subtle">
                Cada cor é uma nota · <span className="inline-block w-2.5 h-2.5 rounded-sm bg-zinc-400 mr-1 align-middle" />cinza translúcido = ainda na separação
                · caixa com fita, fardo arredondado com cinta · moldura verde = porta · passe o mouse numa caixa para ver a nota
              </p>
            </>
          )}
        </div>
      )}

      <section className="mt-4 bg-surface-card border border-surface-border rounded-xl overflow-hidden">
        <h2 className="px-4 py-2 text-sm font-semibold border-b border-surface-border bg-surface-elev/50">Notas ({dados.notas.length})</h2>
        {dados.notas.length === 0 ? <p className="px-4 py-6 text-ink-subtle text-center text-sm">Nenhuma nota conferida desta transportadora esperando embarque.</p> : (
          <ul>
            {dados.notas.map((n) => {
              const exp = aberta === n.pedido_id
              const cor = n.completa ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300'
                : n.na_doca ? 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
                  : 'bg-surface-elev text-ink-muted'
              return (
                <li key={n.pedido_id} className="border-b border-surface-border last:border-b-0">
                  <button onClick={() => setAberta(exp ? null : n.pedido_id)} className="w-full text-left px-4 py-2.5 hover:bg-surface-elev/40 flex items-center gap-3">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-ink">{rotuloNota(n)} <span className="font-normal text-ink-muted">· {n.cliente || '—'}</span></p>
                      <div className="flex flex-wrap gap-1 mt-1">
                        {n.volumes.map((v) => (
                          <span key={v.id} title={`${v.embalagem}${v.medidas ? ` · ${v.medidas.comprimento} × ${v.medidas.largura} × ${v.medidas.altura} cm` : ' · sem medida'}`}
                            className={`text-[11px] w-6 h-6 grid place-items-center rounded ${v.na_doca ? 'bg-emerald-500 text-white' : 'bg-surface-elev text-ink-muted border border-surface-border'}`}>
                            {v.numero}
                          </span>
                        ))}
                      </div>
                      {n.em_cotacao && <p className="text-xs text-sky-700 dark:text-sky-300 mt-0.5">Em cotação de frete</p>}
                    </div>
                    <span className="tabular-nums text-sm">{n.na_doca}/{n.total}</span>
                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium whitespace-nowrap ${cor}`}>
                      {n.completa ? 'completa' : n.na_doca ? `faltam ${n.faltam.length}` : 'na separação'}
                    </span>
                  </button>
                  {exp && (
                    <div className="px-4 pb-3 text-sm">
                      <table className="w-full text-xs">
                        <tbody>
                          {n.volumes.map((v) => (
                            <tr key={v.id} className="border-t border-surface-border/60">
                              <td className="py-1 pr-2 font-medium">Volume {v.numero}</td>
                              <td className="py-1 pr-2 text-ink-muted">{v.embalagem}{v.medidas ? ` · ${v.medidas.comprimento} × ${v.medidas.largura} × ${v.medidas.altura} cm` : ' · sem medida'}</td>
                              <td className="py-1 pr-2 text-ink-muted">{v.na_doca ? `na doca ${hora(v.lido_em)}${v.lido_por ? ` · ${v.lido_por}` : ''}${v.origem === 'nota_inteira' ? ' (nota inteira)' : ''}` : 'na separação'}</td>
                              <td className="py-1 text-right">
                                {v.na_doca && <button onClick={() => tirarVolume(v.id)} className="text-red-600 dark:text-red-400">tirar da doca</button>}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      {n.na_doca > 0 && (
                        <button onClick={() => tirarNota(n)} className="mt-2 h-9 px-3 rounded-lg border border-red-300 dark:border-red-500/40 text-xs text-red-600 dark:text-red-400">
                          Tirar a nota inteira da doca
                        </button>
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </section>
    </div>
  )
}

/** Placa + medidas internas do baú. A placa já informada traz as medidas; nova pede e grava. */
function Caminhao({ codtra, veiculo, onVeiculo }: { codtra: string; veiculo: Veiculo | null; onVeiculo: (v: Veiculo | null) => void }) {
  const toast = useToast()
  const chave = `doca_placa_${codtra || '_'}`
  const [placa, setPlaca] = useState('')
  const [conhecidos, setConhecidos] = useState<Veiculo[]>([])
  const [editando, setEditando] = useState(false)
  const [form, setForm] = useState({ comprimento_cm: '', largura_cm: '', altura_cm: '', peso_max_kg: '', descricao: '' })
  const [salvando, setSalvando] = useState(false)

  const preencher = (v: Veiculo | null) => setForm(v
    ? { comprimento_cm: String(v.comprimento_cm), largura_cm: String(v.largura_cm), altura_cm: String(v.altura_cm), peso_max_kg: v.peso_max_kg ? String(v.peso_max_kg) : '', descricao: v.descricao }
    : { comprimento_cm: '', largura_cm: '', altura_cm: '', peso_max_kg: '', descricao: '' })

  // placa já consultada: sair do campo de novo não pode refazer a busca (apagaria as medidas digitadas)
  const buscada = useRef('')
  const buscar = useCallback(async (p: string) => {
    const limpa = p.toUpperCase().replace(/[^A-Z0-9]/g, '')
    if (limpa === buscada.current) return
    buscada.current = limpa
    if (limpa.length < 5) { onVeiculo(null); setEditando(false); return }
    localStorage.setItem(chave, limpa)
    try {
      const v = await docaApi.veiculo(limpa)
      onVeiculo(v); preencher(v); setEditando(false)
    } catch {
      onVeiculo(null); preencher(null); setEditando(true)   // placa nova: pede as medidas
    }
  }, [chave, onVeiculo])

  useEffect(() => {
    docaApi.veiculos().then((r) => setConhecidos(r.veiculos)).catch(() => {})
    const salva = localStorage.getItem(chave)
    if (salva) { setPlaca(salva); buscar(salva) }
  }, [chave, buscar])

  async function salvar() {
    setSalvando(true)
    try {
      const v = await docaApi.salvarVeiculo(placa, {
        comprimento_cm: Number(form.comprimento_cm), largura_cm: Number(form.largura_cm), altura_cm: Number(form.altura_cm),
        peso_max_kg: form.peso_max_kg ? Number(form.peso_max_kg) : null, descricao: form.descricao,
      })
      onVeiculo(v); setEditando(false)
      buscada.current = v.placa
      setPlaca(v.placa)
      localStorage.setItem(chave, v.placa)
      setConhecidos((l) => [v, ...l.filter((x) => x.placa !== v.placa)])
      toast.ok(`Medidas do ${v.placa} gravadas`, { detalhe: 'Na próxima vez esta placa já vem com elas.' })
    } catch (e: unknown) {
      toast.erro('Não deu para gravar o caminhão', { detalhe: (e as { response?: { data?: { erro?: string } } })?.response?.data?.erro })
    } finally {
      setSalvando(false)
    }
  }

  const campo = (k: keyof typeof form, rotulo: string, w = 'w-24') => (
    <label className="text-xs text-ink-muted">
      {rotulo}
      <input value={form[k]} onChange={(e) => setForm((f) => ({ ...f, [k]: k === 'descricao' ? e.target.value : e.target.value.replace(/\D/g, '') }))}
        inputMode={k === 'descricao' ? 'text' : 'numeric'} className={`${INPUT} block mt-0.5 ${w}`} />
    </label>
  )

  return (
    <div className="bg-surface-card border border-surface-border rounded-xl p-4">
      <p className="text-sm font-semibold text-ink mb-2">Caminhão</p>
      <div className="flex items-end gap-3 flex-wrap">
        <label className="text-xs text-ink-muted">
          Placa
          <input list="doca-placas" value={placa} onChange={(e) => setPlaca(e.target.value.toUpperCase())}
            onBlur={() => buscar(placa)} onKeyDown={(e) => { if (e.key === 'Enter') buscar(placa) }}
            placeholder="ABC1D23" className={`${INPUT} block mt-0.5 w-32 font-mono uppercase`} />
          <datalist id="doca-placas">
            {conhecidos.map((v) => <option key={v.placa} value={v.placa}>{v.descricao || `${v.comprimento_cm}×${v.largura_cm}×${v.altura_cm}`}</option>)}
          </datalist>
        </label>
        {veiculo && !editando ? (
          <>
            <p className="text-sm text-ink pb-2">
              Baú {veiculo.comprimento_cm} × {veiculo.largura_cm} × {veiculo.altura_cm} cm (C × L × A) · <strong>{m3(veiculo.m3)} m³</strong>
              {veiculo.peso_max_kg ? ` · até ${veiculo.peso_max_kg.toLocaleString('pt-BR')} kg` : ''}
              {veiculo.descricao ? <span className="text-ink-muted"> · {veiculo.descricao}</span> : null}
            </p>
            <button onClick={() => setEditando(true)} className="h-10 px-3 text-sm text-blue-600 dark:text-blue-400">corrigir medidas</button>
          </>
        ) : editando ? (
          <>
            {campo('comprimento_cm', 'Comprimento (cm)')}
            {campo('largura_cm', 'Largura (cm)')}
            {campo('altura_cm', 'Altura (cm)')}
            {campo('peso_max_kg', 'Peso máx. (kg, opcional)', 'w-32')}
            {campo('descricao', 'Descrição (opcional)', 'w-40')}
            <button onClick={salvar} disabled={salvando || !form.comprimento_cm || !form.largura_cm || !form.altura_cm}
              className="h-10 px-4 rounded-lg bg-blue-600 text-white text-sm font-semibold disabled:opacity-40">
              {salvando ? 'Gravando…' : 'Gravar'}
            </button>
            {/* Atalhos de tamanho (medidas típicas): preenchem os campos; conferir no caminhão e gravar */}
            <div className="basis-full flex items-center gap-1.5 flex-wrap text-xs">
              <span className="text-ink-muted">Atalho:</span>
              {TAMANHOS_CAMINHAO.map((t) => (
                <button key={t.nome} type="button"
                  onClick={() => setForm((f) => ({ ...f, comprimento_cm: String(t.comprimento), largura_cm: String(t.largura), altura_cm: String(t.altura), peso_max_kg: String(t.pesoKg), descricao: f.descricao || t.nome }))}
                  className="h-8 px-2.5 rounded-lg border border-surface-border hover:bg-surface-elev text-ink">
                  {t.nome} <span className="text-ink-subtle">{t.comprimento}×{t.largura}×{t.altura}</span>
                </button>
              ))}
              <span className="text-ink-subtle">— medidas típicas; confira no caminhão antes de gravar</span>
            </div>
          </>
        ) : (
          <p className="text-sm text-ink-muted pb-2">Informe a placa. Se for a primeira vez dela, o sistema pede as medidas internas do baú.</p>
        )}
      </div>
    </div>
  )
}
