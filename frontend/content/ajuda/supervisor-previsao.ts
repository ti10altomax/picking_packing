import type { AjudaTela } from './tipos'

export const supervisorPrevisao: AjudaTela = {
  chave: 'supervisor-previsao',
  titulo: 'Previsão da conferência',
  menu: 'Gestão → Previsão',
  rota: '/supervisor/previsao',
  perfis: ['supervisor_patio', 'admin'],
  resumo:
    'Mostra quanto tempo leva para conferir toda a mercadoria que está nas sequências do Pátio, com a quantidade de conferentes e o horário de trabalho que você escolher. A conta usa o que falta conferir em cada nota, como cada peça vai ser lida (OP de fardo ou caixa fechada, multiplicador ou uma a uma) e o ritmo real da equipe nos últimos 30 dias.',
  passos: [
    'Abra Gestão → Previsão. A tela já vem com a quantidade média de conferentes por dia e o horário típico da equipe.',
    'Em "Conferentes", use − e + para simular mais ou menos gente.',
    'Ajuste o turno, o intervalo e os dias de trabalho. Para simular um sábado, toque em "Sáb".',
    'Para começar em outro momento (por exemplo, amanhã cedo), desmarque "agora" e escolha a data e a hora.',
    'Leia o quadro "Termina": é o dia e a hora previstos para acabar tudo se a equipe passar o turno inteiro conferindo. O quadro amarelo ao lado mostra a data no ritmo dos últimos 30 dias, em que cada um confere só parte do turno. Para usar esse ritmo nos gráficos, marque "Contar só N h por dia".',
    'Passe o mouse nos gráficos para ver os detalhes de cada sequência, de cada nota e de cada momento.',
    'Na tabela "Por sequência", desmarque uma sequência para tirá-la da conta.',
    'Toque em "Voltar ao histórico" para desfazer o que você mudou.',
  ],
  elementos: [
    { nome: 'Termina', descricao: 'Data e hora previstas para terminar de conferir tudo o que está nas sequências marcadas. Embaixo, o tempo de trabalho até lá, contando só o horário do turno.' },
    { nome: 'Horas de pessoa', descricao: 'Soma do tempo de todos os conferentes. Dividida pela equipe e pelo turno, dá o prazo.' },
    { nome: 'Leituras previstas', descricao: 'Quantas vezes o conferente vai ler um código. Um fardo ou caixa fechada da fábrica é uma leitura só (a OP). Peças com multiplicador (×2 a ×12) contam uma leitura a cada tantas peças. O resto é uma leitura por peça.' },
    { nome: 'Linha do tempo das sequências', descricao: 'Uma barra por sequência, do começo ao fim previstos, na ordem do Pátio. O eixo mostra só o horário de trabalho; as linhas pontilhadas separam os dias.' },
    { nome: 'Quanto falta ao longo do tempo', descricao: 'Peças que ainda faltam conferir, da hora de começar até o fim. Os pontos marcam o fim de cada sequência.' },
    { nome: 'E com mais ou menos gente?', descricao: 'Tempo até terminar para cada quantidade de conferentes. O ponto maior é a escolha atual. A curva achata porque cada nota é conferida por uma pessoa só: a nota mais demorada (aparece logo abaixo do gráfico) limita o ganho.' },
    { nome: 'Leituras previstas por sequência', descricao: 'Para cada sequência, quantas leituras vão ser de OP, com multiplicador e uma a uma.' },
    { nome: 'Linha do tempo por conferente', descricao: 'Uma linha por conferente; cada barra é uma nota. A simulação entrega a próxima nota a quem fica livre primeiro. Não diz quem vai pegar o quê: serve para ver o ritmo e onde a fila aperta.' },
    { nome: 'Por sequência', descricao: 'Os números de cada sequência e quando ela começa e termina. A caixa da esquerda inclui ou tira a sequência da conta.' },
    { nome: 'Ritmo da equipe…', descricao: 'Os quatro números que transformam leituras em tempo: segundos por leitura, segundos por OP, segundos fixos por nota (abrir volume, escolher embalagem, concluir) e aproveitamento (parte do tempo presente em que a pessoa está de fato conferindo). Vêm do histórico; mude para simular. O número que você mudou fica em negrito.' },
    { nome: 'De onde vêm os números', descricao: 'Os valores calculados pelo histórico de 30 dias e o gráfico "Previsto × real": cada ponto é uma nota já conferida, com as leituras que a regra previu e as que foram feitas. Quanto mais perto da linha tracejada, melhor a previsão.' },
  ],
  situacoes: [
    { quando: 'O prazo parece curto demais perto do que acontece no Pátio', oQueFazer: 'Marque "Contar só N h por dia de conferência por pessoa". Sem essa opção a previsão conta o turno inteiro com a equipe só conferindo; no histórico cada conferente passa só parte do dia no Separa.' },
    { quando: 'Feriado no meio do período', oQueFazer: 'A previsão não conhece feriados: conta todos os dias da semana marcados. Some o feriado ao prazo.' },
    { quando: 'Uma sequência termina muito depois das outras', oQueFazer: 'Passe o mouse na "Linha do tempo por conferente": costuma ser uma nota muito grande que fica com uma pessoa só por dias. Vale pensar em dividir o trabalho dela.' },
    { quando: 'Aviso de que ainda não há multiplicadores e caixas do Senior', oQueFazer: 'O sistema ainda não copiou esses dados do Senior; tudo está sendo contado uma peça por leitura. Toque em Atualizar em alguns minutos.' },
    { quando: '"O fim do turno tem que ser depois do início" ou "Marque pelo menos um dia"', oQueFazer: 'Corrija o turno ou marque um dia da semana.' },
    { quando: 'A nota de um fardo com tamanhos misturados não está contando como OP', oQueFazer: 'O fardo precisa estar cadastrado (Django Admin → Fardos com tamanhos misturados) e o documento precisa ter todas as derivações do fardo na quantidade de um fardo inteiro. Peça ao admin para conferir o cadastro.' },
  ],
  dicas: [
    'Notas em "a sequenciar" e não conformes ficam fora da conta: a previsão é só do que está nas sequências esperando conferência.',
    'Notas em conferência entram com o que ainda falta.',
    'As suas escolhas (equipe, turno, sequências desmarcadas) ficam guardadas neste navegador.',
    'Para o trabalho já feito, use Gestão → Desempenho.',
  ],
  relacionadas: ['supervisor-desempenho', 'supervisor-patio', 'supervisor-agora'],
}
