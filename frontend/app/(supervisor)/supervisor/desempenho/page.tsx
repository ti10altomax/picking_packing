'use client'
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  desempenhoConferentesApi,
  type ConferenciaFinalizada,
  type DesempenhoConferente,
  type DesempenhoConferenteLinha,
  type DesempenhoConferentes,
  type ResumoTempo,
} from '@/lib/api'

/**
 * Gestão → Desempenho dos conferentes (2026-12-03, pedido da chefia).
 *
 * Por período: leituras certas e recusadas, notas finalizadas, quanto tempo levou cada
 * conferência, esperas por pendência e o tempo para bipar barra e OP. Tudo vem do histórico
 * dos documentos (vale para datas antigas), menos as leituras que a TELA recusa — essas só
 * passaram a ser guardadas quando esta tela entrou em produção (`recusas_desde`).
 *
 * "Tempo para bipar" é o intervalo entre uma ação do conferente e a leitura seguinte no mesmo
 * documento — o ritmo da pessoa, não a resposta do servidor (essa está em Admin → Desempenho).
 */

function iso(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
function hojeIso() { return iso(new Date()) }
function somarDias(dia: string, n: number) {
  const [a, m, d] = dia.split('-').map(Number)
  return iso(new Date(a, m - 1, d + n))
}
function br(dia: string) { return dia.split('-').reverse().join('/') }

function num(n: number | null | undefined) {
  return n === null || n === undefined ? '—' : n.toLocaleString('pt-BR')
}

/** Segundos → "8,2 s" · "12 min 05 s" · "2 h 15 min" (ou "—") */
function dur(s: number | null | undefined) {
  if (s === null || s === undefined) return '—'
  if (s < 60) return `${s.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} s`
  const t = Math.round(s)
  if (t < 3600) return `${Math.floor(t / 60)} min ${String(t % 60).padStart(2, '0')} s`
  return `${Math.floor(t / 3600)} h ${String(Math.floor((t % 3600) / 60)).padStart(2, '0')} min`
}

function diaHora(quando: string) {
  return new Date(quando).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

type Coluna = {
  chave: string
  rotulo: string
  dica?: string
  valor: (c: DesempenhoConferente) => number | null
  texto: (c: DesempenhoConferente) => string
  sub?: (c: DesempenhoConferente) => string | undefined
  /** menor é melhor: a seta do cabeçalho começa crescente */
  crescente?: boolean
}

const COLUNAS: Coluna[] = [
  { chave: 'finalizadas', rotulo: 'Notas finalizadas', valor: (c) => c.finalizadas, texto: (c) => num(c.finalizadas),
    sub: (c) => (c.nao_conformes ? `${num(c.nao_conformes)} não conf.` : undefined) },
  { chave: 'pecas', rotulo: 'Peças', dica: 'Peças conferidas: o que foi lançado menos o que foi tirado depois', valor: (c) => c.pecas, texto: (c) => num(c.pecas) },
  { chave: 'bips', rotulo: 'Bips certos', valor: (c) => c.bips, texto: (c) => num(c.bips) },
  { chave: 'ops', rotulo: 'OPs', valor: (c) => c.ops, texto: (c) => num(c.ops) },
  { chave: 'recusas', rotulo: 'Leituras recusadas', dica: 'Lidas e não lançadas', valor: (c) => c.recusas, texto: (c) => num(c.recusas),
    sub: (c) => (c.recusa_pct ? `${c.recusa_pct.toLocaleString('pt-BR')}%` : undefined) },
  { chave: 'bip', rotulo: 'Bipar barra', dica: 'Tempo médio entre uma ação e o bip seguinte', valor: (c) => c.bip.media_s, texto: (c) => dur(c.bip.media_s),
    sub: (c) => (c.bip.mediana_s != null ? `mediana ${dur(c.bip.mediana_s)}` : undefined), crescente: true },
  { chave: 'op', rotulo: 'Bipar OP', dica: 'Tempo médio entre uma ação e a leitura de OP seguinte', valor: (c) => c.op.media_s, texto: (c) => dur(c.op.media_s),
    sub: (c) => (c.op.mediana_s != null ? `mediana ${dur(c.op.mediana_s)}` : undefined), crescente: true },
  { chave: 'conf_bip', rotulo: 'Conferência (bipando)', dica: 'Tempo médio de bipagem por nota, sem as paradas', valor: (c) => c.conferencia.bipagem.media_s,
    texto: (c) => dur(c.conferencia.bipagem.media_s), sub: (c) => (c.conferencia.bipagem.mediana_s != null ? `mediana ${dur(c.conferencia.bipagem.mediana_s)}` : undefined), crescente: true },
  { chave: 'conf_total', rotulo: 'Conferência (início ao fim)', dica: 'Do Iniciar ao Concluir, com as paradas; só as que terminaram no mesmo dia',
    valor: (c) => c.conferencia.total.media_s, texto: (c) => dur(c.conferencia.total.media_s),
    sub: (c) => (c.conferencia.total.mediana_s != null ? `mediana ${dur(c.conferencia.total.mediana_s)}` : undefined), crescente: true },
  { chave: 'bipagem', rotulo: 'Tempo bipando', dica: 'Soma dos intervalos de trabalho no período', valor: (c) => c.tempo_bipagem_s, texto: (c) => dur(c.tempo_bipagem_s),
    sub: (c) => (c.dias > 1 ? `${c.dias} dias` : undefined) },
  { chave: 'ritmo', rotulo: 'Leituras por hora', dica: 'Bips e OPs por hora de bipagem', valor: (c) => c.leituras_por_hora, texto: (c) => num(c.leituras_por_hora),
    sub: (c) => (c.pecas_por_hora != null ? `${num(c.pecas_por_hora)} peças/h` : undefined) },
  { chave: 'paradas', rotulo: 'Paradas', dica: 'Intervalos acima de 5 min dentro de um documento', valor: (c) => c.paradas.total_s, texto: (c) => (c.paradas.n ? dur(c.paradas.total_s) : '—'),
    sub: (c) => (c.paradas.n ? `${num(c.paradas.n)} vez(es)` : undefined), crescente: true },
]

export default function DesempenhoConferentesPage() {
  const [de, setDe] = useState(hojeIso())
  const [ate, setAte] = useState(hojeIso())
  const [conferente, setConferente] = useState<number | ''>('')
  const [dados, setDados] = useState<DesempenhoConferentes | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [erro, setErro] = useState('')
  const [ordem, setOrdem] = useState<{ chave: string; crescente: boolean }>({ chave: 'pecas', crescente: false })

  const carregar = useCallback(async (inicio: string, fim: string, quem: number | '') => {
    if (!inicio || !fim) return
    setCarregando(true)
    setErro('')
    try {
      setDados(await desempenhoConferentesApi.periodo(inicio, fim, quem || undefined))
    } catch (e: unknown) {
      const resp = (e as { response?: { data?: { erro?: string } } })?.response?.data
      setErro(resp?.erro ?? 'Não foi possível ler os dados deste período.')
      setDados(null)
    } finally {
      setCarregando(false)
    }
  }, [])

  useEffect(() => { carregar(de, ate, conferente) }, [de, ate, conferente, carregar])

  function periodo(inicio: string, fim: string) {
    setDe(inicio)
    setAte(fim)
  }
  const hoje = hojeIso()
  const atalhos: { rotulo: string; de: string; ate: string }[] = [
    { rotulo: 'Hoje', de: hoje, ate: hoje },
    { rotulo: 'Ontem', de: somarDias(hoje, -1), ate: somarDias(hoje, -1) },
    { rotulo: '7 dias', de: somarDias(hoje, -6), ate: hoje },
    { rotulo: '30 dias', de: somarDias(hoje, -29), ate: hoje },
    { rotulo: 'Este mês', de: `${hoje.slice(0, 8)}01`, ate: hoje },
  ]

  const escolhido = useMemo(
    () => (conferente === '' ? null : dados?.conferentes.find((c) => c.id === conferente) ?? null),
    [dados, conferente],
  )
  // O que os quadros mostram: o conferente escolhido ou a equipe inteira
  const v: DesempenhoConferenteLinha | null = conferente === ''
    ? (dados && dados.total.conferentes > 0 ? dados.total : null)
    : escolhido
  const linhas = useMemo(() => {
    const col = COLUNAS.find((c) => c.chave === ordem.chave) ?? COLUNAS[1]
    return [...(dados?.conferentes ?? [])].sort((a, b) => {
      const x = col.valor(a), y = col.valor(b)
      if (x === null && y === null) return a.username.localeCompare(b.username)
      if (x === null) return 1           // sem dado sempre no fim
      if (y === null) return -1
      return ordem.crescente ? x - y : y - x
    })
  }, [dados, ordem])

  function ordenar(col: Coluna) {
    setOrdem((o) => (o.chave === col.chave ? { chave: col.chave, crescente: !o.crescente } : { chave: col.chave, crescente: !!col.crescente }))
  }

  const pausaMin = Math.round((dados?.pausa_s ?? 300) / 60)
  const nomeEscolhido = escolhido ? (escolhido.nome || escolhido.username) : ''

  return (
    <div className="p-4 print:p-0">
      <div className="flex items-start justify-between gap-3 flex-wrap mb-3 print:mb-2">
        <div>
          <h1 className="text-xl font-bold">Desempenho dos conferentes</h1>
          <p className="text-sm text-ink-muted">
            Leituras, notas finalizadas e tempos de cada conferente no período escolhido.
          </p>
        </div>
        <div className="flex items-center gap-1 print:hidden">
          <button onClick={() => carregar(de, ate, conferente)} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2">Atualizar</button>
          <button onClick={() => window.print()} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px] px-2">Imprimir</button>
        </div>
      </div>

      {/* Período e conferente */}
      <div className="mb-4 flex flex-wrap items-end gap-2 print:hidden">
        <label className="flex flex-col text-xs text-ink-muted">
          De
          <input
            type="date" value={de} max={ate || hoje}
            onChange={(e) => e.target.value && setDe(e.target.value)}
            className="mt-0.5 bg-surface-card border border-surface-border text-ink rounded-lg px-2 text-sm min-h-[44px]"
          />
        </label>
        <label className="flex flex-col text-xs text-ink-muted">
          até
          <input
            type="date" value={ate} min={de || undefined} max={hoje}
            onChange={(e) => e.target.value && setAte(e.target.value)}
            className="mt-0.5 bg-surface-card border border-surface-border text-ink rounded-lg px-2 text-sm min-h-[44px]"
          />
        </label>
        <div className="flex flex-wrap gap-1">
          {atalhos.map((a) => {
            const ativo = a.de === de && a.ate === ate
            return (
              <button
                key={a.rotulo}
                onClick={() => periodo(a.de, a.ate)}
                className={`min-h-[44px] px-3 rounded-lg border text-sm transition-colors ${
                  ativo
                    ? 'bg-zinc-900 text-white border-zinc-900 dark:bg-zinc-100 dark:text-zinc-900 dark:border-zinc-100'
                    : 'bg-surface-card border-surface-border text-ink-muted hover:bg-surface-elev hover:text-ink'
                }`}
              >
                {a.rotulo}
              </button>
            )
          })}
        </div>
        <label className="flex flex-col text-xs text-ink-muted">
          Conferente
          <select
            value={conferente === '' ? '' : String(conferente)}
            onChange={(e) => setConferente(e.target.value ? Number(e.target.value) : '')}
            className="mt-0.5 bg-surface-card border border-surface-border text-ink rounded-lg px-2 text-sm min-h-[44px] min-w-[12rem]"
          >
            <option value="">Todos</option>
            {(dados?.conferentes ?? []).map((c) => (
              <option key={c.id} value={c.id}>{c.username}{c.nome ? ` — ${c.nome}` : ''}</option>
            ))}
            {/* o escolhido pode não ter trabalhado no período novo: continua na lista para poder sair dele */}
            {conferente !== '' && dados && !escolhido && <option value={conferente}>(sem atividade no período)</option>}
          </select>
        </label>
      </div>
      <p className="hidden print:block text-sm mb-2">
        Período: {br(de)}{ate !== de ? ` a ${br(ate)}` : ''}{nomeEscolhido ? ` · ${nomeEscolhido}` : ''}
      </p>

      {carregando && !dados ? (
        <p className="text-ink-muted">Carregando…</p>
      ) : erro ? (
        <p className="text-red-600 dark:text-red-400">{erro}</p>
      ) : dados ? (
        <div className={carregando ? 'opacity-60 transition-opacity' : 'transition-opacity'}>
          {!v ? (
            <Vazio>{conferente === '' ? 'Ninguém conferiu neste período.' : 'Este conferente não teve atividade no período.'}</Vazio>
          ) : (
            <>
              {/* Resumo */}
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 mb-4">
                <Cartao
                  rotulo="Notas finalizadas" valor={num(v.finalizadas)}
                  detalhe={[
                    v.com_sobra ? `${num(v.com_sobra)} com sobra` : '',
                    v.nao_conformes ? `${num(v.nao_conformes)} não conforme(s)` : '',
                    conferente === '' ? `${num(dados.total.conferentes)} conferente(s)` : '',
                  ].filter(Boolean).join(' · ') || undefined}
                />
                <Cartao
                  rotulo="Leituras certas" valor={num(v.leituras)}
                  detalhe={`${num(v.bips)} bips · ${num(v.ops)} OPs · ${num(v.pecas)} peças`}
                />
                <Cartao
                  rotulo="Leituras recusadas" valor={num(v.recusas)}
                  cor={v.recusas ? 'text-amber-700 dark:text-amber-300' : undefined}
                  detalhe={v.recusa_pct != null ? `${v.recusa_pct.toLocaleString('pt-BR')}% das leituras` : undefined}
                />
                <Cartao
                  rotulo="Tempo médio para bipar barra" valor={dur(v.bip.media_s)}
                  detalhe={v.bip.mediana_s != null ? `mediana ${dur(v.bip.mediana_s)}` : undefined}
                />
                <Cartao
                  rotulo="Tempo médio para bipar OP" valor={dur(v.op.media_s)}
                  detalhe={v.op.mediana_s != null ? `mediana ${dur(v.op.mediana_s)}` : undefined}
                />
                <Cartao
                  rotulo="Tempo médio da conferência" valor={dur(v.conferencia.bipagem.media_s)}
                  detalhe={v.conferencia.total.media_s != null ? `bipando · do início ao fim ${dur(v.conferencia.total.media_s)}` : 'bipando'}
                />
              </div>

              {dados.recusas_desde === null || dados.recusas_desde.slice(0, 10) > de ? (
                <p className="rounded-xl border border-amber-300 bg-amber-50 dark:border-amber-500/40 dark:bg-amber-500/10 px-3 py-2 text-sm text-amber-900 dark:text-amber-200 mb-4">
                  As leituras recusadas pela tela (produto que não é do documento, item já completo, passou da quantidade, OP já lida ou
                  não encontrada) {dados.recusas_desde ? `só são guardadas desde ${diaHora(dados.recusas_desde)}` : 'ainda não têm nenhum registro'}.
                  {' '}Para datas anteriores só entram o código diferente do item escolhido e a OP que não confere, então o número de
                  recusadas é menor do que o real. No coletor, depende do app atualizado.
                </p>
              ) : null}
            </>
          )}

          {/* Por conferente */}
          {conferente === '' && dados.conferentes.length > 0 && (
            <Secao
              titulo="Por conferente"
              legenda={`Toque no nome para ver só aquele conferente, com as conferências dele uma a uma. Toque no título de uma coluna para ordenar. Intervalo acima de ${pausaMin} min dentro de um documento conta como parada, não como tempo de bipagem.`}
            >
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-ink-muted border-b border-surface-border">
                      <th className="py-2 pr-3 font-medium">Conferente</th>
                      {COLUNAS.map((col) => (
                        <th key={col.chave} className="py-2 px-2 font-medium text-right align-bottom">
                          <button
                            onClick={() => ordenar(col)} title={col.dica}
                            className={`inline-flex items-end gap-1 text-right hover:text-ink print:pointer-events-none ${ordem.chave === col.chave ? 'text-ink font-semibold' : ''}`}
                          >
                            {col.rotulo}
                            {ordem.chave === col.chave && <span aria-hidden>{ordem.crescente ? '▲' : '▼'}</span>}
                          </button>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {linhas.map((c) => (
                      <tr key={c.id} className="border-b border-surface-border last:border-b-0 align-top">
                        <td className="py-2 pr-3">
                          <button onClick={() => setConferente(c.id)} className="text-left min-h-[44px] print:min-h-0">
                            <span className="font-semibold text-blue-600 dark:text-blue-400 print:text-ink">{c.username}</span>
                            {c.nome && <span className="block text-xs text-ink-muted">{c.nome}</span>}
                            {!c.ativo && <span className="block text-xs text-ink-subtle">inativo</span>}
                          </button>
                        </td>
                        {COLUNAS.map((col) => {
                          const sub = col.sub?.(c)
                          return (
                            <td key={col.chave} className="py-2 px-2 text-right tabular-nums whitespace-nowrap">
                              {col.texto(c)}
                              {sub && <span className="block text-xs text-ink-subtle">{sub}</span>}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Secao>
          )}

          {v && (
            <>
              {conferente !== '' && (
                <p className="mb-3 print:hidden">
                  <button onClick={() => setConferente('')} className="text-sm text-blue-600 dark:text-blue-400 min-h-[44px]">← Todos os conferentes</button>
                </p>
              )}

              {/* Ritmo */}
              <Secao
                titulo={nomeEscolhido ? `Ritmo de ${nomeEscolhido}` : 'Ritmo da equipe'}
                legenda={`"Tempo para bipar" é o intervalo entre uma ação do conferente e a leitura seguinte no mesmo documento: procurar a peça, mirar e ler. Não é a resposta do sistema. A média sobe com as pausas curtas (até ${pausaMin} min); a mediana mostra o ritmo mais comum.`}
              >
                <TabelaTempos linhas={[
                  { rotulo: 'Para bipar uma barra', r: v.bip },
                  { rotulo: 'Para bipar uma OP (caixa ou fardo fechado)', r: v.op },
                  { rotulo: 'Conferência — tempo bipando (por nota)', r: v.conferencia.bipagem },
                  { rotulo: `Conferência — do início ao fim (por nota${v.conferencia.viraram_o_dia ? `; ${num(v.conferencia.viraram_o_dia)} que viraram o dia ficam de fora` : ''})`, r: v.conferencia.total },
                ]} />
                <p className="text-sm text-ink-muted mt-3">
                  Tempo bipando no período: <strong className="text-ink">{dur(v.tempo_bipagem_s)}</strong>
                  {v.leituras_por_hora != null && <> · <strong className="text-ink">{num(v.leituras_por_hora)}</strong> leituras por hora</>}
                  {v.pecas_por_hora != null && <> · <strong className="text-ink">{num(v.pecas_por_hora)}</strong> peças por hora</>}
                  {' '}· {num(v.documentos)} documento(s) em {num(v.dias)} dia(s)
                </p>
              </Secao>

              {/* Esperas */}
              <Secao
                titulo="Esperas e paradas"
                legenda="Quanto tempo o trabalho ficou parado e por quê. As pendências contam para o conferente que ficou esperando; quem resolve é o supervisor."
              >
                <TabelaTempos comSoma linhas={[
                  { rotulo: 'Não conforme → conferência retomada', r: v.esperas.nao_conforme },
                  { rotulo: 'Barra divergente → liberada pelo supervisor', r: v.esperas.divergencia },
                  { rotulo: 'Sobra → fechada pelo Pátio', r: v.esperas.sobra },
                  { rotulo: 'Documento atribuído (ou pego) → conferência iniciada', r: v.esperas.inicio },
                  { rotulo: `Paradas dentro de um documento (mais de ${pausaMin} min sem nenhuma ação)`, r: v.paradas },
                  { rotulo: 'Entre um documento e o seguinte (no mesmo dia)', r: v.entre_documentos },
                ]} />
              </Secao>

              <div className="grid lg:grid-cols-2 gap-x-4">
                {/* Recusadas */}
                <Secao titulo="Leituras recusadas, por motivo" legenda="Lidas e não lançadas. Produto que não é do documento costuma ser erro de quem separou, pego pelo conferente.">
                  {v.recusas_por_motivo.length === 0 ? <Vazio>Nenhuma leitura recusada no período.</Vazio> : (
                    <table className="w-full text-sm">
                      <tbody>
                        {v.recusas_por_motivo.map((m) => (
                          <tr key={m.motivo} className="border-b border-surface-border last:border-b-0">
                            <td className="py-2 pr-3 text-ink first-letter:uppercase">{m.rotulo}</td>
                            <td className="py-2 pl-3 text-right tabular-nums font-semibold">{num(m.n)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </Secao>

                {/* Retrabalho */}
                <Secao titulo="Retrabalho" legenda="O que foi lançado e desfeito durante a conferência. Essas peças já estão descontadas do total de peças.">
                  <table className="w-full text-sm">
                    <tbody>
                      {[
                        ['Lançamentos tirados de volume (lixeira)', num(v.retrabalho.itens_removidos), v.retrabalho.unidades_removidas ? `${num(v.retrabalho.unidades_removidas)} peças` : ''],
                        ['OPs desfeitas', num(v.retrabalho.ops_desfeitas), v.retrabalho.pecas_op_desfeitas ? `${num(v.retrabalho.pecas_op_desfeitas)} peças` : ''],
                        ['Volumes apagados', num(v.retrabalho.volumes_removidos), `de ${num(v.retrabalho.volumes_abertos)} abertos`],
                        ['Notas marcadas não conforme', num(v.nao_conformes), ''],
                      ].map(([rotulo, valor, extra]) => (
                        <tr key={rotulo} className="border-b border-surface-border last:border-b-0">
                          <td className="py-2 pr-3 text-ink">{rotulo}</td>
                          <td className="py-2 pl-3 text-right tabular-nums">
                            <span className="font-semibold">{valor}</span>
                            {extra && <span className="text-xs text-ink-subtle ml-2">{extra}</span>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </Secao>
              </div>

              {/* Dia a dia */}
              {v.por_dia.length > 1 && (
                <Secao titulo="Dia a dia">
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="text-left text-xs text-ink-muted border-b border-surface-border">
                          <th className="py-2 pr-3 font-medium">Dia</th>
                          <th className="py-2 px-3 font-medium text-right">Notas finalizadas</th>
                          <th className="py-2 px-3 font-medium text-right">Bips certos</th>
                          <th className="py-2 px-3 font-medium text-right">OPs</th>
                          <th className="py-2 px-3 font-medium text-right">Peças</th>
                          <th className="py-2 px-3 font-medium text-right">Recusadas</th>
                          <th className="py-2 px-3 font-medium text-right">Tempo bipando</th>
                          <th className="py-2 pl-3 font-medium text-right">Peças por hora</th>
                        </tr>
                      </thead>
                      <tbody>
                        {v.por_dia.map((d) => (
                          <tr key={d.dia} className="border-b border-surface-border last:border-b-0">
                            <td className="py-2 pr-3 text-ink whitespace-nowrap">
                              <button onClick={() => periodo(d.dia, d.dia)} className="text-blue-600 dark:text-blue-400 print:text-ink" title="Ver só este dia">{br(d.dia)}</button>
                            </td>
                            <td className="py-2 px-3 text-right tabular-nums">{num(d.finalizadas)}</td>
                            <td className="py-2 px-3 text-right tabular-nums">{num(d.bips)}</td>
                            <td className="py-2 px-3 text-right tabular-nums">{num(d.ops)}</td>
                            <td className="py-2 px-3 text-right tabular-nums">{num(d.pecas)}</td>
                            <td className="py-2 px-3 text-right tabular-nums">{num(d.recusas)}</td>
                            <td className="py-2 px-3 text-right tabular-nums">{dur(d.tempo_bipagem_s)}</td>
                            <td className="py-2 pl-3 text-right tabular-nums">{num(d.pecas_por_hora)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Secao>
              )}

              {/* Conferências do conferente escolhido */}
              {conferente !== '' && dados.conferencias && (
                <Secao
                  titulo={`Conferências finalizadas${nomeEscolhido ? ` por ${nomeEscolhido}` : ''}`}
                  legenda={
                    (dados.conferencias_total ?? 0) > dados.conferencias.length
                      ? `Mostrando as ${num(dados.conferencias.length)} mais recentes de ${num(dados.conferencias_total)}. Escolha um período menor para ver as outras.`
                      : 'Da mais recente para a mais antiga. A conferência entra na conta de quem mais bipou nela.'
                  }
                >
                  {dados.conferencias.length === 0 ? <Vazio>Nenhuma conferência finalizada no período.</Vazio> : <TabelaConferencias linhas={dados.conferencias} />}
                </Secao>
              )}
            </>
          )}

          <p className="text-xs text-ink-subtle mt-2">
            Calculado em {diaHora(dados.gerado_em)} a partir do histórico dos documentos. Período de até {dados.periodo_max_dias} dias.
          </p>
        </div>
      ) : null}
    </div>
  )
}

function Cartao({ rotulo, valor, detalhe, cor }: { rotulo: string; valor: string; detalhe?: string; cor?: string }) {
  return (
    <div className="rounded-xl border border-surface-border bg-surface-card px-3 py-2.5">
      <p className="text-xs text-ink-muted">{rotulo}</p>
      <p className={`text-2xl font-bold tabular-nums ${cor ?? 'text-ink'}`}>{valor}</p>
      {detalhe && <p className="text-xs text-ink-subtle">{detalhe}</p>}
    </div>
  )
}

function Secao({ titulo, legenda, children }: { titulo: string; legenda?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-surface-border bg-surface-card p-3 sm:p-4 mb-4 print:break-inside-avoid">
      <h2 className="font-semibold">{titulo}</h2>
      {legenda && <p className="text-xs text-ink-muted mb-2">{legenda}</p>}
      <div className={legenda ? '' : 'mt-2'}>{children}</div>
    </section>
  )
}

function Vazio({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-ink-subtle py-3">{children}</p>
}

function TabelaTempos({ linhas, comSoma }: { linhas: { rotulo: string; r: ResumoTempo }[]; comSoma?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-ink-muted border-b border-surface-border">
            <th className="py-2 pr-3 font-medium" />
            <th className="py-2 px-3 font-medium text-right">Vezes</th>
            <th className="py-2 px-3 font-medium text-right">Tempo médio</th>
            <th className="py-2 px-3 font-medium text-right">Mediana</th>
            <th className="py-2 px-3 font-medium text-right">Maior</th>
            {comSoma && <th className="py-2 pl-3 font-medium text-right">Tempo somado</th>}
          </tr>
        </thead>
        <tbody>
          {linhas.map(({ rotulo, r }) => (
            <tr key={rotulo} className={`border-b border-surface-border last:border-b-0 ${r.n ? '' : 'text-ink-subtle'}`}>
              <td className="py-2 pr-3">{rotulo}</td>
              <td className="py-2 px-3 text-right tabular-nums">{num(r.n)}</td>
              <td className="py-2 px-3 text-right tabular-nums font-semibold whitespace-nowrap">{dur(r.media_s)}</td>
              <td className="py-2 px-3 text-right tabular-nums whitespace-nowrap">{dur(r.mediana_s)}</td>
              <td className="py-2 px-3 text-right tabular-nums whitespace-nowrap">{dur(r.max_s)}</td>
              {comSoma && <td className="py-2 pl-3 text-right tabular-nums whitespace-nowrap text-ink-muted">{r.n ? dur(r.total_s) : '—'}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function TabelaConferencias({ linhas }: { linhas: ConferenciaFinalizada[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-ink-muted border-b border-surface-border">
            <th className="py-2 pr-3 font-medium">Documento</th>
            <th className="py-2 px-3 font-medium">Início</th>
            <th className="py-2 px-3 font-medium">Fim</th>
            <th className="py-2 px-3 font-medium text-right">Início ao fim</th>
            <th className="py-2 px-3 font-medium text-right">Bipando</th>
            <th className="py-2 px-3 font-medium text-right">Paradas</th>
            <th className="py-2 px-3 font-medium text-right">Itens</th>
            <th className="py-2 px-3 font-medium text-right" title="Peças do documento">Peças</th>
            <th className="py-2 px-3 font-medium text-right">Volumes</th>
            <th className="py-2 px-3 font-medium text-right">Bips · OPs</th>
            <th className="py-2 pl-3 font-medium text-right">Recusadas</th>
          </tr>
        </thead>
        <tbody>
          {linhas.map((c) => (
            <tr key={`${c.pedido_id}-${c.fim}`} className="border-b border-surface-border last:border-b-0 align-top">
              <td className="py-2 pr-3">
                <span className="font-mono font-semibold">{c.numero_externo ?? c.pedido_id}</span>
                {c.tipo === 'nota_fiscal' && <span className="ml-1 text-[10px] font-bold px-1 rounded bg-surface-elev text-ink-muted">NF</span>}
                {c.com_sobra && <span className="ml-1 text-[10px] font-bold px-1 rounded bg-violet-100 text-violet-800 dark:bg-violet-500/20 dark:text-violet-200">sobra</span>}
                <span className="block text-xs text-ink-muted max-w-[18rem] truncate">{c.cliente}</span>
              </td>
              <td className="py-2 px-3 whitespace-nowrap tabular-nums">{diaHora(c.inicio)}</td>
              <td className="py-2 px-3 whitespace-nowrap tabular-nums">{diaHora(c.fim)}</td>
              <td className="py-2 px-3 text-right whitespace-nowrap tabular-nums">
                {dur(c.total_s)}
                {c.virou_dia && <span className="block text-xs text-ink-subtle">virou o dia</span>}
              </td>
              <td className="py-2 px-3 text-right whitespace-nowrap tabular-nums font-semibold">{dur(c.ativo_s)}</td>
              <td className="py-2 px-3 text-right whitespace-nowrap tabular-nums">
                {c.paradas ? <>{num(c.paradas)}<span className="block text-xs text-ink-subtle">{dur(c.parado_s)}</span></> : '—'}
              </td>
              <td className="py-2 px-3 text-right tabular-nums">{num(c.itens)}</td>
              <td className="py-2 px-3 text-right tabular-nums">{num(c.pecas_pedidas)}</td>
              <td className="py-2 px-3 text-right tabular-nums">{num(c.volumes)}</td>
              <td className="py-2 px-3 text-right tabular-nums whitespace-nowrap">{num(c.bips)} · {num(c.ops)}</td>
              <td className={`py-2 pl-3 text-right tabular-nums ${c.recusas ? 'text-amber-700 dark:text-amber-300 font-semibold' : ''}`}>{num(c.recusas)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
