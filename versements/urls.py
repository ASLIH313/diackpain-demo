from django.urls import path
from . import views

urlpatterns = [
    path('cloture/',                                views.cloture_view,             name='cloture'),
    path('cloture/<int:distrib_id>/',               views.cloture_detail,           name='cloture_detail'),
    path('cloture/<int:distrib_id>/sauvegarder/',   views.sauvegarder_versement,    name='sauvegarder_versement'),
    path('cloture/<int:distrib_id>/deverrouiller/', views.deverrouiller_versement,  name='deverrouiller_versement'),
    path('historique/',                             views.historique_view,          name='historique'),
    # Fiches de paie (patron only)
    path('paie/',                                   views.fiche_paie_liste,         name='fiche_paie_liste'),
    path('paie/<int:distrib_id>/',                  views.fiche_paie_detail,        name='fiche_paie_detail'),
    path('paie/<int:distrib_id>/verser/',           views.marquer_paie_versee,      name='marquer_paie_versee'),
]
