from django.urls import path
from . import views

urlpatterns = [
    # ── Accueil clients (dashboard) ─────────────────────────────────────────
    path('', views.clients_liste, name='clients_liste'),

    # ── Gestion (liste plate admin) ─────────────────────────────────────────
    path('gerer/', views.gestion_clients, name='gestion_clients'),
    path('<int:client_id>/toggle-actif/', views.toggle_actif_client, name='toggle_actif_client'),

    # ── Fiche client ────────────────────────────────────────────────────────
    path('<int:client_id>/', views.client_detail, name='client_detail'),

    # ── Retraits clients ────────────────────────────────────────────────────
    path('retrait/ajouter/', views.ajouter_retrait_client, name='ajouter_retrait_client'),
    path('retrait/<int:retrait_id>/valider/', views.valider_retrait_client, name='valider_retrait_client'),
    path('retrait/<int:retrait_id>/supprimer/', views.supprimer_retrait_client, name='supprimer_retrait_client'),
    path('retrait/<int:retrait_id>/modifier/', views.modifier_retrait_client, name='modifier_retrait_client'),

    # ── Saisie pains ────────────────────────────────────────────────────────
    path('saisie/', views.saisie_client, name='saisie_client'),

    # ── Clôture ─────────────────────────────────────────────────────────────
    path('cloture/', views.cloture_clients, name='cloture_clients'),
    path('cloture/<int:client_id>/detail/', views.cloture_client_detail, name='cloture_client_detail'),
    path('cloture/<int:client_id>/sauvegarder/', views.sauvegarder_versement_client, name='sauvegarder_versement_client'),
    path('cloture/<int:client_id>/deverrouiller/', views.deverrouiller_versement_client, name='deverrouiller_versement_client'),

    # ── Historique clients ──────────────────────────────────────────────────
    path('historique/', views.historique_clients, name='historique_clients'),

    # ── Créer / modifier ────────────────────────────────────────────────────
    path('nouveau/', views.nouveau_client, name='nouveau_client'),
    path('<int:client_id>/modifier/', views.modifier_client, name='modifier_client'),
]
