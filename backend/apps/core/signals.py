"""Usuário novo nasce liberado para a empresa quando só existe uma (2026-12-17).

Vale para quem não passa pelo Django Admin (`createsuperuser`, shell): sem isso o usuário
ficaria sem empresa e, no dia em que uma segunda fosse cadastrada, não veria nada. Com mais
de uma empresa ninguém é liberado sozinho — escolhe-se no Django Admin. O formulário do
Admin grava as empresas depois deste sinal; por isso `UserAdmin.save_related` repete a regra.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Empresa, User


@receiver(post_save, sender=User, dispatch_uid='core_usuario_novo_empresa_unica')
def liberar_empresa_unica(sender, instance, created, raw=False, **kwargs):
    if not created or raw:
        return
    empresas = list(Empresa.objects.values_list('id', flat=True)[:2])
    if len(empresas) == 1:
        instance.empresas.add(empresas[0])
