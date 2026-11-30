import type { AjudaTela } from './tipos'

export const supervisorEmbarqueRomaneio: AjudaTela = {
  chave: 'supervisor-embarque-romaneio',
  titulo: 'Romaneio do embarque',
  menu: 'Embarques → número do embarque → Romaneio',
  rota: '/supervisor/embarques/[id]/romaneio',
  perfis: ['embarcador', 'supervisor_patio', 'admin'],
  resumo:
    'Página para imprimir a lista do embarque: transportadora, placa, motorista e uma linha por nota com as caixas bipadas e as esperadas. É o romaneio do Separa, usado enquanto o relatório oficial do Senior não sai pelo sistema.',
  capturas: [
    { src: '/manual/supervisor-embarque-romaneio.png', legenda: 'Romaneio do embarque: notas, volumes bipados × esperados, situação e assinaturas.' },
  ],
  passos: [
    'Confira os dados do alto: transportadora, placa, motorista e horários.',
    'Toque em "Imprimir".',
    'Colha as assinaturas do responsável pelo embarque e do motorista.',
  ],
  elementos: [
    { nome: 'Situação', descricao: 'OK, FALTA ou SOBRA, comparando as caixas bipadas com as esperadas.' },
    { nome: 'Divergências no fechamento', descricao: 'O que estava diferente quando o embarque foi fechado.' },
  ],
  relacionadas: ['supervisor-embarque', 'supervisor-embarques'],
}
