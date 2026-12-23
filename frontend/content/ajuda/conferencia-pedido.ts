import type { AjudaTela } from './tipos'

export const conferenciaPedido: AjudaTela = {
  chave: 'conferencia-pedido',
  titulo: 'Conferência por bipagem',
  rota: '/conferencia/[id]',
  perfis: ['conferente'],
  resumo:
    'Tela onde você confere o documento item a item, bipando o código de barras e montando os volumes. Chega aqui ao tocar num documento em Atribuídos a mim.',
  capturas: [
    {
      src: '/manual/conferencia-pedido-iniciar.png',
      legenda: 'Antes de começar: escolha quem separou o pedido.',
      mobile: true,
    },
    {
      src: '/manual/conferencia-pedido.png',
      legenda: 'Conferência em andamento: progresso, volumes e barra de bipagem.',
      mobile: true,
    },
    {
      src: '/manual/conferencia-pedido-itens.png',
      legenda: 'Mais abaixo na mesma tela: lista de itens com código de barras e progresso de cada um.',
      mobile: true,
    },
    {
      src: '/manual/coletor-conferencia-cancelado.png',
      legenda: 'Documento cancelado no Senior durante a conferência: a tela fica vermelha. Pare, deixe as caixas como estão e avise o Sup. Pátio.',
      mobile: true,
    },
  ],
  passos: [
    'Em "Quem separou este pedido?", toque no nome do separador. Sem essa escolha o botão fica cinza.',
    'Toque em Iniciar conferência.',
    'Toque em + Volume, escolha a embalagem (caixa ou fardo) e toque em Criar. A embalagem do produto já vem marcada quando está cadastrada no Senior; confira ou troque. Sem nenhuma marcada, escolha uma: é obrigatório. Na tela o volume aparece como Volume 1, Volume 2…',
    'Bipe o produto na barra "Bipe o código…". Cada leitura soma 1 unidade no volume ativo, sem abrir nada.',
    'Para pôr várias unidades de uma vez (caixa fechada), toque em Qtd antes de bipar, ou toque no item na lista. Informe a quantidade e toque em Confirmar.',
    'Pacotes iguais (2, 3, 4, 6 ou 12 unidades): toque em Qtd mais vezes até aparecer ×2, ×3, ×4, ×6 ou ×12. Cada leitura lança essa quantidade direto, sem abrir nada, até você tocar de novo.',
    'Caixa ou fardo fechado da fábrica: bipe a etiqueta da OP (só números, menos de 13 dígitos). Se a OP bate com o que falta, o sistema cria o próximo volume (ex.: Volume 4) já fechado com todos os itens, e decide sozinho se é caixa ou fardo pelo produto. Não precisa abrir volume antes.',
    'Repita até todos os itens ficarem com ✓. Abra outro volume com + Volume sempre que precisar.',
    'Quando o botão ficar verde, toque em Concluir ✓ e confirme.',
  ],
  elementos: [
    {
      nome: 'Quem separou este pedido?',
      descricao:
        'Obrigatório. Só aparecem os separadores liberados hoje pelo Sup. Pátio. Sem nenhum nome na lista, peça a liberação ao Sup. Pátio.',
    },
    {
      nome: 'Não identificado',
      descricao:
        'Use só quando não souber quem separou. Fica destacado em amarelo e aparece assim nos relatórios.',
    },
    {
      nome: 'Separado por / trocar',
      descricao: 'Mostra quem foi apontado. Toque em trocar para corrigir durante a conferência.',
    },
    {
      nome: 'Barra de progresso e unidades',
      descricao: 'Mostra quantas unidades já foram bipadas do total e quantos volumes existem. Fica verde com tudo bipado.',
    },
    {
      nome: 'Volume atual e ativo',
      descricao:
        'As bipagens entram no volume marcado como ativo. Para mudar, abra o volume na lista e toque em Tornar este o volume ativo. Os volumes aparecem numerados na ordem em que foram abertos (Volume 1, Volume 2…), seja caixa, fardo ou OP; o mesmo número sai na etiqueta (VOLUME N/M). O volume de OP tem o selo OP.',
    },
    {
      nome: 'Novo volume: escolha da embalagem',
      descricao:
        'A janela de + Volume lista as embalagens do Senior (CX1, CX2…, fardos) com as medidas; as genéricas (CAIXA, FARDO, sem medidas) não aparecem. A do produto vem primeiro, marcada e com "do produto"; se você bipou um produto sem volume aberto, vem marcada a embalagem dele. O Criar só libera com uma embalagem escolhida. A embalagem não aparece na sua tela, só o número do volume: ela serve para o setor de frete saber o tamanho das caixas sem ir ao pátio.',
    },
    {
      nome: 'Lixeira',
      descricao:
        'Ao lado de cada lançamento do volume. Remove o lançamento e a quantidade volta para a fila. Um volume vazio tem o botão Apagar volume.',
    },
    {
      nome: '⇄ Mover itens',
      descricao:
        'Ao lado de "Volumes (N)", no web e no coletor. Passa lançamentos já bipados de um volume para outro sem apagar e sem bipar de novo: para quando bipou na caixa errada ou esqueceu de abrir a caixa nova. Só aparece com o documento Em conferência (azul) e quando existe pelo menos um volume com lançamento que não seja de OP. Como fazer: toque em ⇄ Mover itens, marque os lançamentos, escolha o destino em "Mover para" (um volume que já existe ou um volume novo) e toque em Mover. As quantidades do pedido e a barra de progresso não mudam: só muda a caixa onde a peça está.',
    },
    {
      nome: 'Janela de mover: marcar lançamentos',
      descricao:
        'Mostra todos os volumes com os lançamentos (SKU e quantidade, ex.: 6×). Toque no lançamento para marcar; toque de novo para desmarcar. Pode marcar lançamentos de volumes diferentes ao mesmo tempo. O lançamento vai inteiro: um lançamento de 6× vai com as 6 peças, não dá para levar só parte. No web, a caixa de marcar no título do volume marca ou desmarca todos os lançamentos dele de uma vez; no coletor, marque um por um. Volume de OP aparece apagado com "fábrica · não move" e não deixa marcar. No web a janela se chama "Mover itens entre volumes"; no coletor, "Mover itens". Documento com muitos itens: no alto, o campo "Filtrar pelo código" deixa só os lançamentos cujo SKU ou código de barras tem o que você digitou ou bipou (a leitura seguinte troca o código); o que já está marcado continua aparecendo, para você ver tudo o que vai mudar; o × limpa o filtro. Com filtro, a caixa do título do volume (web) marca só os lançamentos que aparecem.',
    },
    {
      nome: 'Mover para: volume existente ou novo volume',
      descricao:
        'Escolha para onde vão os marcados. No web é uma lista ("Novo volume" e os volumes do documento); no coletor são botões ("+ Novo volume" e os volumes). Com novo volume, escolha a embalagem (obrigatório): a dos produtos marcados já vem escolhida quando está cadastrada no Senior. O volume novo nasce aberto, igual ao do + Volume, e você continua bipando nele. Volume de OP não aparece como destino.',
    },
    {
      nome: 'Mover N (verde) e Cancelar',
      descricao:
        'O número no botão é quantos lançamentos estão marcados. Fica apagado enquanto nada está marcado ou quando o destino é o mesmo volume de onde os marcados vieram. Depois de mover: aviso verde "N lançamento(s) movido(s)", o volume de destino vira o volume ativo e o volume de onde tudo saiu, se ficou vazio, é apagado sozinho. Cancelar fecha a janela sem mudar nada.',
    },
    {
      nome: 'Qtd',
      descricao:
        'Na barra de bipagem. Toque antes de bipar e a próxima leitura abre a tela de quantidade. A barra fica amarela enquanto estiver armado. Depois dessa leitura volta sozinho para 1 em 1. Cada toque a mais troca para um multiplicador: ×2, ×3, ×4, ×6, ×12 e, no toque seguinte, desliga. Com multiplicador o botão e a barra ficam azuis e cada leitura lança 2, 3, 4, 6 ou 12 unidades direto, sem abrir a tela de quantidade. O multiplicador fica ligado até você tocar de novo; desliga sozinho ao trocar de volume ou sair da tela.',
    },
    {
      nome: 'Volume de OP (caixa ou fardo da fábrica)',
      descricao:
        'Criado sozinho ao bipar a OP de uma caixa ou fardo fechado da fábrica: aparece como o próximo Volume N, com o selo OP. O tipo vem do produto. Já vem fechado, sem lixeira nos lançamentos. Para corrigir, abra o volume e toque em Desfazer OP: as quantidades voltam e a OP pode ser lida de novo.',
    },
    {
      nome: 'Ícone da câmera',
      descricao:
        'Na barra de bipagem. Um toque liga a câmera, que fica lendo um código atrás do outro (cada leitura soma 1, OP lança o volume inteiro). Toque em × Desligar para fechar. O mesmo código só vale de novo depois de 1 segundo, para não lançar duas vezes a peça que ficou na frente da lente; outro código vale na hora. A câmera fecha sozinha quando a leitura abre a tela de quantidade (Qtd armado) ou quando falta criar um volume.',
    },
    {
      nome: 'Leitor (só no coletor Zebra)',
      descricao:
        'Na barra de bipagem, ao lado da câmera. Aparece só no coletor com leitor embutido, não no celular. Um toque deixa o leitor da frente ligado direto, sem segurar o gatilho: bipe um código atrás do outro (cada leitura soma 1, OP lança o volume inteiro). O mesmo código só vale de novo depois de 1 segundo; outro código vale na hora. Toque de novo em Leitor para desligar. Desliga sozinho quando a leitura abre a tela de quantidade (Qtd armado), quando falta criar um volume, ao sair da tela ou ao trocar de app. Se apertar o gatilho com o leitor ligado, o feixe apaga: toque em Leitor duas vezes para ligar de novo.',
    },
    {
      nome: 'copiar',
      descricao: 'Ao lado do código de barras do item. Copia o número do código.',
    },
    {
      nome: 'Item com ✓ (verde)',
      descricao: 'Item completo. Não aceita mais bipagem. Item incompleto mostra bipado/pedido, como 6/18.',
    },
    {
      nome: 'Falta N unid.',
      descricao: 'Botão cinza no rodapé. Mostra quantas unidades faltam bipar. Vira Concluir ✓ quando tudo foi bipado.',
    },
    {
      nome: 'Não conforme',
      descricao: 'Botão vermelho no rodapé. Use quando o pedido tem problema e não dá para concluir.',
    },
  ],
  situacoes: [
    {
      quando: 'Ao concluir uma nota do e-commerce, abre a janela "Onde imprimir a etiqueta da Shopee?".',
      oQueFazer: 'É a etiqueta de envio do marketplace (uma por pedido, com o endereço do comprador). Escolha a impressora de etiquetas mais perto e toque em Imprimir; cole a etiqueta na embalagem. Se tocar em "Depois", o supervisor imprime em Gestão → Conferidos, pelo botão Etiqueta. A pergunta aparece em toda nota do e-commerce enquanto você não tiver uma impressora sua.',
    },
    {
      quando: 'Ao concluir, aparece "Etiqueta não impressa" dizendo que a etiqueta do marketplace veio em PDF.',
      oQueFazer: 'O marketplace não mandou a etiqueta no formato da impressora de etiquetas. Avise o supervisor: essa etiqueta tem de ser impressa pelo painel do marketplace.',
    },
    {
      quando: 'Aparece o aviso âmbar "🚚 Esta nota já consta como embarcada".',
      oQueFazer: 'No Senior a nota já está num embarque. Se a mercadoria ainda está na sua frente, avise o supervisor antes de continuar. A conferência não fica travada: é só um aviso.',
    },
    {
      quando: 'Aparece o aviso âmbar "📦 Mais de uma caixa".',
      oQueFazer: 'Pelas medidas dos produtos no Senior, o documento não cabe numa caixa só. Já separe mais de uma caixa e abra a próxima com + Volume quando a primeira encher. É uma estimativa: itens sem medida no Senior ficam de fora da conta.',
    },
    {
      quando: 'Apareceu "📦 Caixa cheia" com o botão OK.',
      oQueFazer: 'A última peça lida fez a caixa passar do tamanho da caixa padrão (pelas medidas do Senior). Toque em OK, feche a caixa e abra outra em + Volume. Se a peça lida não coube, use ⇄ Mover itens para passá-la para a caixa nova. No coletor o Leitor desliga sozinho: ligue de novo depois.',
    },
    {
      quando: 'Esqueci de abrir a caixa nova e bipei tudo na mesma.',
      oQueFazer: 'Toque em ⇄ Mover itens, marque os lançamentos das peças que estão fisicamente na caixa nova, escolha novo volume ("Novo volume" no web, "+ Novo volume" no coletor), confira a embalagem e toque em Mover. Continue bipando: a caixa nova já fica ativa.',
    },
    {
      quando: 'Quero levar só parte de um lançamento (ex.: 3 das 6 peças de um 6×).',
      oQueFazer: 'Não dá: o lançamento vai inteiro. Abra o volume, toque na lixeira do lançamento de 6×, deixe o volume certo ativo e bipe de novo as peças em cada caixa.',
    },
    {
      quando: 'Não aparece o botão ⇄ Mover itens.',
      oQueFazer: 'Ele só aparece com a conferência iniciada e com pelo menos um volume com lançamento que não seja de OP. Se o documento já foi concluído, quem move é o Sup. Pátio, pelo web, em Gestão → Conferidos ou Gestão → Fechamentos.',
    },
    {
      quando: 'Na janela de mover, um volume aparece apagado com "fábrica · não move".',
      oQueFazer: 'É caixa ou fardo fechado da fábrica (OP). Ele não sai do lugar nem recebe lançamento de outro volume. Para corrigir uma OP, use Desfazer OP no volume.',
    },
    {
      quando: 'Botão Mover apagado com o aviso amarelo "Os lançamentos marcados já estão nesse volume." (no coletor: "Os marcados já estão nesse volume.")',
      oQueFazer: 'O destino escolhido é o mesmo volume de onde os marcados saíram. Escolha outro volume ou novo volume.',
    },
    {
      quando: 'Mensagem em vermelho na janela de mover, como "algum lançamento não pertence a este documento" ou "volume de destino não pertence ao documento".',
      oQueFazer: 'A tela estava desatualizada (outra pessoa ou outro aparelho mexeu nos volumes). Toque em Cancelar, espere a tela recarregar e faça de novo. Se repetir, avise o Sup. Pátio.',
    },
    {
      quando: 'Aparece "Passa do pedido — nada foi lançado" com o multiplicador ligado.',
      oQueFazer: 'Falta menos do que o multiplicador lança. Toque em Qtd até desligar e bipe de 1 em 1, ou use Qtd (um toque) para digitar a quantidade.',
    },
    {
      quando: 'Bipei sem volume aberto e abriu a janela "Novo volume" com o aviso amarelo "Você bipou … sem volume aberto — nada foi lançado".',
      oQueFazer: 'Nada foi lançado. A embalagem do produto que você bipou já vem marcada: confira, toque em Criar e bipe a peça de novo.',
    },
    {
      quando: 'Na janela "Novo volume" nenhuma embalagem vem marcada e o Criar está apagado.',
      oQueFazer: 'O produto ainda não tem embalagem cadastrada no Senior. Escolha a embalagem que você está usando: é obrigatório.',
    },
    {
      quando: 'A embalagem genérica "FARDO" ou "CAIXA" sumiu da lista.',
      oQueFazer: 'É de propósito: o Separa mostra só as embalagens com medida (códigos até 90 no Senior). Escolha a caixa ou o fardo de verdade que você está usando. Se não houver nenhum que sirva, avise o supervisor para pedir o cadastro no Senior.',
    },
    {
      quando: 'Aviso escuro "Lido SKU · registrando…".',
      oQueFazer: 'A barra foi lida. Pode tirar a peça da frente do leitor: o aviso vira o verde "+1" quando o servidor confirmar. Enquanto não confirma, ler a mesma barra de novo não faz nada. Para lançar outra unidade do mesmo produto, espere o verde e 1 segundo.',
    },
    {
      quando: 'Aviso verde "+1" com o SKU e "N de M".',
      oQueFazer: 'A leitura entrou: 1 unidade no volume ativo. Siga bipando.',
    },
    {
      quando: 'Aparece "Este código não é de nenhum item pendente" ou "Este item já está completo".',
      oQueFazer: 'O produto não está neste pedido ou o item já está completo. Confira o produto na mão.',
    },
    {
      quando: 'Vermelho: "OP não confere — nada foi lançado", com a lista do que diverge.',
      oQueFazer:
        'A caixa ou fardo tem produto que não é deste documento ou mais peças do que falta. Nada entrou. Separe o volume e avise o Sup. Pátio, ou confira peça a peça.',
    },
    {
      quando: 'Na lista do "OP não confere" aparece "esta OP é do fardo 2 (G2, GG2, M2, P2) — o documento pede P1".',
      oQueFazer:
        'O produto é o mesmo e a barra também, mas o fardo é o outro: o fardo 1 e o fardo 2 têm quantidades diferentes de cada tamanho. O documento pede o fardo da derivação que aparece na lista de itens (…1 ou …2). Pegue o fardo certo; nada foi lançado.',
    },
    {
      quando: 'Aparece "Esta OP já foi lida".',
      oQueFazer: 'É um aviso (amarelo), não um erro: essa OP já entrou neste ou em outro documento (o aviso diz qual) e cada OP só entra uma vez. Se a mercadoria daquele documento voltou (nota devolvida), avise o supervisor: ele marca a nota em Gestão → Devoluções e a OP fica livre; nota cancelada no Senior libera sozinha. Logo depois de conferir uma OP o leitor pode ler a mesma etiqueta de novo: o sistema ignora por alguns segundos e só então avisa.',
    },
    {
      quando: 'Aparece "OP não encontrada".',
      oQueFazer: 'A fábrica ainda não publicou essa OP, ou o leitor pegou outro código de barras da etiqueta (a caixa tem mais de um). Mire só no código da OP e leia de novo; se continuar, confira peça a peça.',
    },
    {
      quando: 'Bipou uma unidade a mais por engano.',
      oQueFazer: 'Abra o volume e toque na lixeira ao lado do lançamento de 1×.',
    },
    {
      quando: 'Ao concluir: "volume vazio: Caixa N — apague o volume ou lance itens nele".',
      oQueFazer: 'Abriu um volume e não colocou nada nele. Abra esse volume na lista e toque em "Apagar volume", ou lance os itens que faltam nele. Depois conclua de novo.',
    },
    {
      quando: 'Vermelho: "Código não corresponde ao item escolhido".',
      oQueFazer:
        'Você bipou outro produto. Separe o produto certo e bipe de novo. Se o produto está certo mas o código não passa, só o supervisor libera, pelo web.',
    },
    {
      quando: 'O "+1" verde veio com "barra errada da fábrica (registrada)".',
      oQueFazer:
        'A etiqueta desse produto vem impressa errada da fábrica e o código errado já está cadastrado no sistema: a leitura conta normalmente e fica registrada para a cobrança. Se o mesmo produto trava sempre no vermelho, avise a TI para cadastrar o código.',
    },
    {
      quando: 'Amarelo: "Só restam N unidade(s)" ou "Excede a quantidade pedida".',
      oQueFazer: 'Diminua a quantidade para o que falta. O sistema não deixa passar do pedido.',
    },
    {
      quando: 'Verde ao confirmar.',
      oQueFazer: 'A bipagem foi aceita e entrou no volume ativo. Siga para o próximo item.',
    },
    {
      quando: 'Lançou no volume errado.',
      oQueFazer: 'Toque em ⇄ Mover itens, marque o lançamento, escolha o volume certo e toque em Mover. Não precisa apagar nem bipar de novo.',
    },
    {
      quando: 'Sobrou mercadoria. Ao tocar em Concluir ✓, a tela pergunta "Sobrou mercadoria?".',
      oQueFazer:
        'Escolha o item, informe a quantidade e toque em +. Depois toque em Concluir ✓. A tela avisa "Sobra registrada" e o pedido fica em Aguardando fechamento (roxo) até o Sup. Pátio fechar.',
    },
    {
      quando: 'Falta mercadoria e não dá para bipar tudo.',
      oQueFazer:
        'Toque em Não conforme, escolha o motivo (Divergência de quantidade, Produto errado ou Item ausente), escreva o detalhe se quiser e toque em Confirmar. O que ficou sem bipar vira falta registrada para o Sup. Pátio.',
    },
    {
      quando: 'Ao concluir, aparece "Etiquetas enviadas".',
      oQueFazer: 'Cole uma etiqueta em cada volume. Elas saem na impressora padrão quando o documento tem transportadora.',
    },
    {
      quando: 'Aparece "Etiqueta pendente".',
      oQueFazer: 'Nada a fazer. A etiqueta sai sozinha quando a transportadora ou a nota fiscal chegar do Senior.',
    },
    {
      quando: 'Tela vermelha "Cancelado no Senior" com "Pare a conferência."',
      oQueFazer:
        'Deixe as caixas como estão e avise o Sup. Pátio. Toque em Voltar à lista. Se a nota for reemitida, o Sup. Pátio transfere a conferência.',
    },
    {
      quando: 'Aparece "Nenhum separador liberado hoje — peça ao Supervisor de Pátio."',
      oQueFazer: 'Peça ao Sup. Pátio para liberar os separadores do dia.',
    },
    {
      quando: 'Aparece "termine a sequência X primeiro" ao iniciar.',
      oQueFazer: 'Volte à lista e termine antes os documentos da sequência X.',
    },
  ],
  dicas: [
    'Peça a peça, só bipe. Caixa fechada com muitas unidades: toque em Qtd e bipe uma vez. Vários pacotes iguais: use ×2, ×3, ×4, ×6 ou ×12 e confira o número no botão antes de bipar.',
    'Apague só volumes vazios. Com itens, remova os lançamentos antes.',
    'Esqueceu de abrir a caixa nova? Não apague e não bipe de novo: use ⇄ Mover itens.',
  ],
  relacionadas: ['conferencia', 'supervisor-cancelados', 'login'],
}
