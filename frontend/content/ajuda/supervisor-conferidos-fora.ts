import type { AjudaTela } from './tipos'

export const supervisorConferidosFora: AjudaTela = {
  chave: 'supervisor-conferidos-fora',
  titulo: 'Conferidos fora do Separa',
  menu: 'Gestão → Conferidos fora',
  rota: '/supervisor/conferidos-fora',
  perfis: ['supervisor_patio', 'admin'],
  resumo:
    'Tira de Vendas e do Pátio as notas e pedidos que o galpão conferiu sem o Separa. A situação "Conferido fora do Separa" (cinza-azulado) existe só no Separa: o Senior não tem e não é avisado.',
  passos: [
    'Abra Gestão → Conferidos fora.',
    'Digite o número da NF ou do pedido e, se quiser, o motivo. Toque em "Procurar".',
    'Confira a situação do documento e toque em "Marcar conferido fora". Confirme.',
    'Para várias notas de uma vez, toque em "Colar lista", cole os números (ou abra o .txt) e toque em "Buscar". O que está Pendente, Selecionado ou Atribuído já vem marcado. Toque em "Marcar … como conferidos fora" e confirme.',
    'Na fila do Pátio e na tela da sequência também dá: marque os documentos e toque em "Conferido fora do Separa" na barra de baixo.',
    'O documento sai das filas e aparece na lista "Conferidos fora".',
    'Se marcou errado, toque em "Desfazer" na linha: o documento volta para a situação em que estava.',
  ],
  elementos: [
    {
      nome: 'Marcar conferido fora',
      descricao:
        'Vale para documento Pendente, Selecionado ou Atribuído. Atribuído só se o conferente ainda não abriu nenhum volume: com volume a conferência já começou no Separa, e o caminho é terminar ou marcar Não conforme.',
    },
    {
      nome: 'Conferidos fora',
      descricao:
        'Quando foi marcado e por quem, em que situação estava, conferente, sequência, transportadora, quantidade de itens e o motivo.',
    },
    {
      nome: 'Desfazer',
      descricao:
        'Volta o documento para a situação anterior (Pendente, Selecionado ou Atribuído). Se a sequência já estava concluída, ela reabre.',
    },
    { nome: 'Histórico', descricao: 'Mostra quem marcou, quando, o motivo e quem desfez.' },
  ],
  situacoes: [
    {
      quando: 'A sequência ficou "Concluída" depois de marcar',
      oQueFazer:
        'É o esperado: conferido fora conta como finalizado, igual a Conferido. Se desfizer, a sequência reabre.',
    },
    {
      quando: '"já tem volume aberto no Separa"',
      oQueFazer:
        'O conferente já começou no Separa. Peça para ele terminar ou marcar Não conforme.',
    },
    {
      quando: 'A nota sumiu da lista',
      oQueFazer:
        'Quando a nota entra num embarque no Senior, ela passa para Embarcados com o selo "Conferido fora". Se for cancelada no Senior, vai para Cancelados.',
    },
    {
      quando: 'O conferente abriu a nota e a tela ficou vermelha',
      oQueFazer: 'A nota foi marcada como conferida fora. Ele não deve conferir; se foi engano, desfaça aqui.',
    },
  ],
  dicas: [
    'A etiqueta de volume não sai pelo Separa para essas notas: o Separa não tem os volumes delas.',
    'Essas notas não entram no Desempenho dos conferentes.',
    'Para nota que vai ser devolvida, use Gestão → Devoluções.',
  ],
  relacionadas: ['supervisor-patio', 'supervisor-devolucoes', 'supervisor-embarcados'],
}
