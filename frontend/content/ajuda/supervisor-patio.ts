import type { AjudaTela } from './tipos'

export const supervisorPatio: AjudaTela = {
  chave: 'supervisor-patio',
  titulo: 'Pátio — fila e sequências',
  menu: 'Pátio',
  rota: '/supervisor/patio',
  perfis: ['supervisor_patio', 'admin'],
  resumo:
    'Tela inicial do Sup. Pátio. Em cima ficam as sequências em aberto; embaixo, os documentos que o Sup. Vendas enviou para separação e ainda não estão em nenhuma sequência. Aqui você monta as sequências.',
  capturas: [
    {
      src: '/manual/supervisor-patio.png',
      legenda: 'Sequências em aberto e "Pedidos aguardando sequência", agrupados por transportadora.',
    },
  ],
  passos: [
    'Veja em "Pedidos aguardando sequência" os documentos Selecionados que ainda não têm sequência.',
    'Use a busca "Buscar por número ou cliente" para achar um documento específico.',
    'Marque os documentos que vão juntos. A caixa do topo da lista marca todos os que estão na tela.',
    'Na barra que aparece embaixo, escolha o destino: "Nova sequência" ou uma sequência já aberta. Em "Nova sequência" aparece um campo de nome (opcional): escreva, por exemplo, o nome da aba da planilha que vocês usam, para achar a sequência pelos dois lados. Dá para mudar depois na tela da sequência.',
    'Toque em "Criar sequência" (ou "Adicionar à sequência"). Ao criar uma nova, a tela da sequência abre sozinha.',
    'Para dar andamento, toque no card da sequência e atribua os pedidos a um conferente.',
    'Recebeu a relação das notas pronta? Toque em "Colar lista", cole os números (separados por vírgula ou um por linha; "151281-151290" vale pelo intervalo inteiro) ou toque em "Abrir arquivo .txt", e depois em "Buscar". O que está aguardando sequência já vem marcado: escolha o destino no rodapé e toque em "Enviar para a sequência".',
  ],
  elementos: [
    {
      nome: 'Conferido fora do Separa',
      descricao:
        'Botão da barra de baixo, para Sup. Pátio e admin: marca os documentos escolhidos como já conferidos fora do Separa. Eles saem da tela e contam como finalizados na sequência. Para desfazer, use Gestão → Conferidos fora.',
    },
    {
      nome: 'Devolver para Vendas',
      descricao:
        'Botão da barra de baixo, para Sup. Pátio e admin: os documentos escolhidos voltam a Pendente na tela de Vendas (enviados por engano, nota que vai esperar). Para entrarem de novo, o Sup. Vendas envia outra vez. Fica no Histórico como "Devolvido para Vendas".',
    },
    {
      nome: 'Cabeçalho da transportadora',
      descricao:
        'A fila vem agrupada por transportadora, começando pela que tem mais documentos. À direita aparece a quantidade. Documentos sem transportadora ficam em "Sem transportadora".',
    },
    {
      nome: 'NF e Entrega / Retira',
      descricao: 'Selos ao lado do número: NF indica nota fiscal; Entrega ou Retira indica o frete do documento.',
    },
    {
      nome: 'Aberta (laranja)',
      descricao: 'Sequência criada, sem nenhum pedido em conferência ainda.',
    },
    {
      nome: 'Em andamento (azul)',
      descricao: 'Sequência com pedido sendo conferido ou ainda pendente.',
    },
    {
      nome: 'Concluída (verde)',
      descricao:
        'Todos os documentos da sequência terminaram. Ela sai da lista desta tela, menos quando ficou documento em Não conforme (veja o próximo item).',
    },
    {
      nome: 'Concluída com pendência (vermelho)',
      descricao:
        'O Não conforme conta como terminado, então a sequência conclui com ele parado. Nesse caso o cartão continua na lista, em vermelho, com "N não conforme(s) · pendente há …" (contado do não conforme mais antigo). Resolva em Gestão → Não conformes: Retomar conferência ou Soltar na sequência reabre a sequência; Cancelar tira a pendência. Uma sequência ainda aberta com não conforme mostra a mesma linha, sem o vermelho no cartão.',
    },
    {
      nome: 'Contagens do card',
      descricao:
        '"pedido(s)" é o total da sequência; "sem conferente" são os que ainda não têm conferente; "finalizado(s)" são os que já terminaram.',
    },
    {
      nome: 'Carregar mais',
      descricao: 'Aparece quando a fila tem mais documentos do que cabem na tela. Mostra quantos faltam.',
    },
    {
      nome: 'Atualizar',
      descricao: 'Recarrega sequências e fila. Use quando o Sup. Vendas acabou de enviar documentos.',
    },
    {
      nome: 'Relatório do e-commerce',
      descricao:
        'Só aparece para quem enxerga a empresa do e-commerce. Abre a lista das notas livres do e-commerce agrupadas por produto, do que tem mais peças para o que tem menos, para imprimir e entregar ao conferente.',
    },
    {
      nome: 'Colar lista',
      descricao:
        'Abre a caixa para colar a relação de notas (ou abrir um .txt) e mandar tudo de uma vez para uma sequência. Aceita números separados por vírgula, ponto e vírgula, espaço ou um por linha, e intervalos com traço ("151281-151290" vira os dez números). O resultado vem em "Prontas para a sequência" (já marcadas), "Já em outra etapa" (com o botão Ver — inclui o que ainda está Pendente em Vendas) e "Não encontradas". Diferente de Vendas, aqui o Senior não é consultado: o Pátio só sequencia o que já foi selecionado.',
    },
  ],
  situacoes: [
    {
      quando: 'Cartão de sequência com "N aguardando a etiqueta do marketplace".',
      oQueFazer:
        'São notas do e-commerce que entraram sozinhas na sequência do dia. Elas só podem ser conferidas depois que o Separa baixar a etiqueta do marketplace. Abra a sequência para ver em que ponto cada uma está.',
    },
    {
      quando: 'Um documento sumiu da fila ou aparece como "Embarcado" dentro da sequência.',
      oQueFazer: 'A nota dele entrou num embarque no Senior antes de ser conferida. Ele sai da fila sozinho e passa a contar como finalizado na sequência. Veja em Gestão → Embarcados, filtro "Sem conferência".',
    },
    {
      quando: '"Nenhuma sequência em aberto — selecione pedidos abaixo e crie a primeira."',
      oQueFazer: 'Marque documentos na fila e toque em "Criar sequência".',
    },
    {
      quando: '"Nenhum pedido aguardando sequência."',
      oQueFazer: 'Não há documentos Selecionados livres. Peça ao Sup. Vendas para enviar mais para separação.',
    },
    {
      quando: 'Mensagem "N pedido(s) adicionados à sequência · M ignorado(s)"',
      oQueFazer:
        'Os ignorados não puderam entrar, por exemplo porque já estavam em outra sequência. Toque em "Atualizar" e confira a fila.',
    },
    {
      quando: '"Erro ao montar a sequência"',
      oQueFazer: 'Toque em "Atualizar" e tente de novo. Se repetir, avise a TI.',
    },
  ],
  dicas: [
    'Documentos da mesma transportadora ficam juntos na fila. Marque o grupo inteiro para montar uma sequência por transportadora.',
    'Os documentos de uma sequência só podem ser conferidos pelo conferente na ordem das sequências: a mais antiga primeiro.',
  ],
  relacionadas: ['supervisor-conferidos-fora', 'supervisor-sequencia', 'supervisor-patio-ecommerce', 'supervisor-vendas', 'supervisor-separadores', 'supervisor-embarcados', 'conferencia'],
}
