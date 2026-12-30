import type { AjudaTela } from './tipos'

export const conferencia: AjudaTela = {
  chave: 'conferencia',
  titulo: 'Atribuídos a mim',
  rota: '/conferencia',
  perfis: ['conferente'],
  resumo:
    'Lista dos pedidos e notas fiscais que você vai conferir. É a primeira tela do conferente: dela você abre um documento ou pega o próximo da sequência.',
  capturas: [
    {
      src: '/manual/conferencia.png',
      legenda: 'Lista no coletor, com a barra de bipagem da nota e os documentos disponíveis.',
      mobile: true,
    },
    {
      src: '/manual/coletor-lista-cancelado.png',
      legenda: 'Nota cancelada no Senior: ela some da lista e, se for bipada, aparece "Documento cancelado no Senior".',
      mobile: true,
    },
  ],
  passos: [
    'Confira o número da sequência no badge ao lado do título.',
    'Para abrir um documento seu, toque no cartão ou bipe a nota na barra "Bipe a nota para pegar…".',
    'Para pegar um documento novo, bipe a chave do DANFE ou digite o número da NF ou do pedido na mesma barra.',
    'Ou toque num cartão da seção "Disponíveis na sequência N".',
    'Na tela que abrir, siga a conferência por bipagem.',
    'Ao terminar, volte para esta lista e pegue o próximo.',
    'No e-commerce: escolha o marketplace, a família e a marca nos botões de "Notas do e-commerce" e toque na nota que vai conferir. Ao voltar, a lista continua no mesmo filtro.',
  ],
  elementos: [
    {
      nome: 'Minha impressora',
      descricao: 'A impressora em que as etiquetas das suas conferências saem sozinhas quando você conclui, sem perguntar. Toque para escolher ou trocar (por exemplo, quando for trabalhar perto da outra impressora). Em "Perguntar sempre" o sistema pergunta ao concluir e guarda a primeira que você escolher.',
    },
    {
      nome: 'Sequência N (badge azul)',
      descricao:
        'Sequência em que você está trabalhando agora. Você só confere documentos dela até terminar.',
    },
    {
      nome: 'Atribuído (amarelo)',
      descricao: 'O documento é seu e a conferência ainda não começou.',
    },
    {
      nome: 'Em conferência (azul) e porcentagem',
      descricao: 'Conferência começada. A porcentagem mostra quanto já foi bipado.',
    },
    {
      nome: 'Ordem da lista',
      descricao: 'Os documentos aparecem do mais antigo para o mais novo, pela hora em que foram atribuídos.',
    },
    {
      nome: 'Barra "Bipe a nota para pegar…"',
      descricao:
        'Fica sempre pronta para o leitor do coletor. Aceita a chave do DANFE ou o número da NF ou do pedido. Pela chave do DANFE também acha o pedido que já foi faturado. Abre o documento se ele já é seu e pega se ainda não tem conferente.',
    },
    {
      nome: 'Disponíveis na sequência N',
      descricao:
        'Documentos da sua sequência que ainda não têm conferente. Toque no cartão e confirme em "Pegar", ou bipe a nota (bipar pega direto, sem confirmação). A transportadora aparece embaixo do cliente.',
    },
    {
      nome: 'Notas do e-commerce (só para quem confere o e-commerce)',
      descricao:
        'Notas do e-commerce com a etiqueta do marketplace já baixada e ainda sem conferente, de todas as sequências. Você não precisa ter a nota na mão: o cartão mostra o produto (código e descrição) e a quantidade. Toque no cartão e confirme em "Pegar". Aqui não vale a ordem das sequências: você pega a nota que escolher. A lista vem na ordem de trabalho: primeiro as notas do produto (código e tamanho) que tem mais peças esperando, juntas; depois as do segundo produto, e assim por diante. O produto da última nota que você pegou hoje continua no alto até as notas dele acabarem.',
    },
    {
      nome: 'Marketplace, Família e Marca (botões)',
      descricao:
        'Filtram as notas do e-commerce, por exemplo Shopee, Cueca, Reebok. O número em cada botão é a quantidade de notas livres. Toque de novo no botão para desmarcar, ou em "Limpar filtro". O filtro fica guardado: depois de cada conferência a lista volta nele.',
    },
    {
      nome: 'MISTURADA (âmbar)',
      descricao:
        'A nota tem mais de um tipo de mercadoria (família ou marca diferentes). As notas com um tipo só aparecem primeiro; as misturadas ficam no fim da lista.',
    },
    {
      nome: 'Devolver (no cartão Atribuído)',
      descricao:
        'Pegou sem querer, ou o Pátio atribuiu por engano? Toque em Devolver e confirme. O documento volta para a sequência sem conferente. Só funciona enquanto está Atribuído, antes de abrir o primeiro volume.',
    },
    {
      nome: '↻ e "sync"',
      descricao: 'O botão recarrega a lista. O horário ao lado mostra a última atualização. A lista também se atualiza sozinha.',
    },
    {
      nome: 'NF, Entrega, Retira',
      descricao: 'NF indica nota fiscal em vez de pedido. Entrega ou Retira mostra como o cliente recebe.',
    },
  ],
  situacoes: [
    {
      quando: 'Mais de um documento com esse número — qual é?',
      oQueFazer:
        'Escolha na lista o que tem o número, a série e o cliente certos. Toque em Cancelar para voltar.',
    },
    {
      quando: 'A barra mostra "a NF saiu do pedido…, que não está no Separa".',
      oQueFazer:
        'A nota existe no Senior, mas o pedido dela não foi enviado para separação. Fale com o Sup. Vendas.',
    },
    {
      quando: 'A barra mostra "não consegui consultar a NF no Senior".',
      oQueFazer: 'O Senior não respondeu. Bipe de novo em alguns segundos ou digite o número do pedido.',
    },
    {
      quando: 'Dois conferentes bipam a mesma nota. A barra mostra "já está com" e o nome do outro.',
      oQueFazer: 'O primeiro que bipou leva a nota. Pegue outro documento da lista.',
    },
    {
      quando: 'A barra mostra "termine a sequência X primeiro".',
      oQueFazer:
        'O documento é de outra sequência. Termine os seus documentos da sequência X antes de pegar este.',
    },
    {
      quando: 'A barra mostra "aguarde a conclusão da sequência X para pegar da próxima".',
      oQueFazer:
        'Você terminou os seus, mas a sequência X ainda não acabou. Espere ela ser concluída.',
    },
    {
      quando: 'A lista mostra "Você terminou os seus pedidos" e "Aguardando a conclusão da sequência N".',
      oQueFazer: 'Não há mais nada para você agora. Avise o Sup. Pátio se precisar de mais trabalho.',
    },
    {
      quando: 'A lista de notas do e-commerce mostra "Nenhuma nota livre neste filtro".',
      oQueFazer:
        'As notas desse filtro acabaram. Toque em outro botão ou em "Limpar filtro" para ver as que restam.',
    },
    {
      quando: 'Depois de tocar num botão do filtro aparece "Não foi possível carregar as notas deste filtro".',
      oQueFazer:
        'A rede falhou naquela hora. Toque em "Tentar de novo". Se não tocar, a lista se atualiza sozinha em até 30 segundos.',
    },
    {
      quando: 'Uma nota do e-commerce não aparece na lista.',
      oQueFazer:
        'Ela só aparece depois que a etiqueta do marketplace é baixada. Enquanto espera, está na sequência do Pátio com o selo "AGUARDANDO ETIQUETA".',
    },
    {
      quando: 'A barra mostra "documento já está em" e um status.',
      oQueFazer: 'O documento já passou dessa etapa. Fale com o Sup. Pátio se achar que ainda é seu.',
    },
    {
      quando: 'A barra mostra "ainda não foi selecionado para separação (Sup. Vendas)".',
      oQueFazer: 'O documento ainda não foi liberado. Peça ao Sup. Vendas.',
    },
    {
      quando: 'A barra mostra "ainda não entrou em sequência — fale com o Pátio".',
      oQueFazer: 'Peça ao Sup. Pátio para colocar o documento em uma sequência.',
    },
    {
      quando: 'A barra mostra "documento cancelado no Senior".',
      oQueFazer: 'Não confira este documento. Avise o Sup. Pátio.',
    },
    {
      quando: 'A barra mostra "documento não encontrado no Separa".',
      oQueFazer: 'Bipe de novo ou digite o número. Se continuar, avise o Sup. Pátio.',
    },
  ],
  dicas: [
    'Deixe o cursor na barra de bipagem. O leitor do coletor já escreve nela.',
    'A mensagem de erro na barra some sozinha em poucos segundos.',
  ],
  relacionadas: ['conferencia-pedido', 'login'],
}
