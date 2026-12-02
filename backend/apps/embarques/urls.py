from django.urls import path

from . import views, views_doca

urlpatterns = [
    # Doca (2026-12-02)
    path('doca/', views_doca.painel, name='doca_painel'),
    path('doca/bipar/', views_doca.bipar, name='doca_bipar'),
    path('doca/transportadoras/<str:codtra>/', views_doca.transportadora, name='doca_transportadora'),
    path('doca/volumes/<int:volume_id>/', views_doca.tirar_volume, name='doca_tirar_volume'),
    path('doca/notas/<int:pedido_id>/', views_doca.tirar_nota, name='doca_tirar_nota'),
    path('doca/veiculos/', views_doca.veiculos, name='doca_veiculos'),
    path('doca/veiculos/<str:placa>/', views_doca.veiculo, name='doca_veiculo'),
    path('embarques/', views.embarques, name='embarques'),
    path('embarques/transportadoras/', views.transportadoras, name='embarques_transportadoras'),
    path('embarques/<int:pk>/', views.embarque, name='embarque'),
    path('embarques/<int:pk>/bipar/', views.bipar, name='embarque_bipar'),
    path('embarques/<int:pk>/incluir/', views.incluir, name='embarque_incluir'),
    path('embarques/<int:pk>/notas/<int:nota_id>/confirmar/', views.confirmar, name='embarque_confirmar'),
    path('embarques/<int:pk>/notas/<int:nota_id>/', views.remover_nota, name='embarque_remover_nota'),
    path('embarques/<int:pk>/leituras/<int:leitura_id>/', views.apagar_leitura, name='embarque_apagar_leitura'),
    path('embarques/<int:pk>/fechar/', views.fechar, name='embarque_fechar'),
    path('embarques/<int:pk>/reabrir/', views.reabrir, name='embarque_reabrir'),
    path('embarques/<int:pk>/cancelar/', views.cancelar, name='embarque_cancelar'),
]
