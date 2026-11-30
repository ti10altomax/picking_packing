from django.urls import path

from . import views

urlpatterns = [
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
