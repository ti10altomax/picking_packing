import type { AjudaTela } from './tipos'

export const supervisorDocaTransportadora: AjudaTela = {
  chave: 'supervisor-doca-transportadora',
  titulo: 'Doca — transportadora',
  menu: 'Doca → transportadora',
  rota: '/supervisor/doca/[codtra]',
  perfis: ['embarcador', 'supervisor_patio', 'admin'],
  resumo:
    'As notas conferidas de uma transportadora, com as caixas que já estão na doca e as que ainda estão na separação. Com a placa e as medidas do baú, a tela mostra quanto do caminhão a carga ocupa. No computador também mostra a arrumação em 3D.',
  passos: [
    'Em "Caminhão", digite a placa. Se for a primeira vez dessa placa, informe o comprimento, a largura e a altura internos do baú, em centímetros (os atalhos VUC, Toco, Truck e Carreta preenchem medidas típicas — confira no caminhão), e toque em "Gravar". Da próxima vez as medidas já vêm sozinhas.',
    'Veja a ocupação: verde é o que já está na doca, cinza é o que ainda está na separação, e o traço é o tamanho do baú.',
    'No computador, toque em "Ver em 3D" para ver uma arrumação aproximada das caixas no baú. Arraste para girar, role para aproximar, botão direito para mover. Os botões Isométrica, Lateral, Porta e De cima mudam a câmera. Passe o mouse numa caixa para ver de que nota ela é.',
    'Toque numa nota para ver cada caixa, com a embalagem, as medidas e quem trouxe.',
  ],
  elementos: [
    { nome: 'Quadradinhos numerados', descricao: 'Uma caixa da nota cada um (Volume 1, 2…). Verde = na doca; cinza = ainda na separação.' },
    { nome: 'completa / faltam N / na separação', descricao: 'Todas as caixas na doca, parte delas, ou nenhuma.' },
    { nome: '"com tudo"', descricao: 'Quanto ocuparia se todas as caixas desta transportadora estivessem na doca.' },
    { nome: '"Não cabe num caminhão só"', descricao: 'A soma dos m³ passa do baú informado.' },
    { nome: 'Arrumação no baú (estimativa)', descricao: 'Cada caixa vai para o canto livre mais ao fundo e mais baixo, em pé e com a base apoiada, do fundo para a porta (moldura verde), com o que já está na doca primeiro. Fardo amassa e a carga real segue a ordem de entrega: use o desenho para ter uma ideia de "cabe ou não cabe".' },
    { nome: 'Cores no 3D', descricao: 'Cada nota tem uma cor. Cinza translúcido = caixa que ainda está na separação. Caixa tem fita por cima; fardo é arredondado com uma cinta.' },
    { nome: 'Passo a passo', descricao: 'Opcional: mostra as caixas entrando no baú na ordem da arrumação (Animar, ou arraste a barra). "Mostrar tudo" volta ao baú cheio.' },
    { nome: 'tirar da doca', descricao: 'Desfaz a leitura de uma caixa (bipada por engano ou levada de volta para a separação).' },
  ],
  situacoes: [
    { quando: '"Fora do normal" ao gravar as medidas', oQueFazer: 'As medidas são em centímetros. Um baú de 7 metros tem 700 cm.' },
    { quando: 'Muitas caixas "sem medida"', oQueFazer: 'São volumes sem a embalagem do Senior (conferidos antes de 01/12 ou produto sem código de embalagem). Eles ficam fora dos m³, então a ocupação real é maior que a mostrada.' },
  ],
  dicas: [
    'O peso ainda não existe no Separa. O peso máximo do caminhão pode ser gravado agora e entra na conta quando o peso das caixas existir.',
    'No coletor esta tela tem o gráfico, mas não o 3D.',
  ],
  relacionadas: ['supervisor-doca', 'supervisor-embarques'],
}
