import type { AjudaTela } from './tipos'

export const supervisorPrevisaoDiferencas: AjudaTela = {
  chave: 'supervisor-previsao-diferencas',
  titulo: 'Previsão: notas com diferença',
  menu: 'Gestão → Previsão → Ver as notas com diferença',
  rota: '/supervisor/previsao/diferencas',
  perfis: ['supervisor_patio', 'admin'],
  resumo:
    'Lista as notas já conferidas em que as leituras previstas pela regra ficaram diferentes das leituras que o conferente fez. Abrir a nota mostra, produto por produto, o que o cadastro do Senior tem e como foi lançado. Serve para achar cadastro que falta e melhorar a previsão.',
  passos: [
    'Abra Gestão → Previsão. No card "De onde vêm os números", embaixo do gráfico "Previsto × real", toque em "Ver as notas com diferença".',
    'Escolha o período: 7, 15 ou 30 dias. Entram as conferências concluídas nesse período.',
    'A lista começa pelas notas com a maior diferença em leituras. Mude em "Ordem" para ver pela maior diferença em % ou pelas mais recentes.',
    'Use "Previsto a mais" para ver só as notas em que a regra previu mais leituras do que foram feitas, e "Real a mais" para o contrário.',
    'Toque numa nota para abri-la. Cada produto mostra o cadastro, o previsto, o real, como o conferente lançou e uma observação.',
    'Marque "Só com produto sem multiplicador" para ficar com as notas em que algum produto foi previsto peça a peça por falta de multiplicador no cadastro.',
    'Toque em "Excel" para baixar todas as notas do período e, numa segunda aba, os produtos com diferença.',
  ],
  elementos: [
    { nome: 'Previsto', descricao: 'Leituras que a regra dá para as quantidades conferidas da nota, com o cadastro de hoje. Embaixo, em letra pequena: leituras de OP, leituras com multiplicador (×N) e leituras de uma peça. A sobra de um fardo com tamanhos misturados entra em ×N como uma leitura por tamanho e aparece com "sobra do fardo: quantidade digitada".' },
    { nome: 'Real', descricao: 'Leituras que o conferente fez na nota: OPs lidas, leituras de várias peças (multiplicador ou quantidade digitada no Qtd) e leituras de uma peça. Conta também as leituras que depois foram apagadas.' },
    { nome: 'Diferença', descricao: 'Real menos previsto. Negativa (âmbar): a regra previu leituras a mais, o caso típico de produto sem multiplicador ou sem caixa no cadastro. Positiva (azul): o conferente fez mais leituras que o previsto, por exemplo lançando peça a peça um produto que tem multiplicador.' },
    { nome: 'Desfeitas', descricao: 'Leituras apagadas e OPs desfeitas na nota. Retrabalho aumenta o real sem ter nada a ver com cadastro.' },
    { nome: 'Maior diferença', descricao: 'O produto que mais pesa na diferença da nota e o motivo provável.' },
    { nome: 'Cadastro (nota aberta)', descricao: 'O que o Senior tem para o produto: caixa fechada, QTDEMB e o multiplicador que sai dele, e se o tamanho pertence a um fardo com tamanhos misturados. Em âmbar, "sem multiplicador": a regra conta essas peças uma a uma.' },
    { nome: 'Como lançou (nota aberta)', descricao: 'Quantas leituras de quantas peças o conferente fez. "40 × 12 peças · 3 × 1 peça" são 40 leituras de 12 e 3 de uma.' },
    { nome: 'Quadros do alto', descricao: 'Resumo do período inteiro; não muda com os filtros. "As 20 maiores" diz que parte de toda a diferença vem das 20 notas que mais erram.' },
  ],
  situacoes: [
    { quando: 'A observação diz "Sem multiplicador no cadastro (QTDEMB 1); lançado de 12 em 12"', oQueFazer: 'O produto é conferido de 12 em 12, mas o Senior não tem essa quantidade na derivação. Peça para acertar o QTDEMB no cadastro do produto. A previsão passa a contar certo em até 30 minutos.' },
    { quando: 'A observação diz "lançado pelo Qtd, N peças por leitura"', oQueFazer: 'O conferente contou as peças e digitou a quantidade. Se N é o tamanho de uma caixa fechada, falta a quantidade da caixa no cadastro do produto.' },
    { quando: 'A observação diz "Caixa de N no cadastro: OP prevista, nenhuma lida"', oQueFazer: 'A regra esperava a leitura da OP da caixa e o conferente lançou pela barra. Veja se a caixa veio sem etiqueta de OP ou se a quantidade da caixa no cadastro está errada.' },
    { quando: 'A observação diz "Sobra do fardo misturado prevista como uma leitura com a quantidade; lançado peça a peça"', oQueFazer: 'A nota pedia menos que um fardo inteiro e a previsão contou uma leitura por tamanho, mas o conferente bipou as peças uma a uma. Não é cadastro: é o jeito de lançar. Vale orientar a digitar a quantidade no Qtd.' },
    { quando: 'A observação diz "Fardo cadastrado: OP prevista, nenhuma lida"', oQueFazer: 'A nota pedia um fardo inteiro com tamanhos misturados e ele foi lançado por tamanho. Veja se o fardo foi mesmo aberto ou se o cadastro do fardo (Django Admin → Fardos com tamanhos misturados) está com as quantidades erradas.' },
    { quando: 'A nota tem muitas leituras desfeitas', oQueFazer: 'A diferença é retrabalho, não cadastro. O Histórico da nota mostra o que foi apagado.' },
    { quando: 'Acertei o cadastro e a nota antiga continua com diferença', oQueFazer: 'O Separa copia o cadastro do Senior a cada 30 minutos. Depois disso toque em "Atualizar".' },
    { quando: '"Montando o relatório…" demora', oQueFazer: 'O relatório lê todas as leituras do período e pode levar perto de 10 segundos. O resultado fica guardado por 10 minutos, mas a troca de filtro ou de página ainda pode demorar de novo uma ou duas vezes.' },
    { quando: '"Erro ao carregar o relatório"', oQueFazer: 'Toque em "Atualizar". Se repetir, avise a TI.' },
  ],
  dicas: [
    'O previsto usa o cadastro de hoje, não o do dia da conferência. Por isso acertar o cadastro corrige também as notas antigas.',
    'Só entram conferências concluídas. A que fechou com sobra entra quando o Pátio fecha a sobra.',
    'A leitura de uma OP com vários produtos (fardo misturado) aparece no primeiro produto dela.',
    'Os totais dos quadros são os mesmos do card "De onde vêm os números" da Previsão.',
  ],
  relacionadas: ['supervisor-previsao', 'supervisor-desempenho'],
}
