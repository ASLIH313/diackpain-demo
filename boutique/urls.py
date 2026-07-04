from django.urls import path
from . import views

urlpatterns = [
    path('boutique/', views.boutique_page, name='boutique'),
]