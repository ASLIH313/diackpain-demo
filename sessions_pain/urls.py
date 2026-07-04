from django.urls import path
from . import views

urlpatterns = [
    path('sessions/',                    views.sessions_view,    name='sessions'),
    path('sessions/<str:type_session>/', views.sessions_view,    name='sessions_type'),
    path('sessions/retrait/ajouter/',                  views.ajouter_retrait,   name='ajouter_retrait'),
    path('sessions/retrait/<int:retrait_id>/valider/', views.valider_retrait,  name='valider_retrait'),
    path('sessions/retrait/<int:retrait_id>/supprimer/', views.supprimer_retrait, name='supprimer_retrait'),
]
