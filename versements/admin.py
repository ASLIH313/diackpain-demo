from django.contrib import admin
from .models import Versement, HistoriqueVersement, FichePaie


@admin.register(Versement)
class VersementAdmin(admin.ModelAdmin):
    list_display  = ('distributeur', 'journee', 'montant_attendu',
                      'montant_verse', 'nouveau_reliquat', 'est_cloture')
    list_filter   = ('est_cloture', 'journee')
    search_fields = ('distributeur__nom',)


@admin.register(HistoriqueVersement)
class HistoriqueVersementAdmin(admin.ModelAdmin):
    list_display  = ('versement', 'modifie_par', 'modifie_le',
                      'ancien_montant_verse', 'nouveau_montant_verse')
    list_filter   = ('modifie_le',)
    search_fields = ('versement__distributeur__nom',)
    readonly_fields = ('versement', 'modifie_par', 'modifie_le',
                        'ancien_montant_verse', 'nouveau_montant_verse',
                        'ancien_reliquat', 'nouveau_reliquat')


@admin.register(FichePaie)
class FichePaieAdmin(admin.ModelAdmin):
    list_display   = ('distributeur', 'mois', 'annee', 'est_verse',
                       'date_versement', 'verse_par')
    list_filter    = ('est_verse', 'annee', 'mois')
    search_fields  = ('distributeur__nom',)
    readonly_fields = ('cree_le', 'modifie_le')
