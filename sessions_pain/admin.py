from django.contrib import admin
from .models import Journee, Session, Retrait, Transfert, Presence


@admin.register(Journee)
class JourneeAdmin(admin.ModelAdmin):
    list_display = ('date', 'statut', 'cree_le')
    list_filter  = ('statut',)
    ordering     = ('-date',)


@admin.register(Presence)
class PresenceAdmin(admin.ModelAdmin):
    list_display  = ('journee', 'distributeur', 'statut', 'heure_arrivee')
    list_filter   = ('statut', 'journee')
    search_fields = ('distributeur__nom',)


admin.site.register(Session)
admin.site.register(Retrait)
admin.site.register(Transfert)
