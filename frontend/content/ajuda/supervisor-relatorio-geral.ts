import type { AjudaTela } from './tipos'

export const supervisorRelatorioGeral: AjudaTela = {
  chave: 'supervisor-relatorio-geral',
  titulo: 'Relatório geral',
  menu: 'Gestão → Relatório geral',
  rota: '/supervisor/relatorio-geral',
  perfis: ['supervisor_vendas', 'supervisor_patio', 'admin'],
  resumo:
    'Lista todos os pedidos e notas do Separa com a situação de cada um, em qualquer etapa. Mostra sequência, conferente, separador, volumes, embarque e quanto tempo a conferência levou.',
  passos: [
    'Abra Gestão → Relatório geral.',
    'Para ver um período, preencha "Emitido de" e "até" com a data de emissão do pedido ou da nota no Senior. "Hoje" preenche os dois com o dia de hoje e "Limpar" tira o período.',
    'Toque numa situação (Pendente, Conferido, Embarcado…) para ver só os documentos dela. "Todas" mostra tudo.',
    'A emissão mais recente aparece primeiro, 100 por página. Use "Próxima" e "Anterior" para andar pelas páginas.',
    'Para levar a lista para fora do Separa, toque em "Excel" ou "PDF". O arquivo traz todos os documentos da situação e do período escolhidos, não só a página que está na tela.',
  ],
  elementos: [
    { nome: 'Emitido de / até', descricao: 'Período pela data de emissão no Senior. Vale para a lista, para as quantidades dos botões e para o Excel/PDF.' },
    { nome: 'Situações', descricao: 'Cada botão mostra quantos documentos estão naquela situação agora (dentro do período, se houver um).' },
    { nome: 'Documento', descricao: 'O número da nota fiscal. Pedido ainda não faturado fica com "—".' },
    { nome: 'Pedido', descricao: 'O número do pedido. Na nota que saiu de pedido, o pedido de origem.' },
    { nome: 'Volumes', descricao: 'Quantos volumes com itens a conferência montou.' },
    {
      nome: 'Tipos de volume',
      descricao: 'Quantos volumes de cada embalagem, por exemplo "2 CX3 · 1 FARDO 11". Volume antigo ou sem embalagem aparece como Caixa ou Fardo.',
    },
    {
      nome: 'Tempo de conferência',
      descricao: 'Do início da conferência até ela ser concluída, no relógio. Conta pausas e almoço. O tempo só bipando está em Gestão → Desempenho.',
    },
  ],
  situacoes: [
    { quando: '"Nenhum documento nesta situação."', oQueFazer: 'Não há documento nessa situação agora. Escolha outra.' },
    {
      quando: 'O botão fica em "Gerando…" por um tempo.',
      oQueFazer: 'É normal com muitos documentos: o PDF de "Todas" pode levar perto de meio minuto. Espere o arquivo baixar.',
    },
    { quando: '"Não foi possível gerar o arquivo"', oQueFazer: 'Tente de novo. Se repetir, escolha uma situação com menos documentos ou avise a TI.' },
    { quando: '"Erro ao carregar o relatório"', oQueFazer: 'Toque em "Atualizar". Se repetir, avise a TI.' },
  ],
  dicas: [
    'A tela é só para consulta. Para agir num documento, use a tela da situação dele (Conferidos, Embarcados, Não conformes…).',
  ],
  relacionadas: ['supervisor-conferidos', 'supervisor-embarcados', 'supervisor-desempenho'],
}
