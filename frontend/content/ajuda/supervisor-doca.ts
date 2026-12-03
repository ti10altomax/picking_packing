import type { AjudaTela } from './tipos'

export const supervisorDoca: AjudaTela = {
  chave: 'supervisor-doca',
  titulo: 'Doca',
  menu: 'Doca',
  rota: '/supervisor/doca',
  perfis: ['embarcador', 'supervisor_patio', 'admin'],
  resumo:
    'Mostra o que já chegou na frente para embarcar. Quem leva a mercadoria da separação para a doca bipa o QR da etiqueta de cada caixa, e a tela diz, por transportadora, quantas caixas já estão na doca, quantas ainda estão na separação e quantos m³ elas ocupam.',
  passos: [
    'Ao deixar uma caixa na doca, bipe o quadrado (QR) da etiqueta dela.',
    'No celular, toque no botão verde com o desenho do QR (ao lado do 📷): a câmera lê só o QR da etiqueta e ignora as outras barras da caixa (DANFE, código dos produtos). O 📷 sozinho lê todos os códigos — use para a etiqueta antiga, sem QR.',
    'Confira a resposta da leitura (no coletor, a mensagem no alto da tela; no computador, o quadro abaixo do campo): verde é a caixa registrada, com o número dela e quantas da nota já estão na doca; amarelo é registrada com aviso; vermelho diz por que não entrou.',
    'Toque numa transportadora para ver as notas, as caixas que faltam, o caminhão e a ocupação.',
  ],
  elementos: [
    { nome: 'Caixas na doca', descricao: 'Caixas já bipadas na doca, de todas as notas conferidas que ainda não embarcaram.' },
    { nome: 'Notas completas', descricao: 'Notas com todas as caixas na doca.' },
    { nome: 'm³ na doca', descricao: 'Soma das medidas das embalagens das caixas na doca.' },
    { nome: 'Caixas sem medida', descricao: 'Volumes sem embalagem do Senior (conferidos antes de 01/12 ou produto sem código de embalagem). Contam como caixa, mas não entram nos m³.' },
    { nome: 'Barra verde da transportadora', descricao: 'Quanto das caixas dela já está na doca.' },
  ],
  situacoes: [
    {
      quando: 'No celular, a câmera não lê o QR da etiqueta',
      oQueFazer: 'Atualize o app do coletor: a câmera passou a ler QR na versão 0.15.26. Aproxime até o quadrado ocupar boa parte do visor, com luz. No TC21 o leitor do aparelho já lia.',
    },
    {
      quando: 'A câmera lê outros códigos da caixa junto com o QR',
      oQueFazer: 'Use o botão verde com o desenho do QR (app 0.15.27 ou mais novo): ele lê só QR. Se houver duas etiquetas à vista, a câmera pode ler as duas; a que já está na doca aparece como "já está na doca" e não conta de novo.',
    },
    { quando: '"Leu a barra ou o número da nota, não o QR da caixa"', oQueFazer: 'Bipe o quadrado da etiqueta, não a barra comprida. Etiqueta antiga, impressa antes de 28/11, não tem o QR do volume. Nesse caso fica um quadro na tela com o botão: depois de ver todas as caixas da nota na doca, toque em "Nota inteira na doca" (o × fecha o quadro).' },
    { quando: '"Esta caixa já está na doca"', oQueFazer: 'A caixa já foi bipada antes. Não precisa fazer nada.' },
    { quando: '"Esta etiqueta é de um volume que não existe mais"', oQueFazer: 'Os volumes da nota mudaram depois da impressão. Reimprima as etiquetas em Gestão → Conferidos.' },
    { quando: 'Recusa por cancelamento, devolução ou embarque', oQueFazer: 'A nota não deve ir para a doca. Leve a caixa de volta e avise o Pátio.' },
    { quando: '"Já saiu no embarque N do Separa"', oQueFazer: 'A nota está num embarque do Separa já fechado. Confira com quem embarcou se a caixa ficou para trás.' },
    { quando: 'Recusa porque a conferência não terminou', oQueFazer: 'A nota ainda está em Não conforme ou esperando o fechamento da sobra. Ela só entra na doca depois de Conferida.' },
  ],
  dicas: [
    'A doca não substitui o embarque: na hora de carregar o caminhão, bipe as caixas de novo em Embarques, como sempre.',
    'Nota que embarca (no Senior ou num embarque fechado do Separa) sai sozinha desta tela.',
    'Outro coletor também bipa: a tela se atualiza a cada 30 segundos.',
  ],
  relacionadas: ['supervisor-doca-transportadora', 'supervisor-embarques', 'supervisor-conferidos'],
}
