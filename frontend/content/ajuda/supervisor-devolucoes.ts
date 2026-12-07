import type { AjudaTela } from './tipos'

export const supervisorDevolucoes: AjudaTela = {
  chave: 'supervisor-devolucoes',
  titulo: 'Devoluções',
  menu: 'Gestão → Devoluções',
  rota: '/supervisor/devolucoes',
  perfis: ['supervisor_vendas', 'supervisor_patio', 'admin'],
  resumo:
    'Marca as notas que vão ser devolvidas: a conferência para e as caixas e fardos de OP da nota ficam livres para entrar em outra nota. Vale também para a nota que já saiu no caminhão e voltou. A situação Devolução (rosa) existe só no Separa: o Senior não tem e não é avisado.',
  passos: [
    'Abra Gestão → Devoluções.',
    'Em "Marcar uma nota para devolução", digite o número da NF ou do pedido e, se quiser, o motivo. Toque em "Procurar".',
    'Confira a situação do documento e toque em "Marcar devolução". Confirme.',
    'O documento sai das filas (Vendas, Pátio, sequência, Conferidos, Embarcados) e aparece na lista "Em devolução".',
    'A partir daí, as OPs que tinham sido lidas nessa nota podem ser lidas em outra nota.',
    'Se marcou errado, toque em "Desfazer" na linha: o documento volta para a situação em que estava.',
  ],
  elementos: [
    {
      nome: 'Marcar devolução',
      descricao:
        'Vale para documento Pendente, Selecionado, Atribuído, Em conferência, Aguardando fechamento, Conferido, Não conforme ou Embarcado. Cancelado não pode (e não precisa: a OP de nota cancelada já fica livre).',
    },
    {
      nome: 'Em devolução',
      descricao:
        'Quando foi marcada e por quem, em que situação estava, conferente, sequência, quantidade de itens e o motivo.',
    },
    {
      nome: 'Desfazer',
      descricao:
        'Volta o documento para a situação anterior (a que aparece em "estava"). Se ele estava com um conferente, volta para o mesmo conferente; a sequência reabre se tinha sido concluída. Nota que estava Embarcada volta para Embarcados com o mesmo embarque. Não desfaz se alguma OP da nota já foi lida em outra nota.',
    },
    {
      nome: 'Histórico',
      descricao:
        'Linha do tempo do documento: "Marcado para devolução" (com o motivo e quantas OPs ficaram livres) e "Devolução desfeita".',
    },
  ],
  situacoes: [
    {
      quando: 'O conferente bipa uma OP e aparece "Esta OP já foi lida no documento N", mas a mercadoria da nota N voltou.',
      oQueFazer:
        'Marque a nota N aqui em Devoluções. Na hora a OP fica livre e o conferente pode bipar de novo. Se a nota N foi cancelada no Senior, não precisa marcar: ela vira Cancelada sozinha e a OP também fica livre.',
    },
    {
      quando: 'A nota já saiu no caminhão e voltou.',
      oQueFazer:
        'Procure o número e marque a devolução normalmente, mesmo estando Embarcada. Ela sai de Embarcados; o embarque (número, placa, motorista) continua guardado no Histórico.',
    },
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
      quando: 'Toquei em "Desfazer" e apareceu "a OP N desta nota já foi lida no documento M".',
      oQueFazer:
        'A caixa dessa OP já está em outra nota, então a devolução não pode ser desfeita. Se foi engano, o conferente da nota M desfaz a OP lá ("Desfazer OP" no volume) e você tenta de novo. Se a mercadoria foi mesmo para a nota M, deixe esta nota em devolução.',
    },
    {
      quando: 'Procurei o número e apareceu "não pode ir para devolução".',
      oQueFazer: 'O documento está Cancelado ou foi marcado como Conferido fora do Separa. A OP de nota cancelada já fica livre sozinha.',
    },
    {
      quando: 'A devolução foi cancelada e a nota vai sair normalmente.',
      oQueFazer: 'Toque em "Desfazer". O documento volta para onde estava e segue o fluxo normal.',
    },
  ],
  dicas: [
    'Nada é gravado no Senior: se a nota também precisa de alguma ação lá (cancelamento, nota de devolução), faça no Senior como sempre.',
    'Enquanto está em devolução o Separa não acompanha a nota no Senior (cancelamento, embarque). Ao desfazer, volta a acompanhar.',
    'A nota devolvida continua mostrando os volumes que tinha, para consulta. A mesma OP pode aparecer nela e na nota nova: vale a da nota nova.',
  ],
  relacionadas: ['supervisor-cancelados', 'supervisor-conferidos', 'supervisor-embarcados', 'supervisor-sequencia', 'supervisor-nao-conformes'],
}
