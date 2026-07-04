from django.contrib import admin
from .models import (
    Client,
    RetraitClient,
    VersementClient,
    HistoriqueVersementClient,
)


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = (
        "nom",
        "distributeur",
        "prix_unitaire",
        "reliquat",
        "is_active",
        "date_creation",
    )
    list_filter = (
        "is_active",
        "distributeur",
    )
    search_fields = (
        "nom",
        "distributeur__nom",
    )
    ordering = ("distributeur__nom", "nom")
    list_per_page = 30
    date_hierarchy = "date_creation"


@admin.register(RetraitClient)
class RetraitClientAdmin(admin.ModelAdmin):
    list_display = (
        "client",
        "session",
        "quantite",
        "type_retrait",
        "est_valide",
        "saisi_par",
        "heure",
    )
    list_filter = (
        "type_retrait",
        "est_valide",
        "session__type_session",
    )
    search_fields = (
        "client__nom",
        "session__journee__date",
    )
    raw_id_fields = (
        "client",
        "session",
        "saisi_par",
    )
    ordering = ("-heure",)
    list_per_page = 50


@admin.register(VersementClient)
class VersementClientAdmin(admin.ModelAdmin):
    list_display = (
        "client",
        "journee",
        "montant_attendu",
        "montant_verse",
        "nouveau_reliquat",
        "est_cloture",
        "date_creation",
    )
    list_filter = (
        "est_cloture",
        "journee",
        "client__distributeur",
    )
    search_fields = (
        "client__nom",
    )
    raw_id_fields = (
        "client",
        "journee",
        "saisi_par",
        "valide_par",
    )
    ordering = ("-journee__date",)
    date_hierarchy = "journee__date"
    list_per_page = 30


@admin.register(HistoriqueVersementClient)
class HistoriqueVersementClientAdmin(admin.ModelAdmin):
    list_display = (
        "versement",
        "modifie_par",
        "ancien_montant_verse",
        "nouveau_montant_verse",
        "ancien_reliquat",
        "nouveau_reliquat",
        "modifie_le",
    )
    search_fields = (
        "versement__client__nom",
    )
    raw_id_fields = (
        "versement",
        "modifie_par",
    )
    ordering = ("-modifie_le",)