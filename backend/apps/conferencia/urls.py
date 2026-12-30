from django.urls import path
from . import views

urlpatterns = [
    path('conferencia/pedidos/', views.listar_atribuidos, name='conferencia_listar_atribuidos'),
    path('conferencia/pegar/', views.pegar_documento, name='conferencia_pegar_documento'),
    # Notas do e-commerce para escolher na tela, com filtro marketplace → família → marca (2026-12-30)
    path('conferencia/marketplace/', views.notas_marketplace, name='conferencia_notas_marketplace'),
    # Relatório do Pátio: as mesmas notas agrupadas por produto, para entregar ao conferente (2026-12-30)
    path('conferencia/marketplace/relatorio/', views.relatorio_marketplace, name='conferencia_relatorio_marketplace'),
    path('conferencia/embalagens/', views.listar_embalagens, name='conferencia_embalagens'),
    path('conferencia/pedidos/<int:pk>/devolver_atribuicao/', views.devolver_atribuicao,
         name='conferencia_devolver_atribuicao'),
    path('conferencia/pedidos/<int:pk>/', views.detalhe, name='conferencia_detalhe'),
    path('conferencia/pedidos/<int:pk>/iniciar/', views.iniciar, name='conferencia_iniciar'),
    path('conferencia/pedidos/<int:pk>/separado_por/', views.alterar_separado_por, name='conferencia_separado_por'),
    path('conferencia/pedidos/<int:pk>/volumes/', views.criar_volume, name='conferencia_criar_volume'),
    path('conferencia/pedidos/<int:pk>/volumes/<int:volume_id>/',
         views.remover_volume, name='conferencia_remover_volume'),
    path('conferencia/pedidos/<int:pk>/volumes/<int:volume_id>/itens/<int:volume_item_id>/',
         views.remover_volume_item, name='conferencia_remover_volume_item'),
    path('conferencia/pedidos/<int:pk>/bipar/', views.bipar, name='conferencia_bipar'),
    path('conferencia/pedidos/<int:pk>/fardo/', views.fardo, name='conferencia_fardo'),
    # A tela avisa a leitura que ELA recusou (produto de outro documento, item completo) — 2026-12-03
    path('conferencia/pedidos/<int:pk>/leitura_recusada/', views.leitura_recusada,
         name='conferencia_leitura_recusada'),
    path('conferencia/pedidos/<int:pk>/mover_lancamentos/', views.mover_lancamentos_conferencia,
         name='conferencia_mover_lancamentos'),
    path('conferencia/pedidos/<int:pk>/concluir/', views.concluir, name='conferencia_concluir'),
    path('conferencia/pedidos/<int:pk>/nao_conforme/', views.marcar_nao_conforme, name='conferencia_nao_conforme'),
    path('conferencia/pedidos/<int:pk>/liberar_divergencia/', views.liberar_divergencia, name='conferencia_liberar_divergencia'),

    # Divergências de barra (relatório de etiquetagem errada) e fechamentos de sobra
    path('divergencias/', views.listar_divergencias, name='listar_divergencias'),
    path('erros-separacao/', views.listar_erros_separacao, name='listar_erros_separacao'),
    path('fechamentos/', views.listar_fechamentos, name='listar_fechamentos'),
    path('fechamentos/<int:pk>/fechar/', views.fechar_sobra, name='fechar_sobra'),

    # Lista de Não Conformes (supervisores)
    path('nao-conformes/', views.listar_nao_conformes, name='listar_nao_conformes'),
    path('nao-conformes/<int:pk>/cancelar/', views.cancelar_nao_conforme, name='cancelar_nao_conforme'),
    path('nao-conformes/<int:pk>/retornar/', views.retornar_nao_conforme, name='retornar_nao_conforme'),
    path('nao-conformes/<int:pk>/retomar/', views.retomar_nao_conforme, name='retomar_nao_conforme'),
    # Devolver para Vendas (admin, 2026-11-16): Conferido → Pendente, do zero
    # Relatório das notas conferidas que ainda precisam de transportadora (2026-11-23)
    path('conferidos/sem_transportadora/', views.relatorio_sem_transportadora, name='relatorio_sem_transportadora'),
    # Opções do filtro "Conferente" de Conferidos (2026-12-03)
    path('conferidos/conferentes/', views.conferentes_dos_conferidos, name='conferentes_dos_conferidos'),
    path('conferidos/<int:pk>/devolver/', views.devolver_conferido, name='devolver_conferido'),
    path('conferidos/<int:pk>/mover_lancamentos/', views.mover_lancamentos, name='mover_lancamentos'),
    # Trocar o separador depois da conferência (2026-12-09)
    path('conferidos/<int:pk>/separador/', views.trocar_separador_conferido, name='trocar_separador_conferido'),

    # Lista de Cancelados + transferência de conferência para o documento reemitido
    path('cancelados/', views.listar_cancelados, name='listar_cancelados'),
    path('cancelados/<int:pk>/destinos/', views.buscar_destino_transferencia, name='buscar_destino_transferencia'),
    path('cancelados/<int:pk>/transferir/', views.transferir_conferencia, name='transferir_conferencia'),
]
