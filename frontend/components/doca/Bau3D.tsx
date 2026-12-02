'use client'
import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import type { Arrumacao, Bau } from '@/lib/arrumacao'

/**
 * Baú em 3D com as caixas arrumadas (2026-12-02, tela da doca). Visual refeito na mesma tarde a
 * partir de uma simulação feita no Gemini: luz com sombra, caminhão (cabine, chassi, rodas),
 * paredes de vidro fosco, porta marcada em verde, chão quadriculado de 1 m; caixa com aresta e
 * fita, fardo com cantos arredondados e cinta; cor por nota (o que ainda está na separação fica
 * cinza translúcido); passar o mouse mostra a caixa; câmeras prontas; passo a passo opcional.
 *
 * Carregado só nesta tela via `next/dynamic` (ssr: false). Uma malha por caixa (para o mouse
 * achar a caixa) — a arrumação por pontos extremos vai até 700 caixas.
 * Textos do mouse vão por `textContent` (nome de cliente nunca vira HTML).
 */

export type InfoCaixa = { titulo: string; detalhe: string; cor: string; fardo: boolean }
type Camera = 'iso' | 'lado' | 'porta' | 'cima'

const m = (cm: number) => cm / 100   // 1 unidade = 1 m

export default function Bau3D({ bau, arrumacao, info, escuro }: {
  bau: Bau
  arrumacao: Arrumacao
  info: Record<number, InfoCaixa>
  escuro: boolean
}) {
  const ref = useRef<HTMLDivElement>(null)
  const dica = useRef<HTMLDivElement>(null)
  const api = useRef<{ camera: (c: Camera) => void; passo: (n: number) => void } | null>(null)
  const [cam, setCam] = useState<Camera>('iso')
  const total = arrumacao.posicionadas.length
  const [passoAberto, setPassoAberto] = useState(false)
  const [passo, setPasso] = useState(total)
  const [tocando, setTocando] = useState(false)

  useEffect(() => { setPasso(total); setTocando(false) }, [total, arrumacao])

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const [C, A, L] = [m(bau.comprimento), m(bau.altura), m(bau.largura)]
    const cena = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(42, el.clientWidth / el.clientHeight, 0.05, 300)
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.setSize(el.clientWidth, el.clientHeight)
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
    el.appendChild(renderer.domElement)

    // three ≥ 0.155 usa luz em unidades físicas: as intensidades são maiores que nos exemplos antigos
    cena.add(new THREE.AmbientLight(0xffffff, escuro ? 1.4 : 1.8))
    const sol = new THREE.DirectionalLight(0xffffff, 2.4)
    sol.position.set(C * 0.6, A * 6 + 6, L * 3 + 4)
    sol.castShadow = true
    sol.shadow.mapSize.set(2048, 2048)
    const meio = Math.max(C, L) / 2 + 3
    Object.assign(sol.shadow.camera, { left: -meio, right: meio, top: meio, bottom: -meio, near: 0.5, far: 60 })
    cena.add(sol)
    const preenche = new THREE.DirectionalLight(0x93c5fd, 0.8)
    preenche.position.set(-C, A * 2, -L * 2)
    cena.add(preenche)

    const lixo: { dispose: () => void }[] = []
    const guarda = <T extends { dispose: () => void }>(x: T) => { lixo.push(x); return x }

    // pátio
    const grade = new THREE.GridHelper(Math.max(C, 10) * 3, Math.round(Math.max(C, 10) * 3), 0x64748b, 0x94a3b8)
    grade.position.y = -0.85
    ;(grade.material as THREE.Material).transparent = true
    ;(grade.material as THREE.Material).opacity = 0.2
    cena.add(grade)
    guarda(grade.geometry); guarda(grade.material as THREE.Material)
    const chao = new THREE.Mesh(guarda(new THREE.PlaneGeometry(80, 80)),
      guarda(new THREE.ShadowMaterial({ opacity: escuro ? 0.35 : 0.18 })))
    chao.rotation.x = -Math.PI / 2
    chao.position.y = -0.85
    chao.receiveShadow = true
    cena.add(chao)

    // caminhão: baú centrado em x/z, piso do baú em y = 0, porta em x = +C/2
    const caminhao = new THREE.Group()
    const malha = (g: THREE.BufferGeometry, mat: THREE.Material, x: number, y: number, z: number, sombra = true) => {
      const me = new THREE.Mesh(guarda(g), guarda(mat))
      me.position.set(x, y, z)
      me.castShadow = sombra
      me.receiveShadow = true
      caminhao.add(me)
      return me
    }
    malha(new THREE.BoxGeometry(C + 0.08, 0.12, L + 0.08), new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.7 }), 0, -0.06, 0)
    // quadriculado de 1 m no piso do baú
    const linhas: number[] = []
    for (let x = -C / 2; x <= C / 2 + 1e-6; x += 1) linhas.push(x, 0.004, -L / 2, x, 0.004, L / 2)
    for (let z = -L / 2; z <= L / 2 + 1e-6; z += 1) linhas.push(-C / 2, 0.004, z, C / 2, 0.004, z)
    const geoLinhas = guarda(new THREE.BufferGeometry())
    geoLinhas.setAttribute('position', new THREE.Float32BufferAttribute(linhas, 3))
    caminhao.add(new THREE.LineSegments(geoLinhas, guarda(new THREE.LineBasicMaterial({ color: 0x64748b, transparent: true, opacity: 0.5 }))))
    // paredes de vidro fosco + arestas azuis
    const geoBau = guarda(new THREE.BoxGeometry(C, A, L))
    const paredes = new THREE.Mesh(geoBau, guarda(new THREE.MeshPhysicalMaterial({
      color: 0x94a3b8, transparent: true, opacity: 0.1, roughness: 0.2, depthWrite: false, side: THREE.DoubleSide,
    })))
    paredes.position.y = A / 2
    caminhao.add(paredes)
    const arestas = new THREE.LineSegments(guarda(new THREE.EdgesGeometry(geoBau)), guarda(new THREE.LineBasicMaterial({ color: 0x3b82f6 })))
    arestas.position.y = A / 2
    caminhao.add(arestas)
    // porta (traseira) em verde
    const porta = new THREE.LineSegments(guarda(new THREE.EdgesGeometry(guarda(new THREE.PlaneGeometry(L, A)))),
      guarda(new THREE.LineBasicMaterial({ color: 0x10b981 })))
    porta.rotation.y = Math.PI / 2
    porta.position.set(C / 2 + 0.01, A / 2, 0)
    caminhao.add(porta)
    // chassi, cabine (na frente = fundo do baú), vidro, faróis, rodas
    malha(new THREE.BoxGeometry(C + 1.6, 0.18, L * 0.45), new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.6 }), -0.75, -0.21, 0)
    const cabC = Math.min(1.65, Math.max(1.2, C * 0.22)), cabA = Math.min(A * 0.92, 2.15), cabL = L * 0.94
    const cabX = -C / 2 - cabC / 2 - 0.12
    const geoCab = new THREE.BoxGeometry(cabC, cabA, cabL)
    malha(geoCab, new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.35, metalness: 0.1 }), cabX, cabA / 2 - 0.12, 0)
    const bordaCab = new THREE.LineSegments(guarda(new THREE.EdgesGeometry(geoCab)), guarda(new THREE.LineBasicMaterial({ color: 0x64748b })))
    bordaCab.position.set(cabX, cabA / 2 - 0.12, 0)
    caminhao.add(bordaCab)
    malha(new THREE.BoxGeometry(0.08, cabA * 0.42, cabL * 0.86), new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.1, metalness: 0.8 }), cabX - cabC / 2 - 0.01, cabA * 0.62, 0, false)
    for (const z of [-cabL * 0.34, cabL * 0.34]) {
      malha(new THREE.BoxGeometry(0.06, 0.14, 0.26), new THREE.MeshBasicMaterial({ color: 0xfef08a }), cabX - cabC / 2 - 0.01, 0.18, z, false)
    }
    const geoPneu = guarda(new THREE.CylinderGeometry(0.42, 0.42, 0.26, 24)); geoPneu.rotateX(Math.PI / 2)
    const geoAro = guarda(new THREE.CylinderGeometry(0.23, 0.23, 0.28, 16)); geoAro.rotateX(Math.PI / 2)
    const matPneu = guarda(new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.85 }))
    const matAro = guarda(new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.6, roughness: 0.3 }))
    const eixo = (x: number) => {
      for (const z of [-L * 0.46, L * 0.46]) {
        const pn = new THREE.Mesh(geoPneu, matPneu); pn.position.set(x, -0.42, z); pn.castShadow = true
        const ar = new THREE.Mesh(geoAro, matAro); ar.position.set(x, -0.42, z)
        caminhao.add(pn, ar)
      }
    }
    eixo(cabX + 0.1)
    eixo(C * 0.28)
    if (C >= 7.5) eixo(C * 0.39)
    cena.add(caminhao)

    // caixas
    const grupos: THREE.Object3D[] = []
    const alvos: THREE.Mesh[] = []
    const geoCaixa = new Map<string, THREE.BufferGeometry>()
    const matPorCor = new Map<string, THREE.Material>()
    const matFita = guarda(new THREE.MeshBasicMaterial({ color: 0xf8fafc, transparent: true, opacity: 0.55 }))
    const matCinta = guarda(new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.45 }))
    const matBorda = guarda(new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.35 }))
    const folga = 0.006
    const geometria = (l: number, h: number, w: number, fardo: boolean) => {
      const chave = `${l}|${h}|${w}|${fardo}`
      let g = geoCaixa.get(chave)
      if (!g) {
        if (fardo) {
          g = new THREE.BoxGeometry(l, h, w, 2, 2, 2)
          const pos = g.attributes.position
          for (let i = 0; i < pos.count; i++) {
            const nx = pos.getX(i) / (l / 2), ny = pos.getY(i) / (h / 2), nz = pos.getZ(i) / (w / 2)
            const f = 1 - 0.045 * (nx * nx * ny * ny + ny * ny * nz * nz + nx * nx * nz * nz)
            pos.setXYZ(i, pos.getX(i) * f, pos.getY(i) * f, pos.getZ(i) * f)
          }
          g.computeVertexNormals()
        } else {
          g = new THREE.BoxGeometry(l, h, w)
        }
        geoCaixa.set(chave, guarda(g))
      }
      return g
    }
    const material = (cor: string, naDoca: boolean, fardo: boolean) => {
      const chave = `${cor}|${naDoca}|${fardo}`
      let mt = matPorCor.get(chave)
      if (!mt) {
        mt = guarda(new THREE.MeshStandardMaterial({
          color: naDoca ? cor : 0x9ca3af, roughness: fardo ? 0.28 : 0.65, metalness: fardo ? 0.08 : 0.05,
          transparent: !naDoca, opacity: naDoca ? 1 : 0.4,
        }))
        matPorCor.set(chave, mt)
      }
      return mt
    }
    arrumacao.posicionadas.forEach((p, i) => {
      const inf = info[p.id]
      const fardo = !!inf?.fardo
      const l = Math.max(m(p.dx) - folga, 0.02), h = Math.max(m(p.dy) - folga, 0.02), w = Math.max(m(p.dz) - folga, 0.02)
      const g = new THREE.Group()
      const geo = geometria(l, h, w, fardo)
      const corpo = new THREE.Mesh(geo, material(inf?.cor ?? '#10b981', p.naDoca, fardo))
      corpo.castShadow = p.naDoca
      corpo.receiveShadow = true
      corpo.userData = { id: p.id }
      g.add(corpo)
      alvos.push(corpo)
      if (fardo) {
        g.add(new THREE.Mesh(geometria(l * 0.16, h + 0.004, w + 0.004, false), matCinta))
      } else {
        const borda = new THREE.LineSegments(guarda(new THREE.EdgesGeometry(geo)), matBorda)
        g.add(borda)
        if (p.naDoca) {
          const fita = new THREE.Mesh(guarda(new THREE.PlaneGeometry(l * 0.96, Math.min(0.05, w * 0.18))), matFita)
          fita.rotation.x = -Math.PI / 2
          fita.position.y = h / 2 + 0.002
          g.add(fita)
        }
      }
      g.position.set(m(p.x + p.dx / 2) - C / 2, m(p.y + p.dy / 2), m(p.z + p.dz / 2) - L / 2)
      g.userData = { passo: i + 1 }
      cena.add(g)
      grupos.push(g)
    })

    // câmera
    const controles = new OrbitControls(camera, renderer.domElement)
    controles.enableDamping = true
    controles.dampingFactor = 0.07
    controles.maxPolarAngle = Math.PI / 2 - 0.02
    controles.minDistance = 1.5
    controles.maxDistance = Math.max(C, 6) * 4
    const posicionar = (c: Camera) => {
      const d = Math.max(C * 1.15, 5.5)
      controles.target.set(0, A * 0.45, 0)
      if (c === 'iso') camera.position.set(d * 0.78, d * 0.58, d * 0.85)
      if (c === 'lado') camera.position.set(0, A * 0.55, d * 1.15)
      if (c === 'porta') camera.position.set(d * 1.15, A * 0.65, 0)
      if (c === 'cima') camera.position.set(0, d * 1.35, 0.01)
      controles.update()
    }
    posicionar('iso')
    api.current = {
      camera: posicionar,
      passo: (n) => grupos.forEach((g) => { g.visible = (g.userData.passo as number) <= n }),
    }

    // mouse: realça e mostra a caixa
    const raio = new THREE.Raycaster()
    const ponteiro = new THREE.Vector2()
    let realce: THREE.Mesh | null = null
    const tirarRealce = () => {
      if (realce) (realce.material as THREE.MeshStandardMaterial).emissive.setHex(0x000000)
      realce = null
    }
    const aoMover = (ev: PointerEvent) => {
      const r = renderer.domElement.getBoundingClientRect()
      ponteiro.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1)
      raio.setFromCamera(ponteiro, camera)
      const hit = raio.intersectObjects(alvos.filter((a) => a.parent?.visible), false)[0]?.object as THREE.Mesh | undefined
      const d = dica.current
      if (!hit || !d) { tirarRealce(); if (d) d.style.display = 'none'; return }
      if (realce !== hit) {
        tirarRealce()
        // material é compartilhado entre caixas da mesma nota: clona só para a caixa realçada
        hit.material = (hit.material as THREE.MeshStandardMaterial).clone()
        lixo.push(hit.material as THREE.Material)
        realce = hit
        ;(hit.material as THREE.MeshStandardMaterial).emissive.setHex(0x333333)
      }
      const inf = info[hit.userData.id as number]
      ;(d.children[0] as HTMLElement).textContent = inf?.titulo ?? ''
      ;(d.children[1] as HTMLElement).textContent = inf?.detalhe ?? ''
      d.style.display = 'block'
      d.style.left = `${Math.min(ev.clientX - r.left + 14, r.width - 250)}px`
      d.style.top = `${Math.min(ev.clientY - r.top + 14, r.height - 70)}px`
    }
    const aoSair = () => { tirarRealce(); if (dica.current) dica.current.style.display = 'none' }
    renderer.domElement.addEventListener('pointermove', aoMover)
    renderer.domElement.addEventListener('pointerleave', aoSair)

    let quadro = 0
    let vivo = true
    const animar = () => {
      if (!vivo) return
      controles.update()
      renderer.render(cena, camera)
      quadro = requestAnimationFrame(animar)
    }
    animar()
    const obs = new ResizeObserver(() => {
      camera.aspect = el.clientWidth / el.clientHeight
      camera.updateProjectionMatrix()
      renderer.setSize(el.clientWidth, el.clientHeight)
    })
    obs.observe(el)

    return () => {
      vivo = false
      api.current = null
      cancelAnimationFrame(quadro)
      obs.disconnect()
      renderer.domElement.removeEventListener('pointermove', aoMover)
      renderer.domElement.removeEventListener('pointerleave', aoSair)
      controles.dispose()
      lixo.forEach((x) => x.dispose())
      renderer.dispose()
      renderer.forceContextLoss()   // libera o contexto WebGL já (o navegador limita quantos ficam abertos)
      el.removeChild(renderer.domElement)
    }
  }, [bau, arrumacao, info, escuro])

  // passo a passo (opcional): mostra as caixas na ordem em que entram no baú
  useEffect(() => { api.current?.passo(passoAberto ? passo : total) }, [passo, passoAberto, total])
  useEffect(() => {
    if (!tocando) return
    const intervalo = Math.max(25, Math.min(180, Math.floor(6000 / Math.max(total, 1))))
    const t = setInterval(() => {
      setPasso((n) => {
        if (n >= total) { setTocando(false); return n }
        return n + 1
      })
    }, intervalo)
    return () => clearInterval(t)
  }, [tocando, total])

  const BOTAO = 'px-2.5 py-1.5 rounded-lg text-xs font-medium transition'
  return (
    <div className="relative w-full h-[480px] rounded-xl overflow-hidden border border-surface-border bg-gradient-to-b from-slate-200 to-slate-300 dark:from-zinc-900 dark:to-zinc-950 touch-none select-none">
      <div ref={ref} className="absolute inset-0" />
      <div className="absolute top-3 left-3 flex flex-wrap gap-1 bg-white/85 dark:bg-zinc-900/85 backdrop-blur p-1 rounded-xl border border-surface-border shadow-sm">
        {([['iso', 'Isométrica'], ['lado', 'Lateral'], ['porta', 'Porta'], ['cima', 'De cima']] as const).map(([c, r]) => (
          <button key={c} onClick={() => { setCam(c); api.current?.camera(c) }}
            className={`${BOTAO} ${cam === c ? 'bg-blue-600 text-white font-semibold' : 'text-ink-muted hover:bg-surface-elev'}`}>{r}</button>
        ))}
      </div>
      <div ref={dica} style={{ display: 'none' }}
        className="absolute z-10 pointer-events-none bg-zinc-900/95 text-white px-3 py-2 rounded-xl shadow-xl border border-zinc-700 text-xs max-w-[240px]">
        <div className="font-bold text-sm text-blue-300" />
        <div className="text-zinc-300 whitespace-pre-line" />
      </div>
      <div className="absolute bottom-3 left-3 right-3 flex items-center gap-3 bg-white/90 dark:bg-zinc-900/90 backdrop-blur border border-surface-border rounded-xl px-3 py-2 shadow">
        {!passoAberto ? (
          <button onClick={() => { setPassoAberto(true); setPasso(0); setTocando(true) }} className={`${BOTAO} bg-blue-600 text-white font-semibold`}>
            ▶ Passo a passo
          </button>
        ) : (
          <>
            <button onClick={() => { if (passo >= total) setPasso(0); setTocando((t) => !t) }} className={`${BOTAO} bg-blue-600 text-white font-semibold w-20`}>
              {tocando ? '⏸ Pausar' : '▶ Animar'}
            </button>
            <input type="range" min={0} max={total} value={passo} onChange={(e) => { setTocando(false); setPasso(Number(e.target.value)) }} className="flex-1 accent-blue-600" />
            <span className="text-xs tabular-nums text-ink-muted whitespace-nowrap">{passo} / {total}</span>
            <button onClick={() => { setTocando(false); setPassoAberto(false) }} className={`${BOTAO} text-ink-muted hover:bg-surface-elev`}>Mostrar tudo</button>
          </>
        )}
        {!passoAberto && <span className="text-[11px] text-ink-subtle">arraste para girar · role para aproximar · botão direito para mover</span>}
      </div>
    </div>
  )
}
