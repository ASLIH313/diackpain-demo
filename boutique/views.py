from django.shortcuts import render
from users.decorators import role_required


@role_required('patron', 'gestionnaire')
def boutique_page(request):
    return render(request, 'boutique_page.html')