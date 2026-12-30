import type { AjudaTela } from './tipos'

export const supervisorPatioEcommerce: AjudaTela = {
  chave: 'supervisor-patio-ecommerce',
  titulo: 'Relatório do e-commerce (notas por produto)',
  menu: 'Pátio → Relatório do e-commerce',
  rota: '/supervisor/patio/ecommerce',
  perfis: ['supervisor_patio', 'admin'],
  resumo:
    'Lista as notas do e-commerce que estão livres para conferir, agrupadas por produto: primeiro o produto com mais peças. Serve para imprimir e entregar ao conferente, que no e-commerce não tem a nota na mão.',
  passos: [
    'No Pátio, toque em "Relatório do e-commerce", ao lado de "Colar lista". O botão só aparece para quem enxerga a empresa do e-commerce.',
    'Confira a linha do topo: quantas notas livres, quantas peças, quantos produtos e a hora em que a lista foi gerada.',
    'Toque em "Imprimir" e entregue o papel ao conferente. Ele busca a mercadoria pela ordem da lista e confere as notas pela tela dele, que está na mesma ordem.',
    'Entraram notas novas ou já conferiram bastante? Toque em "Atualizar" e imprima de novo.',
  ],
  elementos: [
    {
      nome: 'Produto',
      descricao:
        'O código com o tamanho, a descrição, a família e a marca. Cada tamanho é um produto: o G e o P do mesmo modelo ficam em linhas separadas.',
    },
    {
      nome: 'Peças',
      descricao:
        'A soma das peças desse produto em todas as notas livres, e em quantas notas ele aparece. A lista vai do produto com mais peças para o que tem menos.',
    },
    {
      nome: 'Notas',
      descricao:
        'Os números das notas que pedem o produto. "×2" ao lado do número quer dizer que aquela nota pede 2 peças dele. Dentro do produto, a nota que pede mais peças vem primeiro.',
    },
    {
      nome: '* ao lado da nota',
      descricao:
        'A nota pede também outro produto. Ela aparece na linha de cada produto, com a quantidade de cada um. Na tela do conferente ela aparece uma vez só.',
    },
    {
      nome: 'Atualizar',
      descricao: 'Gera a lista de novo com as notas livres daquele momento.',
    },
  ],
  situacoes: [
    {
      quando: '"Fora desta lista: N notas esperando a etiqueta do marketplace."',
      oQueFazer:
        'Essas notas ainda não podem ser conferidas. Quando a etiqueta for baixada elas entram sozinhas: toque em "Atualizar" mais tarde.',
    },
    {
      quando: '"Fora desta lista: N notas paradas."',
      oQueFazer:
        'São notas de marketplace que o Separa ainda não atende (hoje só a Shopee tem a etiqueta baixada pelo Separa) ou com alguma pendência. Não entram sozinhas no relatório. O motivo de cada uma aparece na tela da sequência, no selo vermelho "ETIQUETA PARADA".',
    },
    {
      quando: 'A ordem do papel ficou diferente da tela do conferente.',
      oQueFazer:
        'O papel é da hora em que foi gerado. A tela refaz a conta a cada nota conferida, mantém no alto o produto que o conferente está fazendo e deixa as notas misturadas para o fim. Imprima de novo se a diferença atrapalhar.',
    },
    {
      quando: 'Um produto aparece como "Sem família · Sem marca".',
      oQueFazer: 'O cadastro desse produto ainda não foi copiado do Senior. Toque em "Atualizar" em alguns minutos.',
    },
    {
      quando: '"Nenhuma nota do e-commerce livre agora."',
      oQueFazer: 'Todas as notas com etiqueta já foram pegas ou conferidas. Veja se há notas esperando a etiqueta na sequência do dia.',
    },
    {
      quando: 'O botão "Relatório do e-commerce" não aparece no Pátio.',
      oQueFazer:
        'O seu usuário não está ligado à empresa do e-commerce, ou não há sequência do e-commerce em aberto. Peça ao admin para marcar a empresa no seu usuário.',
    },
  ],
  dicas: [
    'O nome do comprador não sai no papel de propósito.',
    'Passe o mouse sobre o número da nota para ver o marketplace, o pedido e a sequência.',
  ],
  relacionadas: ['supervisor-patio', 'supervisor-sequencia', 'conferencia'],
}
