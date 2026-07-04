from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .forms import LoginForm
from django.views.decorators.http import require_POST
from .decorators import role_required
from .models import Utilisateur

def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    form = LoginForm(request.POST or None)

    if request.method == 'POST':
        if form.is_valid():
            telephone = form.cleaned_data['telephone']
            password  = form.cleaned_data['password']
            user = authenticate(request, username=telephone, password=password)

            if user is not None:
                if user.role == 'distributeur':
                    messages.error(request,
                        "Ce compte est une fiche de distributeur gérée par le patron — "
                        "pas d'espace de connexion personnel.")
                elif not user.is_active:
                    messages.error(request, "Ce compte est désactivé.")
                else:
                    login(request, user)
                    return redirect(get_redirect_by_role(user.role))
            else:
                messages.error(request, "Numéro ou mot de passe incorrect.")

    return render(request, 'users/login.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('login')


@login_required(login_url='/login/')
def dashboard_view(request):
    return redirect(get_redirect_by_role(request.user.role))


@login_required(login_url='/login/')
def dashboard_patron(request):
    from sessions_pain.models import Journee, Session, Retrait, Presence
    from versements.models import Versement
    from users.models import Utilisateur
    from django.utils import timezone

    today = timezone.localdate()

    # Journée du jour — créer si elle n'existe pas
    journee, created = Journee.objects.get_or_create(date=today)

    # Sessions du jour
    session_souba  = Session.objects.filter(journee=journee, type_session='souba').first()
    session_nguone = Session.objects.filter(journee=journee, type_session='nguone').first()

    # Présences du jour (statut/heure d'arrivée par distributeur pour aujourd'hui)
    presences_jour = {
        p.distributeur_id: p
        for p in Presence.objects.filter(journee=journee)
    }

    # Distributeurs (fiches gérées) — la boutique est en pause pour la V2
    # On les affiche TOUS (y compris absents/en retard) ; le statut est
    # juste attaché pour affichage d'étiquette dans le template.
    tous_distributeurs = Utilisateur.objects.filter(
        role='distributeur', is_active=True
    ).order_by('nom')

    distributeurs = []
    for d in tous_distributeurs:
        d.presence_jour = presences_jour.get(d.id)
        distributeurs.append(d)

    # Versements du jour
    versements_jour = Versement.objects.filter(journee=journee).select_related('distributeur')

    # Bilan J-1
    from datetime import timedelta
    hier = today - timedelta(days=1)
    journee_hier = Journee.objects.filter(date=hier).first()
    versements_hier = []
    bilan_hier = {'total_pains': 0, 'attendu': 0, 'verse': 0, 'manquant': 0}
    if journee_hier:
        versements_hier = Versement.objects.filter(journee=journee_hier)
        for v in versements_hier:
            bilan_hier['total_pains'] += v.pains_vendus
            bilan_hier['attendu']     += v.montant_attendu
            bilan_hier['verse']       += v.montant_verse
            bilan_hier['manquant']    += max(0, v.nouveau_reliquat)

    # Reliquats actifs (sur l'ensemble des distributeurs, même absents)
    reliquats = tous_distributeurs.filter(reliquat__gt=0)

    context = {
        'journee':         journee,
        'session_souba':   session_souba,
        'session_nguone':  session_nguone,
        'distributeurs':   distributeurs,
        'versements_jour': list(versements_jour),
        'bilan_hier':      bilan_hier,
        'journee_hier':    journee_hier,
        'reliquats':       reliquats,
        'today':           today,
    }
    return render(request, 'dashboard.html', context)


@login_required(login_url='/login/')
def dashboard_boutique(request):
    from sessions_pain.models import Journee
    from boutique.models import VenteBoutique
    from django.utils import timezone

    today   = timezone.localdate()
    journee = Journee.objects.filter(date=today).first()
    ventes  = VenteBoutique.objects.filter(journee=journee).order_by('-heure') if journee else []

    context = {
        'today':   today,
        'journee': journee,
        'ventes':  ventes,
    }
    return render(request, 'boutique_page.html', context)


def get_redirect_by_role(role):
    redirects = {
        'patron':        'dashboard_patron',
        'gestionnaire':  'dashboard_patron',
        'boutique':      'dashboard_boutique',
    }
    return redirects.get(role, 'login')



@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def fiche_distributeur(request, distrib_id):
    from sessions_pain.models import Journee, Presence
    from sessions_pain.services import stats_presence_mensuelle
    from versements.models import Versement
    from django.utils import timezone
    from datetime import datetime

    distrib = get_object_or_404(Utilisateur, id=distrib_id)
    today   = timezone.localdate()
    journee, _ = Journee.objects.get_or_create(date=today)

    presence, _ = Presence.objects.get_or_create(
        journee=journee, distributeur=distrib,
        defaults={'statut': 'actif'}
    )

    versement_jour = Versement.objects.filter(
        journee=journee, distributeur=distrib
    ).first()

    # Statistiques de présence du mois — navigable via ?mois=YYYY-MM
    mois_str = request.GET.get('mois', '')
    if mois_str:
        try:
            mois_courant = datetime.strptime(mois_str, '%Y-%m').date()
        except ValueError:
            mois_courant = today.replace(day=1)
    else:
        mois_courant = today.replace(day=1)

    stats_presence = stats_presence_mensuelle(
        distrib, mois_courant.year, mois_courant.month
    )

    if mois_courant.month == 1:
        mois_prev = mois_courant.replace(year=mois_courant.year - 1, month=12)
    else:
        mois_prev = mois_courant.replace(month=mois_courant.month - 1)

    if mois_courant.month == 12:
        mois_next = mois_courant.replace(year=mois_courant.year + 1, month=1)
    else:
        mois_next = mois_courant.replace(month=mois_courant.month + 1)

    context = {
        'distrib':        distrib,
        'today':          today,
        'presence':       presence,
        'versement_jour': versement_jour,
        'stats_presence': stats_presence,
        'mois_courant':   mois_courant,
        'mois_prev':      mois_prev,
        'mois_next':      mois_next,
        'mois_est_courant': mois_courant == today.replace(day=1),
    }
    return render(request, 'fiche_distributeur.html', context)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def fiche_distributeur_update(request, distrib_id):
    from sessions_pain.models import Journee, Presence
    from django.utils import timezone

    distrib = get_object_or_404(Utilisateur, id=distrib_id)
    action = request.POST.get('action')

    if action == 'update_prix':
        try:
            distrib.prix_unitaire      = int(request.POST.get('prix_unitaire', distrib.prix_unitaire))
            distrib.commission         = int(request.POST.get('commission', distrib.commission))
            distrib.salaire_journalier = int(request.POST.get('salaire_journalier', distrib.salaire_journalier))
            distrib.save()
            messages.success(request,
                f"Prix et salaire journalier de {distrib.nom} mis à jour.")
        except (ValueError, TypeError):
            messages.error(request, "Valeur invalide.")

    elif action == 'update_statut':
        statut = request.POST.get('statut')
        if statut in ['actif', 'absent', 'retard']:
            today = timezone.localdate()
            journee, _ = Journee.objects.get_or_create(date=today)
            presence, _ = Presence.objects.get_or_create(
                journee=journee, distributeur=distrib,
                defaults={'statut': 'actif'}
            )
            presence.statut = statut
            if statut == 'retard':
                heure = request.POST.get('heure_arrivee')
                presence.heure_arrivee = heure if heure else None
            else:
                presence.heure_arrivee = None
            presence.save()
            messages.success(request,
                f"Statut de {distrib.nom} aujourd'hui : {presence.get_statut_display()}.")

    elif action == 'update_infos':
        distrib.nom = request.POST.get('nom', distrib.nom).strip()
        distrib.telephone = request.POST.get('telephone', distrib.telephone).strip()
        distrib.save()
        messages.success(request, "Informations mises à jour.")

    return redirect('fiche_distributeur', distrib_id=distrib_id)

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def gestion_distributeurs(request):
    """Page de gestion des distributeurs — liste, recherche, ajouter, suspendre."""
    from django.core.paginator import Paginator
    from django.db.models import Sum

    search = request.GET.get('q', '').strip()
    filtre = request.GET.get('filtre', 'tous')

    distributeurs_qs = Utilisateur.objects.filter(role='distributeur').order_by('nom')

    if search:
        distributeurs_qs = distributeurs_qs.filter(nom__icontains=search)

    if filtre == 'actif':
        distributeurs_qs = distributeurs_qs.filter(is_active=True)
    elif filtre == 'suspendu':
        distributeurs_qs = distributeurs_qs.filter(is_active=False)

    paginator = Paginator(distributeurs_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    distributeurs = list(page_obj)
    for d in distributeurs:
        d.reliquat_abs = abs(d.reliquat)

    total       = Utilisateur.objects.filter(role='distributeur').count()
    nb_actifs   = Utilisateur.objects.filter(role='distributeur', is_active=True).count()
    nb_suspendus= total - nb_actifs
    total_reliquats = Utilisateur.objects.filter(
        role='distributeur', reliquat__gt=0
    ).aggregate(total=Sum('reliquat'))['total'] or 0

    context = {
        'distributeurs': distributeurs,
        'page_obj':      page_obj,
        'search':        search,
        'filtre':        filtre,
        'total':         total,
        'nb_actifs':     nb_actifs,
        'nb_suspendus':  nb_suspendus,
        'total_reliquats': total_reliquats,
    }
    return render(request, 'gestion_distributeurs.html', context)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def ajouter_distributeur(request):
    """Crée un nouveau distributeur (fiche gérée, sans connexion possible)."""
    nom       = request.POST.get('nom', '').strip()
    telephone = request.POST.get('telephone', '').strip()
    try:
        prix_unitaire = int(request.POST.get('prix_unitaire', 130))
    except (ValueError, TypeError):
        prix_unitaire = 130

    if not nom or not telephone:
        messages.error(request, "Le nom et le téléphone sont obligatoires.")
        return redirect('gestion_distributeurs')

    if Utilisateur.objects.filter(telephone=telephone).exists():
        messages.error(request, f"Le numéro {telephone} est déjà utilisé.")
        return redirect('gestion_distributeurs')

    distrib = Utilisateur(
        nom=nom,
        telephone=telephone,
        role='distributeur',
        prix_unitaire=prix_unitaire,
        is_active=True,
    )
    # Pas de mot de passe utilisable — fiche gérée sans connexion
    distrib.set_unusable_password()
    distrib.save()

    messages.success(request, f"Distributeur {nom} ajouté avec succès.")
    return redirect('gestion_distributeurs')


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def toggle_actif_distributeur(request, distrib_id):
    """Suspend ou réactive un distributeur (soft delete via is_active)."""
    distrib = get_object_or_404(Utilisateur, id=distrib_id, role='distributeur')
    distrib.is_active = not distrib.is_active
    distrib.save()

    if distrib.is_active:
        messages.success(request, f"{distrib.nom} réactivé.")
    else:
        messages.success(request, f"{distrib.nom} suspendu.")

    return redirect('gestion_distributeurs')
