import type { AjudaTela } from './tipos'

export const supervisorEmbarques: AjudaTela = {
  chave: 'supervisor-embarques',
  titulo: 'Embarques',
  menu: 'Embarques',
  rota: '/supervisor/embarques',
  perfis: ['embarcador', 'supervisor_patio', 'admin'],
  resumo:
    'Lista os embarques conferidos por volume: quem embarca abre um embarque para a transportadora e bipa a etiqueta de cada caixa que sobe no caminhão. Aqui você abre um embarque novo e entra nos abertos ou nos fechados dos últimos 7 dias.',
  capturas: [
    { src: '/manual/supervisor-embarques.png', legenda: 'No computador: abrir embarque (transportadora, placa, motorista) e a lista dos abertos e fechados.' },
    { src: '/manual/coletor-embarques.png', legenda: 'No coletor: "+ Novo embarque" e os embarques abertos e fechados.', mobile: true },
  ],
  passos: [
    'Em "Transportadora", escolha a do caminhão. O número entre parênteses é quantas notas conferidas dela estão esperando embarque.',
    'Preencha a placa e o motorista, se quiser (dá para completar depois).',
    'Toque em "Abrir embarque". A tela do embarque abre para começar a bipar.',
    'Para continuar um embarque, toque no número dele na lista.',
  ],
  elementos: [
    { nome: 'Aberto / Fechado', descricao: 'Aberto ainda aceita caixas. Fechado já saiu; o romaneio fica disponível.' },
    { nome: 'Notas e Volumes', descricao: 'Quantas notas e quantas caixas já foram bipadas no embarque.' },
  ],
  situacoes: [
    { quando: 'A transportadora não aparece na lista', oQueFazer: 'Ela não tem nenhuma nota conferida esperando embarque. Confira em Gestão → Conferidos.' },
  ],
  dicas: [
    'O embarque do Separa não cria o embarque no Senior: por enquanto ele continua sendo lançado lá como sempre.',
    'No coletor a mesma tela fica em Embarque (o embarcador já entra nela).',
  ],
  relacionadas: ['supervisor-embarque', 'supervisor-embarque-romaneio', 'supervisor-embarcados'],
}
