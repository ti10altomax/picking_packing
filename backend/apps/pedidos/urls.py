from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import PedidoViewSet
from . import views_obs

router = DefaultRouter()
router.register('pedidos', PedidoViewSet, basename='pedido')

urlpatterns = [
    # Observabilidade (2026-10-08) — antes do router; não colidem com pedidos/<pk>/
    path('pedidos/<int:pk>/historico/', views_obs.historico_pedido, name='historico_pedido'),
    path('agora/', views_obs.agora, name='agora'),
    # Gestão → Desempenho dos conferentes (2026-12-03)
    path('previsao-conferencia/', views_obs.previsao_conferencia, name='previsao_conferencia'),
    path('previsao-conferencia/diferencas/', views_obs.previsao_diferencas, name='previsao_diferencas'),
    path('previsao-conferencia/diferencas/exportar/', views_obs.previsao_diferencas_exportar, name='previsao_diferencas_exportar'),
    path('previsao-conferencia/diferencas/<int:pk>/', views_obs.previsao_diferencas_nota, name='previsao_diferencas_nota'),
    path('desempenho-conferentes/', views_obs.desempenho_dos_conferentes, name='desempenho_conferentes'),
    # Gestão → Relatório geral (2026-12-11)
    path('relatorio-geral/', views_obs.relatorio_geral, name='relatorio_geral'),
    path('relatorio-geral/exportar/', views_obs.relatorio_geral_exportar, name='relatorio_geral_exportar'),
    path('', include(router.urls)),
]
