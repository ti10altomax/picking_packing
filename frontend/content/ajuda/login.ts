import type { AjudaTela } from './tipos'

export const login: AjudaTela = {
  chave: 'login',
  titulo: 'Entrar no sistema',
  rota: '/login',
  perfis: ['conferente', 'supervisor_vendas', 'supervisor_patio', 'admin'],
  resumo:
    'Tela de entrada do Separa. Todo perfil começa aqui; depois de entrar, o sistema abre a tela inicial do seu perfil.',
  capturas: [
    { src: '/manual/login.png', legenda: 'Entrada no app do coletor.', mobile: true },
    { src: '/manual/login-desktop.png', legenda: 'Entrada no navegador do computador.' },
  ],
  passos: [
    'No coletor, abra o app Separa. No computador, abra o endereço do Separa no navegador.',
    'Digite o seu usuário no campo Usuário.',
    'Digite a sua senha no campo Senha.',
    'Toque em Entrar.',
    'Admin e supervisores: se abrir a janela Verificação em duas etapas, digite o código de 6 dígitos que o aplicativo autenticador do seu celular mostra. Com os 6 dígitos no lugar o sistema confere sozinho.',
    'Espere a tela inicial abrir. O conferente cai em Atribuídos a mim.',
    'Para sair, toque em Sair, no canto direito do cabeçalho.',
  ],
  elementos: [
    {
      nome: 'Botão do olho, no campo Senha',
      descricao:
        'Só no computador. Mostra a senha que você digitou, para conferir. Toque de novo para esconder.',
    },
    {
      nome: 'Aviso "A tecla Caps Lock está ligada"',
      descricao:
        'Só no computador. Aparece embaixo da senha quando as maiúsculas estão travadas no teclado. A senha diferencia maiúsculas de minúsculas.',
    },
    {
      nome: 'Janela "Verificação em duas etapas"',
      descricao:
        'Aparece depois da senha, só para admin e supervisores e só quando a verificação está ligada. Tem seis quadrinhos, um para cada dígito. Dá para colar os 6 dígitos de uma vez, e a tecla de apagar volta um quadrinho por vez. O código muda a cada 30 segundos.',
    },
    {
      nome: 'Janela "Proteja a sua conta"',
      descricao:
        'Aparece uma vez só, no primeiro acesso com a verificação ligada, no computador. Mostra um QR Code para cadastrar o Separa no aplicativo autenticador do celular (Google Authenticator ou Microsoft Authenticator) e pede o primeiro código.',
    },
    {
      nome: 'Botão "?" do cabeçalho',
      descricao:
        'Aparece em todas as telas depois do login. Abre a ajuda da tela em que você está, que é este manual.',
    },
  ],
  situacoes: [
    {
      quando: 'Usuário ou senha incorretos.',
      oQueFazer:
        'Confira os dois campos e tente de novo. Se não conseguir, peça ao Admin para conferir o seu cadastro.',
    },
    {
      quando: 'É o seu primeiro acesso com a verificação em duas etapas.',
      oQueFazer:
        'Entre pelo computador. Instale no celular o Google Authenticator ou o Microsoft Authenticator, toque em + no aplicativo e leia o QR Code da tela. Depois digite o código de 6 dígitos que o aplicativo mostrar. Só precisa fazer isso uma vez.',
    },
    {
      quando: 'Código incorreto.',
      oQueFazer:
        'Confira se está olhando a conta Separa no aplicativo e digite o código que está na tela agora, porque ele muda a cada 30 segundos. Se o aplicativo acabou de trocar o código, use o novo.',
    },
    {
      quando: 'Muitas tentativas erradas. Espere 5 min.',
      oQueFazer:
        'Depois de 5 códigos errados seguidos o sistema trava o seu login por 5 minutos. Espere e entre de novo com usuário e senha.',
    },
    {
      quando: 'Trocou de celular, perdeu o celular ou apagou o aplicativo autenticador.',
      oQueFazer:
        'Peça ao Admin para zerar o seu cadastro. No próximo login o sistema mostra um QR Code novo para você cadastrar de novo.',
    },
    {
      quando: 'No coletor aparece "Este usuário entra com código de verificação. Atualize o aplicativo ou entre pelo computador."',
      oQueFazer:
        'O aplicativo do coletor está em uma versão antiga, que não sabe pedir o código. Atualize o aplicativo ou use o computador.',
    },
    {
      quando: 'O sistema voltou sozinho para a tela de entrada (no coletor, com o aviso "Seu login venceu").',
      oQueFazer:
        'O login vale alguns dias e precisa ser refeito de tempos em tempos. Entre de novo com o seu usuário e a sua senha. O que você já conferiu está guardado.',
    },
    {
      quando: 'A tela de entrada não aparece e o sistema abre direto na tela do perfil.',
      oQueFazer:
        'Você já está logado neste aparelho. Toque em Sair se precisar entrar com outro usuário.',
    },
  ],
  dicas: [
    'Cada pessoa entra com o seu próprio usuário. O sistema registra quem fez cada ação.',
    'O código de 6 dígitos é pessoal, como a senha. Não passe o código nem o celular para outra pessoa entrar no seu lugar.',
    'Troque de usuário no coletor sempre que outro conferente assumir o aparelho.',
  ],
  relacionadas: ['conferencia'],
}
