from django.urls import path

from . import views

# /api/… (incluído em config/urls.py com prefixo 'api/')
urlpatterns = [
    # público — a Shopee manda para cá o navegador de quem autorizou a loja
    path('shopee/retorno/', views.retorno, name='shopee_retorno'),
    # público — manda o navegador para a página da Shopee onde a loja autoriza (2026-12-22)
    path('shopee/autorizar/', views.autorizar, name='shopee_autorizar'),
]
