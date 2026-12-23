import { useRef, useState } from 'react'
import { ActivityIndicator, Modal, Pressable, Text, TextInput, Vibration, View } from 'react-native'
import { authApi, type DesafioDoisFatores, type TokensLogin } from '@/lib/api'

/** Segunda etapa do login no coletor (2026-12-23): o código de 6 dígitos do aplicativo
 *  autenticador. Só admin e supervisores, e só com os dois fatores ligados no servidor.
 *
 *  Como no web, os seis quadrinhos só desenham o que UM campo de texto invisível tem: colar os
 *  6 de uma vez, apagar de trás para frente e o código sugerido pelo teclado funcionam sem
 *  tratar tecla por tecla.
 *
 *  O PRIMEIRO acesso (ler o QR Code) é feito no computador: aqui o celular é o próprio leitor,
 *  não dá para apontá-lo para a tela dele mesmo. Etapa `cadastrar` → só o recado.
 */

const TAMANHO = 6
const soDigitos = (t: string) => t.replace(/\D/g, '')

type Props = {
  desafio: DesafioDoisFatores
  onEntrar: (tokens: TokensLogin) => void
  onVoltar: (mensagem?: string) => void
}

type RespostaErro = { response?: { data?: { erro?: string; codigo?: string; tentativas_restantes?: number } } }

export function DoisFatoresJanela({ desafio, onEntrar, onVoltar }: Props) {
  const cadastro = desafio.dois_fatores === 'cadastrar'
  const [valor, setValor] = useState('')
  const [estado, setEstado] = useState<'normal' | 'enviando' | 'erro' | 'ok'>('normal')
  const [erro, setErro] = useState('')
  const [focado, setFocado] = useState(false)
  const campo = useRef<TextInput>(null)
  const enviando = useRef(false)   // guarda na hora: o estado do React chega um instante depois
  const ocupado = estado === 'enviando' || estado === 'ok'

  async function enviar(codigo: string) {
    if (enviando.current || codigo.length !== TAMANHO) return
    enviando.current = true
    setErro('')
    setEstado('enviando')
    try {
      const tokens = await authApi.verificarCodigo(desafio.desafio, codigo)
      setEstado('ok')
      setTimeout(() => onEntrar(tokens), 350)
      return
    } catch (e) {
      const dados = (e as RespostaErro).response?.data
      Vibration.vibrate(120)
      if (!(e as RespostaErro).response) {
        setErro('Sem resposta do servidor. Confira a rede e toque em Confirmar.')
        setEstado('erro')
      } else if (dados?.codigo === 'desafio_vencido' || dados?.codigo === 'bloqueado') {
        onVoltar(dados.erro)
        return
      } else {
        const restam = dados?.tentativas_restantes
        setErro(
          (dados?.erro ?? 'Não foi possível conferir o código. Tente de novo.') +
          (restam !== undefined && restam <= 2 ? (restam === 1 ? ' Resta 1 tentativa.' : ` Restam ${restam} tentativas.`) : ''),
        )
        setValor('')
        setEstado('erro')
      }
    } finally {
      enviando.current = false
    }
    setTimeout(() => campo.current?.focus(), 50)
  }

  function mudar(texto: string) {
    // colado com mais de 6 dígitos (ou "123 456"): valem os 6 primeiros dígitos
    const novo = soDigitos(texto).slice(0, TAMANHO)
    if (novo === valor) return
    setValor(novo)
    if (estado === 'erro') { setEstado('normal'); if (novo) setErro('') }
    if (novo.length === TAMANHO) enviar(novo)
  }

  const ativo = focado && !ocupado ? Math.min(valor.length, TAMANHO - 1) : -1

  return (
    <Modal
      visible
      transparent
      animationType="fade"
      statusBarTranslucent
      onRequestClose={() => { if (!enviando.current) onVoltar() }}
      onShow={() => setTimeout(() => campo.current?.focus(), 150)}   // autoFocus dentro de Modal falha no Android
    >
      <View className="flex-1 items-center justify-center px-4" style={{ backgroundColor: 'rgba(0,0,0,0.72)' }}>
        <View
          className="w-full max-w-sm rounded-3xl border border-white/15 p-6"
          style={{ backgroundColor: '#18181b', elevation: 12 }}
        >
          <View className="items-center">
            <View
              className="w-14 h-14 rounded-2xl items-center justify-center border border-white/20"
              style={{ backgroundColor: estado === 'ok' ? 'rgba(16,185,129,0.25)' : 'rgba(56,189,248,0.18)' }}
            >
              <Text style={{ fontSize: 26 }}>{estado === 'ok' ? '✓' : '🔒'}</Text>
            </View>
            <Text className="text-white text-xl font-semibold mt-4 text-center">
              {cadastro ? 'Falta cadastrar o celular' : 'Verificação em duas etapas'}
            </Text>
            <Text className="text-white/65 text-sm mt-1.5 text-center leading-5">
              {cadastro
                ? 'Este usuário entra com a senha e com um código do aplicativo autenticador. O primeiro acesso é pelo computador: entre lá uma vez, leia o QR Code com o celular e depois volte aqui.'
                : 'Abra o aplicativo autenticador e digite o código de 6 dígitos do Separa.'}
            </Text>
          </View>

          {!cadastro && (
            <>
              <View className="mt-6">
                <View pointerEvents="none" className="flex-row items-center" style={{ gap: 6 }}>
                  {Array.from({ length: TAMANHO }, (_, i) => {
                    const digito = valor[i] ?? ''
                    const noFoco = i === ativo
                    const borda =
                      estado === 'erro' ? 'rgba(248,113,113,0.8)'
                      : estado === 'ok' ? 'rgba(52,211,153,0.8)'
                      : noFoco ? 'rgba(255,255,255,0.85)'
                      : digito ? 'rgba(255,255,255,0.4)' : 'rgba(255,255,255,0.2)'
                    const fundo =
                      estado === 'erro' ? 'rgba(239,68,68,0.12)'
                      : estado === 'ok' ? 'rgba(16,185,129,0.15)'
                      : noFoco ? 'rgba(255,255,255,0.14)' : 'rgba(255,255,255,0.06)'
                    return (
                      <View key={i} className="flex-row items-center" style={{ flex: 1, gap: 6 }}>
                        {i === TAMANHO / 2 && <View style={{ width: 8, height: 2, borderRadius: 1, backgroundColor: 'rgba(255,255,255,0.3)' }} />}
                        <View
                          className="items-center justify-center rounded-xl"
                          style={{ flex: 1, height: 56, borderWidth: noFoco ? 2 : 1, borderColor: borda, backgroundColor: fundo, opacity: estado === 'enviando' ? 0.6 : 1 }}
                        >
                          <Text style={{ color: '#fff', fontSize: 26, fontWeight: '600', fontVariant: ['tabular-nums'] }}>{digito}</Text>
                        </View>
                      </View>
                    )
                  })}
                </View>
                <TextInput
                  ref={campo}
                  value={valor}
                  onChangeText={mudar}
                  onFocus={() => setFocado(true)}
                  onBlur={() => setFocado(false)}
                  onSubmitEditing={() => enviar(valor)}
                  editable={!ocupado}
                  keyboardType="number-pad"
                  autoComplete="one-time-code"
                  textContentType="oneTimeCode"
                  importantForAutofill="yes"
                  autoCorrect={false}
                  caretHidden
                  selectionColor="transparent"
                  accessibilityLabel="Código de verificação de 6 dígitos"
                  // por cima dos quadrinhos, com o texto invisível: tocar em qualquer um abre o
                  // teclado, e segurar o dedo oferece Colar
                  style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, color: 'transparent', fontSize: 16 }}
                />
              </View>

              <View style={{ minHeight: 44 }} className="mt-3 justify-center">
                {erro ? (
                  <View className="rounded-xl px-3 py-2.5 border" style={{ backgroundColor: 'rgba(239,68,68,0.18)', borderColor: 'rgba(248,113,113,0.4)' }}>
                    <Text className="text-red-200 text-sm">{erro}</Text>
                  </View>
                ) : estado === 'ok' ? (
                  <Text className="text-emerald-300 text-sm text-center">Código certo. Entrando…</Text>
                ) : (
                  <Text className="text-white/45 text-xs text-center">O código muda a cada 30 segundos.</Text>
                )}
              </View>

              <Pressable
                onPress={() => enviar(valor)}
                disabled={ocupado || valor.length !== TAMANHO}
                className={`h-12 rounded-xl items-center justify-center mt-2 active:opacity-80 ${ocupado || valor.length !== TAMANHO ? 'opacity-40' : ''}`}
                style={{ backgroundColor: '#ffffff' }}
              >
                {estado === 'enviando'
                  ? <ActivityIndicator color="#18181b" />
                  : <Text className="font-bold text-base text-zinc-900">Confirmar</Text>}
              </Pressable>
            </>
          )}

          <Pressable
            onPress={() => onVoltar()}
            disabled={ocupado}
            className={`h-11 rounded-xl items-center justify-center active:opacity-70 ${cadastro ? 'mt-6' : 'mt-2'}`}
            style={cadastro ? { backgroundColor: '#ffffff' } : undefined}
          >
            <Text className={cadastro ? 'font-bold text-base text-zinc-900' : 'text-white/60 text-sm'}>
              {cadastro ? 'Entendi' : '← Voltar para usuário e senha'}
            </Text>
          </Pressable>
        </View>
      </View>
    </Modal>
  )
}
