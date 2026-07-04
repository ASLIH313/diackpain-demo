#diackpain/users/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('',                    views.login_view,             name='login'),
    path('login/',              views.login_view,             name='login'),
    path('logout/',             views.logout_view,            name='logout'),
    path('dashboard/',          views.dashboard_view,         name='dashboard'),
    path('dashboard/patron/',   views.dashboard_patron,       name='dashboard_patron'),
    path('dashboard/boutique/', views.dashboard_boutique,     name='dashboard_boutique'),
    path('distributeur/<int:distrib_id>/',         views.fiche_distributeur,        name='fiche_distributeur'),
    path('distributeur/<int:distrib_id>/update/',  views.fiche_distributeur_update, name='fiche_distributeur_update'),
    path('gestion-distributeurs/',                    views.gestion_distributeurs,      name='gestion_distributeurs'),
    path('gestion-distributeurs/ajouter/',            views.ajouter_distributeur,       name='ajouter_distributeur'),
    path('gestion-distributeurs/<int:distrib_id>/toggle/', views.toggle_actif_distributeur, name='toggle_actif_distributeur'),
]