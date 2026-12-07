import type { AjudaTela } from './tipos'

export const supervisorCancelados: AjudaTela = {
  chave: 'supervisor-cancelados',
  titulo: 'Cancelado no Senior durante a conferência — transferir',
  menu: 'Gestão → Cancelados',
  rota: '/supervisor/cancelados',
  perfis: ['supervisor_vendas', 'supervisor_patio', 'admin'],
  resumo:
    'Quando o pedido ou a nota é cancelado no Senior (por exemplo, para reemitir), o Separa percebe em cerca de 1 minuto: a tela do conferente fica vermelha e o documento vem para esta lista. As caixas e o que já foi bipado ficam guardados. Quando a nota reemitida chega ao Separa, o Sup. Pátio aponta o documento novo e a conferência passa para ele, sem refazer nada.',
  capturas: [
    {
      src: '/manual/coletor-conferencia-antes-cancelar.png',
      legenda: '1. O conferente está no meio da conferência (2 volumes, 76,9%).',
      mobile: true,
    },
    {
      src: '/manual/coletor-conferencia-cancelado.png',
      legenda: '2. O documento é cancelado no Senior. Em até 1 minuto a tela fica vermelha: "Pare a conferência." Nada mais pode ser bipado nele.',
      mobile: true,
    },
    {
      src: '/manual/coletor-lista-cancelado.png',
      legenda: '3. Ele sai da lista do conferente. Se alguém bipar a nota de novo, o aviso é "Documento cancelado no Senior".',
      mobile: true,
    },
    {
      src: '/manual/supervisor-cancelados.png',
      legenda: '4. (Nas telas 4 e 5, outro documento de exemplo.) Em Gestão → Cancelados aparece o documento, com a situação que tinha ("era: Em conferência"), quem cancelou (Senior), conferente, itens e volumes.',
    },
    {
      src: '/manual/supervisor-cancelados-transferir.png',
      legenda: '5. "Transferir conferência…": digite o número novo, escolha o documento e confira a tabela. Com "itens batem", Transferir passa volumes e quantidades para o documento novo.',
    },
  ],
  passos: [
    'Abra Gestão → Cancelados. Os que ainda esperam destino vêm primeiro.',
    'Confira o cartão: quando foi cancelado, sequência, conferente e quantos itens e volumes tem.',
    'Toque em "Transferir conferência…".',
    'Digite o número do pedido ou da NF nova (mínimo de 2 caracteres) e toque no resultado certo.',
    'Compare as quantidades na tabela. Com "itens batem", o botão "Transferir" libera.',
    'Toque em "Transferir" e confirme. O documento novo assume o status e a sequência do cancelado.',
  ],
  elementos: [
    {
      nome: 'Colar lista',
      descricao: 'Recebeu uma relação de notas? Toque em "Colar lista", cole os números (vírgula, espaço ou um por linha; 151281-151290 vale pelo intervalo) ou abra o .txt e toque em "Buscar". O sistema mostra quais estão nesta tela, quais estão em outra (com o botão "Ver") e quais não achou. "Mostrar N na tela" deixa a tela só com essas notas; a faixa azul "Mostrando só a lista colada" tem o botão "Limpar filtro" para voltar ao normal.',
    },
    {
      nome: 'era: …',
      descricao:
        'Status que o documento tinha quando foi cancelado, com a cor correspondente (por exemplo "era: Em conferência").',
    },
    {
      nome: 'Senior / supervisor',
      descricao:
        'Quem cancelou. "Senior" é cancelamento feito no Senior, detectado automaticamente em cerca de 1 minuto.',
    },
    {
      nome: 'Histórico',
      descricao: 'Botão ao lado do número. Mostra, em ordem, tudo o que aconteceu com o documento.',
    },
    {
      nome: 'itens batem / itens diferentes',
      descricao:
        'Comparação do documento novo com o cancelado. Só transfere se todos os itens e quantidades forem iguais.',
    },
    {
      nome: 'Tabela Cancelado / Novo / Conferido',
      descricao:
        'Quantidade em cada documento e quanto já foi conferido. Linhas em vermelho mostram a diferença: "qtd diferente", "falta no novo" ou "só no novo".',
    },
    {
      nome: 'Já transferidos',
      descricao: 'Parte de baixo da tela. Mostra para qual documento cada conferência foi.',
    },
  ],
  situacoes: [
    {
      quando: 'O conferente vê a tela vermelha "Cancelado no Senior"',
      oQueFazer:
        'Ele deixa as caixas como estão e avisa você. Abra esta tela e transfira a conferência para o documento novo.',
    },
    {
      quando: '"Nenhum documento Pendente ou Selecionado com esse número…"',
      oQueFazer:
        'A nota nova ainda não chegou ao Separa. A atualização roda a cada 2 minutos. Espere e busque de novo. O destino precisa estar Pendente ou Selecionado.',
    },
    {
      quando: '"Os itens não batem — a transferência é bloqueada."',
      oQueFazer:
        'A nota nova precisa ser conferida do zero. Não há como transferir. Confira se escolheu o documento certo.',
    },
    {
      quando: '"Transferência é feita pelo Supervisor de Pátio."',
      oQueFazer: 'Seu perfil só consulta. Peça ao Sup. Pátio.',
    },
    {
      quando: 'Mensagem de erro em vermelho ao confirmar',
      oQueFazer: 'Leia o texto. Se o destino mudou de status ou já foi usado, busque de novo e escolha outro.',
    },
    {
      quando: '"Nenhum documento cancelado com conferência."',
      oQueFazer: 'Nada a fazer. Cancelados sem conferência não aparecem aqui.',
    },
    {
      quando: 'A nota foi cancelada no Senior depois de embarcada e não aparece aqui.',
      oQueFazer:
        'É assim mesmo. O Separa confere as notas embarcadas dos últimos 30 dias a cada 30 minutos; a cancelada vira Cancelada (procure pelo número em qualquer tela, o Histórico mostra "estava Embarcado") e as caixas e fardos de OP dela ficam livres. Não há transferência nesse caso: a nota nova é conferida bipando as OPs de novo.',
    },
  ],
  dicas: [
    'Antes de transferir, confira se o número novo é mesmo a reemissão do cancelado: a tela compara só os itens, não o cliente.',
    'A transferência é sempre confirmada por uma pessoa. O sistema nunca faz sozinho.',
    'Vale também para documento já Conferido (caixas fechadas) que é cancelado depois: ele aparece aqui do mesmo jeito.',
  ],
  relacionadas: ['supervisor-sequencia', 'supervisor-fechamentos', 'supervisor-patio', 'conferencia-pedido'],
}
