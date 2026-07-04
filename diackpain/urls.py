from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('users.urls')),
    path('', include('sessions_pain.urls')),
    path('', include('versements.urls')),
    path('', include('boutique.urls')),
    path('clients/', include('clients.urls')),
]
