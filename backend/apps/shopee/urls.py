from django.urls import path

from . import views

# /api/… (incluído em config/urls.py com prefixo 'api/')
urlpatterns = [
    # público — a Shopee manda para cá o navegador de quem autorizou a loja
    path('shopee/retorno/', views.retorno, name='shopee_retorno'),
]
