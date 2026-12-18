import { create } from 'zustand'
import * as SecureStore from 'expo-secure-store'

export type Perfil =
  | 'conferente'
  | 'supervisor_vendas'
  | 'supervisor_patio'
  | 'admin'
  | 'embarcador'  // confere volumes no embarque (2026-11-28)
  | 'etiquetador' // congelado

export interface User {
  id: number
  username: string
  perfil: Perfil
}

interface AuthStore {
  token: string | null
  user: User | null
  hydrated: boolean
  /** Recado para a tela de login (ex.: a sessão venceu) — some ao entrar de novo. */
  aviso: string | null
  hydrate: () => Promise<void>
  setAuth: (access: string, refresh: string, user: User) => Promise<void>
  logout: () => Promise<void>
  /** A sessão não vale mais (o login vence de tempos em tempos): limpa tudo e deixa o
   *  recado para a tela de login. Quem chama é o cliente da API (lib/api.ts). */
  expirar: () => Promise<void>
}

async function apagarSessao() {
  await SecureStore.deleteItemAsync('access_token')
  await SecureStore.deleteItemAsync('refresh_token')
  await SecureStore.deleteItemAsync('user')
}

export const AVISO_SESSAO_EXPIRADA = 'Seu login venceu. Entre de novo para continuar — o que já foi conferido está guardado.'

// A tela de login avisa quando está na frente (useFocusEffect). O cliente da API consulta antes
// de navegar: uma resposta 401 atrasada não pode remontar o login e apagar o que a pessoa digita.
let loginNaFrente = false
export function marcarLoginNaFrente(v: boolean) {
  loginNaFrente = v
}
export function loginEstaNaFrente() {
  return loginNaFrente
}

export const useAuthStore = create<AuthStore>((set, get) => ({
  token: null,
  user: null,
  hydrated: false,
  aviso: null,

  hydrate: async () => {
    try {
      const token = await SecureStore.getItemAsync('access_token')
      const raw = await SecureStore.getItemAsync('user')
      const user = raw ? (JSON.parse(raw) as User) : null
      set({ token, user, hydrated: true })
    } catch {
      set({ token: null, user: null, hydrated: true })
    }
  },

  setAuth: async (access, refresh, user) => {
    await SecureStore.setItemAsync('access_token', access)
    await SecureStore.setItemAsync('refresh_token', refresh)
    await SecureStore.setItemAsync('user', JSON.stringify(user))
    set({ token: access, user, aviso: null })
  },

  logout: async () => {
    await apagarSessao()
    set({ token: null, user: null, aviso: null })
  },

  expirar: async () => {
    // primeiro a memória: as telas param de se achar logadas mesmo se o SecureStore falhar.
    // O recado é só para quem tinha sessão: tela antiga que sobrou depois do Sair não ganha
    // "seu login venceu" (e quem já tem o recado continua com ele).
    const tinhaSessao = !!get().user || !!get().token
    set({ token: null, user: null, aviso: tinhaSessao ? AVISO_SESSAO_EXPIRADA : get().aviso })
    try {
      await apagarSessao()
    } catch {
      // sem sessão na memória o app já vai para o login; o que sobrou no aparelho não renova
    }
  },
}))
