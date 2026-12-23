"""Erros que o módulo de um marketplace levanta para a máquina de passos (apps/marketplace/fluxo.py).

Nenhum deles carrega token, chave do aplicativo, endereço assinado nem dado do comprador —
as mensagens vão para a tela e para o log.
"""


class CanalNaoConfigurado(Exception):
    """Falta o aplicativo no ambiente ou a loja ainda não autorizou o Separa."""


class CanalForaDoAr(Exception):
    """Não deu para falar com o marketplace (rede, tempo esgotado, resposta ilegível).
    Não se sabe se uma chamada de escrita chegou: a passada seguinte OLHA o pedido antes."""


class CanalRecusou(Exception):
    """O marketplace respondeu que não. `codigo` é o código de erro dele; `mensagem`, o texto."""

    def __init__(self, codigo, mensagem=''):
        self.codigo = str(codigo or 'erro')[:60]
        self.mensagem = str(mensagem or '')[:300]
        super().__init__(f'{self.codigo}: {self.mensagem}' if self.mensagem else self.codigo)
