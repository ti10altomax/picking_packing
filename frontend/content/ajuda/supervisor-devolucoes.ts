import type { AjudaTela } from './tipos'

export const supervisorDevolucoes: AjudaTela = {
  chave: 'supervisor-devolucoes',
  titulo: 'Devoluções',
  menu: 'Gestão → Devoluções',
  rota: '/supervisor/devolucoes',
  perfis: ['supervisor_vendas', 'supervisor_patio', 'admin'],
  resumo:
    'Marca as notas que vão ser devolvidas, para a conferência parar. A situação Devolução (rosa) existe só no Separa: o Senior não tem e não é avisado.',
  passos: [
    'Abra Gestão → Devoluções.',
    'Em "Marcar uma nota para devolução", digite o número da NF ou do pedido e, se quiser, o motivo. Toque em "Procurar".',
    'Confira a situação do documento e toque em "Marcar devolução". Confirme.',
    'O documento sai das filas (Vendas, Pátio, sequência, Conferidos) e aparece na lista "Em devolução".',
    'Se marcou errado, toque em "Desfazer" na linha: o documento volta para a situação em que estava.',
  ],
  elementos: [
    {
      nome: 'Marcar devolução',
      descricao:
        'Vale para documento Pendente, Selecionado, Atribuído, Em conferência, Aguardando fechamento, Conferido ou Não conforme. Cancelado e Embarcado não podem.',
    },
    {
      nome: 'Em devolução',
      descricao:
        'Quando foi marcada e por quem, em que situação estava, conferente, sequência, quantidade de itens e o motivo.',
    },
    {
      nome: 'Desfazer',
      descricao:
        'Volta o documento para a situação anterior (a que aparece em "estava"). Se ele estava com um conferente, volta para o mesmo conferente; a sequência reabre se tinha sido concluída.',
    },
    {
      nome: 'Histórico',
      descricao: 'Linha do tempo do documento: "Marcado para devolução" e "Devolução desfeita" aparecem com o motivo.',
    },
  ],
  situacoes: [
    {
      quando: 'O conferente já estava conferindo a nota.',
      oQueFazer:
        'A tela dele vira um bloqueio "Nota para devolução" com o motivo, e nenhuma leitura passa. As caixas e as quantidades ficam guardadas — combine com ele o que fazer com a mercadoria.',
    },
    {
      quando: 'A nota já estava conferida, com etiqueta impressa.',
      oQueFazer:
        'Ela sai de Conferidos e não imprime mais etiqueta. As etiquetas já coladas nas caixas precisam ser retiradas à mão.',
    },
    {
      quando: 'Procurei o número e apareceu "não pode ir para devolução".',
      oQueFazer: 'O documento está Cancelado ou Embarcado. Essas situações vêm do Senior e não mudam por aqui.',
    },
    {
      quando: 'A devolução foi cancelada e a nota vai sair normalmente.',
      oQueFazer: 'Toque em "Desfazer". O documento volta para onde estava e segue o fluxo normal.',
    },
  ],
  dicas: [
    'Nada é gravado no Senior: se a nota também precisa de alguma ação lá (cancelamento, nota de devolução), faça no Senior como sempre.',
    'Enquanto está em devolução o Separa não acompanha a nota no Senior (cancelamento, embarque). Ao desfazer, volta a acompanhar.',
  ],
  relacionadas: ['supervisor-cancelados', 'supervisor-conferidos', 'supervisor-sequencia', 'supervisor-nao-conformes'],
}
