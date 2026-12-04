import type { AjudaTela } from './tipos'

export const supervisorEtiquetas: AjudaTela = {
  chave: 'supervisor-etiquetas',
  titulo: 'Etiquetas de volume',
  menu: 'Gestão → Etiquetas',
  rota: '/supervisor/etiquetas',
  perfis: ['supervisor_vendas', 'supervisor_patio', 'admin'],
  resumo:
    'Lista os documentos já conferidos que ainda não tiveram a etiqueta de volume impressa. Aqui você imprime o que está pronto e acompanha o que espera uma informação do Senior.',
  capturas: [
    {
      src: '/manual/supervisor-etiquetas.png',
      legenda: 'Etiquetas prontas para imprimir e as que aguardam o Senior.',
    },
  ],
  passos: [
    'Abra Gestão → Etiquetas. Leia a linha do topo: ela diz se a impressão automática está ligada, qual é a impressora padrão e se a regra "só com NF" está valendo.',
    'Em "Prontas para imprimir", cada linha é um documento conferido com transportadora (e NF, quando a regra exige). Nota de retira (frete FOB na nota) também entra sem transportadora: a etiqueta sai com "RETIRA" no lugar dela.',
    'Para imprimir uma só, toque em "Etiqueta" na linha, escolha onde imprimir e toque em "Imprimir".',
    'Para imprimir todas, escolha a impressora na caixa ao lado de "Imprimir todas" e toque no botão. Com "Navegador", o sistema abre uma aba por documento, e você imprime cada uma.',
    'Acompanhe o contador "N/M enviadas" que aparece durante o envio. Falhas aparecem na mesma linha, com o número do documento.',
    'Em "Aguardando Senior", veja o que ainda não pode ser impresso e por quê. Não precisa fazer nada: quando o Senior informar o que falta, a etiqueta sai sozinha na impressora padrão ou passa para "Prontas".',
  ],
  elementos: [
    {
      nome: 'Colar lista',
      descricao: 'Recebeu uma relação de notas? Toque em "Colar lista", cole os números (vírgula, espaço ou um por linha; 151281-151290 vale pelo intervalo) ou abra o .txt e toque em "Buscar". O sistema mostra quais estão nesta tela, quais estão em outra (com o botão "Ver") e quais não achou. "Mostrar N na tela" deixa a tela só com essas notas; a faixa azul "Mostrando só a lista colada" tem o botão "Limpar filtro" para voltar ao normal.',
    },
    {
      nome: 'Linha do topo',
      descricao:
        '"Impressão automática ligada/desligada": se ligada, a etiqueta sai sozinha quando o documento é conferido e está liberado. "Padrão": a impressora usada pela impressão automática. "Só com NF: sim/não": se o pedido só imprime depois de faturado.',
    },
    {
      nome: 'impressoras (link)',
      descricao:
        'Só para o admin. Abre Admin → Impressoras, onde se escolhe a impressora padrão e se liga ou desliga a impressão automática e a regra "só com NF". Os outros perfis só leem a linha.',
    },
    {
      nome: 'Prontas para imprimir',
      descricao: 'Têm transportadora, nota fiscal emitida (se a regra "só com NF" estiver ligada) e a mesma quantidade de volumes da nota (se a regra dos volumes estiver ligada). Entre parênteses fica a quantidade.',
    },
    {
      nome: 'Aguardando Senior',
      descricao:
        'Conferidos sem transportadora no Senior, pedidos ainda não faturados (regra "só com NF") ou documentos cujos volumes não batem com a nota (regra dos volumes). A linha mostra "sem transportadora", "sem NF emitida" ou "volumes ≠ NF (3 aqui × 2 na nota)". Esse último se resolve em Conferidos → Corrigir NF.',
    },
    {
      nome: 'Etiqueta',
      descricao: 'Botão verde da linha. Imprime as etiquetas do documento: uma por volume. Nas linhas de "Aguardando Senior" ele fica apagado, com o motivo escrito ("Sem transportadora", "Sem NF" ou "Volumes ≠ NF").',
    },
    {
      nome: 'Impressora ou Navegador',
      descricao:
        'Ao escolher "Navegador", o sistema abre a página da etiqueta 10x15 e você imprime em qualquer impressora do computador. A última escolha fica guardada neste computador.',
    },
    {
      nome: 'Dados da linha',
      descricao:
        'Número, badges, quantidade de volumes ("2 vol."), cliente, transportadora, NF quando já existe, quem conferiu, data e sequência. Se uma tentativa falhou, aparece "última tentativa:" com o motivo. Se a etiqueta está esperando o computador da impressora USB, aparece "na fila do agente USB desde …".',
    },
  ],
  situacoes: [
    {
      quando: 'Nada pendente.',
      oQueFazer: 'Não há etiquetas prontas. Todas as conferidas já foram impressas.',
    },
    {
      quando: 'Botão apagado com "Sem transportadora".',
      oQueFazer: 'O Senior ainda não tem transportadora para o documento. Peça o cadastro no Senior. Quando chegar, a etiqueta sai sozinha, se houver impressora padrão.',
    },
    {
      quando: 'Botão apagado com "Sem NF".',
      oQueFazer: 'O pedido ainda não foi faturado. Fale com o faturamento. A etiqueta sai quando a NF for emitida.',
    },
    {
      quando: 'Impressão automática "desligada" ou padrão "nenhuma".',
      oQueFazer: 'A etiqueta não sai sozinha. Imprima por aqui, ou peça ao admin para ligar em Admin → Impressoras.',
    },
    {
      quando: '"última tentativa:" em vermelho na linha.',
      oQueFazer: 'A impressora recusou o envio. Veja se está ligada e na rede, e tente de novo com "Etiqueta". Se repetir, avise o admin.',
    },
    {
      quando: '"na fila do agente USB desde …" em roxo na linha.',
      oQueFazer: 'A etiqueta foi mandada para uma impressora USB e o computador dela ainda não confirmou que saiu. Em geral a Zebra está desligada, sem etiquetas ou com a tampa aberta: assim que voltar, a etiqueta sai sozinha e o documento some daqui. Não mande de novo ("Imprimir todas" já pula essas linhas). Se demorar, veja Admin → Print Agents.',
    },
  ],
  dicas: [
    'Nota de retira (frete FOB na nota) imprime sem transportadora, com "RETIRA" no lugar dela. Documento sem frete e sem transportadora não aparece aqui: não existe etiqueta para ele.',
    'Para reimprimir uma etiqueta já impressa, use o botão "Reimprimir" em Conferidos.',
  ],
  relacionadas: ['supervisor-conferidos', 'supervisor-cartas', 'admin-impressoras', 'etiqueta-navegador', 'supervisor-vendas'],
}
