from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import Utilisateur

@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin):
    list_display  = ('nom', 'telephone', 'role', 'prix_unitaire', 'reliquat')
    list_filter   = ('role',)
    search_fields = ('nom', 'telephone')
    ordering      = ('nom',)
    fieldsets = (
        (None,          {'fields': ('telephone', 'password')}),
        ('Informations',{'fields': ('nom', 'role')}),
        ('Distributeur',{'fields': ('prix_unitaire', 'commission', 'salaire_journalier', 'reliquat')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser')}),
    )
    add_fieldsets = (
        (None, {'classes': ('wide',),
                'fields': ('telephone', 'nom', 'role', 'password1', 'password2')}),
    )
