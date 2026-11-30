import type { AjudaTela } from './tipos'

export const supervisorEmbarque: AjudaTela = {
  chave: 'supervisor-embarque',
  titulo: 'Embarque — bipar as caixas',
  menu: 'Embarques → número do embarque',
  rota: '/supervisor/embarques/[id]',
  perfis: ['embarcador', 'supervisor_patio', 'admin'],
  resumo:
    'Bipe a etiqueta de cada caixa que sobe no caminhão. O sistema diz, nota a nota, se faltou ou sobrou caixa e mostra as notas conferidas desta transportadora que ainda não foram bipadas. No fim, feche o embarque e imprima o romaneio.',
  passos: [
    'Bipe o QR da etiqueta de volume (o quadrado no canto do rodapé). Ele diz qual nota e qual caixa é.',
    'Leia a faixa da última leitura: verde é aceita, vermelha é recusada e diz o motivo.',
    'Acompanhe "No caminhão": cada nota mostra quantas caixas foram bipadas de quantas deveria ter.',
    'Antes de fechar, olhe "Conferidas desta transportadora fora do embarque": são notas prontas que ainda não subiram.',
    'Toque em "Fechar embarque". Se faltar ou sobrar caixa, ou se alguma nota ficou de fora, o sistema mostra a lista e pede confirmação.',
    'Toque em "Romaneio" para imprimir a lista do embarque.',
  ],
  elementos: [
    { nome: 'completa / faltam N / sobram N', descricao: 'Comparação entre as caixas bipadas e as que a nota deve ter (as da conferência; sem conferência, as da nota fiscal).' },
    { nome: 'Falta: volume 2, 3', descricao: 'Quais caixas da nota ainda não foram bipadas, pelo número da etiqueta (VOLUME N/M).' },
    { nome: 'Sem conferência no Separa', descricao: 'A nota embarca, mas não passou pela conferência. Confira as caixas à mão e use "Contar à mão".' },
    { nome: 'Contar à mão', descricao: 'Soma caixas que não têm etiqueta ou que o leitor não lê.' },
    { nome: 'desfazer', descricao: 'Apaga uma leitura feita por engano. A nota sai do embarque quando fica sem nenhuma.' },
    { nome: 'Tirar do embarque', descricao: 'Tira a nota inteira (e as leituras dela) deste embarque.' },
  ],
  situacoes: [
    { quando: '"Esta caixa já foi bipada"', oQueFazer: 'A mesma etiqueta foi lida duas vezes. Nada foi somado; siga para a próxima caixa.' },
    { quando: '"Etiqueta de um volume que não existe mais"', oQueFazer: 'Os volumes da nota mudaram depois da impressão. Reimprima as etiquetas da nota em Conferidos.' },
    { quando: '"É da transportadora X, não deste embarque"', oQueFazer: 'A caixa não é deste caminhão. Separe-a.' },
    { quando: '"Em cotação de frete" ou "cancelada"', oQueFazer: 'Não embarque. Avise o supervisor.' },
    { quando: '"Leu a barra da nota, não o QR"', oQueFazer: 'A leitura contou 1 caixa sem saber qual. Prefira o QR; se a caixa for lida de novo pelo QR, vai aparecer sobra — use "desfazer".' },
  ],
  dicas: [
    'Etiquetas impressas antes de 28/11 só têm a chave da nota no QR: cada leitura conta 1 caixa, sem dizer qual.',
    'No computador, um leitor USB bipa direto no campo do alto da tela.',
  ],
  relacionadas: ['supervisor-embarques', 'supervisor-embarque-romaneio'],
}
