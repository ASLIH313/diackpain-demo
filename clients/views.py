#clients/views
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from django.db.models import Sum, Count, Q
from django.db import transaction
from django.utils.http import url_has_allowed_host_and_scheme
from django.urls import reverse
from urllib.parse import urlencode
from datetime import datetime, timedelta

from users.decorators import role_required
from users.models import Utilisateur
from sessions_pain.models import Journee, Session
from .models import Client, RetraitClient, VersementClient, HistoriqueVersementClient
from .services import calculer_pains_client, retraits_client_session


def _build_cloture_redirect(client, date_str=None, edit=False):
    """Construit une URL de redirection vers la page de clôture d'un client."""
    url = reverse('cloture_client_detail', args=[client.id])
    params = []
    if date_str:
        params.append(f'date={date_str}')
    if edit:
        params.append('edit=1')
    if params:
        url = f'{url}?{"&".join(params)}'
    return url


def _redirect_client_action(request, client_id):
    """
    Construit l'URL de retour après une action sur un RetraitClient
    (ajout / validation / suppression / modification).

    Si l'action vient de la page de saisie (sessions clients), on renvoie
    vers cette page avec le distributeur/session/date conservés.
    Sinon (ex: depuis la fiche client), on retombe sur client_detail.
    """
    distrib_id   = request.POST.get('distributeur_id')
    type_session = request.POST.get('type_session') or request.POST.get('session')
    date_str     = request.POST.get('date_session') or request.POST.get('date')

    if distrib_id and type_session:
        # distrib_id doit être un entier valide, sinon on ignore (évite toute
        # injection de paramètres/valeur non prévue dans l'URL de redirection).
        try:
            distrib_id = int(distrib_id)
        except (ValueError, TypeError):
            return redirect('client_detail', client_id=client_id)

        if type_session not in ('souba', 'nguone'):
            type_session = 'souba'

        params = {'distributeur': distrib_id, 'session': type_session}
        if date_str:
            params['date'] = date_str
        return redirect(f"{reverse('saisie_client')}?{urlencode(params)}")

    return redirect('client_detail', client_id=client_id)


# ─────────────────────────────────────────────────────────────────────────────
# ACCUEIL CLIENTS (dashboard)
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def clients_liste(request):
    """Accueil clients : reliquats actifs, stats, liste groupée par distributeur."""
    distributeurs = Utilisateur.objects.filter(
        role='distributeur', is_active=True
    ).prefetch_related('clients').order_by('nom')

    groupes = []
    total_clients     = 0
    total_reliquats   = 0
    clients_reliquat  = []

    for d in distributeurs:
        clients = d.clients.filter(is_active=True)
        if clients.exists():
            groupes.append({
                'distributeur': d,
                'clients':      clients,
                'nb_clients':   clients.count(),
            })
            total_clients += clients.count()
            for c in clients:
                if c.reliquat > 0:
                    total_reliquats += c.reliquat
                    clients_reliquat.append(c)

    return render(request, 'clients_liste.html', {
        'groupes':          groupes,
        'total_clients':    total_clients,
        'total_reliquats':  total_reliquats,
        'clients_reliquat': clients_reliquat,
    })


# ─────────────────────────────────────────────────────────────────────────────
# GESTION CLIENTS (admin/liste plate)
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def gestion_clients(request):
    """Liste plate de tous les clients avec filtres, recherche, tri, stats."""
    search     = request.GET.get('q', '').strip()
    filtre     = request.GET.get('filtre', 'actif')
    distrib_id = request.GET.get('distributeur', '').strip()
    tri        = request.GET.get('tri', 'nom')
    date_debut = request.GET.get('date_debut', '').strip()
    date_fin   = request.GET.get('date_fin', '').strip()

    clients_qs = Client.objects.select_related('distributeur')

    if search:
        clients_qs = clients_qs.filter(
            Q(nom__icontains=search) | Q(distributeur__nom__icontains=search)
        )

    if filtre == 'actif':
        clients_qs = clients_qs.filter(is_active=True)
    elif filtre == 'inactif':
        clients_qs = clients_qs.filter(is_active=False)
    elif filtre == 'reliquat':
        clients_qs = clients_qs.filter(reliquat__gt=0)
    # 'tous' → pas de filtre supplémentaire

    if distrib_id:
        clients_qs = clients_qs.filter(distributeur_id=distrib_id)

    if date_debut:
        try:
            clients_qs = clients_qs.filter(date_creation__date__gte=date_debut)
        except (ValueError, TypeError):
            pass
    if date_fin:
        try:
            clients_qs = clients_qs.filter(date_creation__date__lte=date_fin)
        except (ValueError, TypeError):
            pass

    if tri == 'reliquat':
        clients_qs = clients_qs.order_by('-reliquat', 'nom')
    elif tri == 'recent':
        clients_qs = clients_qs.order_by('-date_creation')
    elif tri == 'ancien':
        clients_qs = clients_qs.order_by('date_creation')
    elif tri == 'distributeur':
        clients_qs = clients_qs.order_by('distributeur__nom', 'nom')
    else:
        clients_qs = clients_qs.order_by('nom')

    total        = Client.objects.count()
    nb_actifs    = Client.objects.filter(is_active=True).count()
    nb_inactifs  = Client.objects.filter(is_active=False).count()
    total_reliquats = Client.objects.filter(
        is_active=True, reliquat__gt=0
    ).aggregate(s=Sum('reliquat'))['s'] or 0

    paginator = Paginator(clients_qs, 20)
    page_obj  = paginator.get_page(request.GET.get('page'))

    return render(request, 'gestion_clients.html', {
        'clients':         page_obj,
        'page_obj':        page_obj,
        'search':          search,
        'filtre':          filtre,
        'distrib_id':      distrib_id,
        'tri':             tri,
        'date_debut':      date_debut,
        'date_fin':        date_fin,
        'total':           total,
        'nb_actifs':       nb_actifs,
        'nb_inactifs':     nb_inactifs,
        'total_reliquats': total_reliquats,
        'distributeurs':   Utilisateur.objects.filter(
                               role='distributeur', is_active=True
                           ).order_by('nom'),
    })


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def toggle_actif_client(request, client_id):
    """Activer / désactiver un client."""
    client = get_object_or_404(Client, id=client_id)
    client.is_active = not client.is_active
    client.save()
    etat = 'réactivé' if client.is_active else 'désactivé'
    messages.success(request, f"Client « {client.nom} » {etat}.")

    next_url = request.POST.get('next', '')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect('gestion_clients')


# ─────────────────────────────────────────────────────────────────────────────
# FICHE CLIENT
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def client_detail(request, client_id):
    """Fiche détaillée d'un client : infos + activité du jour + historique versements."""
    client = get_object_or_404(Client, id=client_id)
    historique = VersementClient.objects.filter(
        client=client
    ).select_related('journee', 'saisi_par').order_by('-journee__date')

    today   = timezone.localdate()
    hier    = today - timedelta(days=1)
    journee       = Journee.objects.filter(date=today).first()
    journee_hier  = Journee.objects.filter(date=hier).first()

    total_souba, total_nguone_veille = calculer_pains_client(client, journee, journee_hier)
    retraits_souba         = retraits_client_session(client, journee, 'souba')
    retraits_nguone_veille = retraits_client_session(client, journee_hier, 'nguone') if journee_hier else []
    retraits_jour = sorted(
        list(retraits_souba) + list(retraits_nguone_veille),
        key=lambda r: r.heure, reverse=True
    )

    return render(request, 'client_detail.html', {
        'client':                 client,
        'historique':              historique,
        'today':                   today,
        'total_souba':             total_souba,
        'total_nguone_veille':     total_nguone_veille,
        'retraits_jour':           retraits_jour,
    })


# ─────────────────────────────────────────────────────────────────────────────
# NOUVEAU CLIENT
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def nouveau_client(request):
    """Créer un nouveau client pour un distributeur."""
    distributeurs = Utilisateur.objects.filter(
        role='distributeur', is_active=True
    ).order_by('nom')

    if request.method == 'POST':
        try:
            nom        = request.POST.get('nom', '').strip()
            distrib_id = int(request.POST.get('distributeur_id'))
            prix_custom = request.POST.get('prix_unitaire', '').strip()

            if not nom:
                messages.error(request, "Le nom est obligatoire.")
                return redirect('nouveau_client')

            distributeur = get_object_or_404(
                Utilisateur, id=distrib_id, role='distributeur'
            )
            prix = int(prix_custom) if prix_custom else distributeur.prix_unitaire

            Client.objects.create(
                nom=nom,
                distributeur=distributeur,
                prix_unitaire=prix,
            )
            messages.success(request, f"Client « {nom} » créé.")
            return redirect('clients_liste')

        except (ValueError, TypeError) as e:
            messages.error(request, f"Données invalides : {e}")

    return render(request, 'nouveau_client.html', {
        'distributeurs': distributeurs,
    })


# ─────────────────────────────────────────────────────────────────────────────
# MODIFIER CLIENT
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def modifier_client(request, client_id):
    """Modifier les infos d'un client."""
    client = get_object_or_404(Client, id=client_id)

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'update_infos':
            try:
                nom       = request.POST.get('nom', '').strip()
                prix      = int(request.POST.get('prix_unitaire', client.prix_unitaire))
                if not nom:
                    messages.error(request, "Le nom est obligatoire.")
                    return redirect('modifier_client', client_id=client_id)
                client.nom                 = nom
                client.prix_unitaire       = prix
                client.save()
                messages.success(request, f"Client « {client.nom} » mis à jour.")
            except (ValueError, TypeError):
                messages.error(request, "Valeur invalide.")

        elif action == 'desactiver':
            client.is_active = False
            client.save()
            messages.success(request, f"Client « {client.nom} » désactivé.")
            return redirect('clients_liste')

        return redirect('client_detail', client_id=client_id)

    return render(request, 'modifier_client.html', {'client': client})


# ─────────────────────────────────────────────────────────────────────────────
# SAISIE PAINS CLIENT
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def saisie_client(request):
    """Saisir les pains d'un ou plusieurs clients pour une session donnée."""
    today    = timezone.localdate()
    date_str = request.GET.get('date', '')
    if date_str:
        try:
            date_session = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            date_session = today
    else:
        date_session = today

    if date_session == today:
        journee, _ = Journee.objects.get_or_create(date=date_session)
    else:
        journee = Journee.objects.filter(date=date_session).first()

    distributeurs = Utilisateur.objects.filter(
        role='distributeur', is_active=True
    ).order_by('nom')

    distrib_id   = request.GET.get('distributeur')
    type_session = request.GET.get('session', 'souba')

    clients      = []
    session      = None
    distributeur = None

    if distrib_id:
        distributeur = get_object_or_404(
            Utilisateur, id=distrib_id, role='distributeur'
        )
        clients = Client.objects.filter(
            distributeur=distributeur, is_active=True
        ).order_by('nom')

        if journee:
            session, _ = Session.objects.get_or_create(
                journee=journee,
                type_session=type_session,
            )

    if request.method == 'POST' and session:
        nb_saisis = 0
        for client in clients:
            qte_normale = request.POST.get(f'normal_{client.id}', '').strip()
            qte_retour  = request.POST.get(f'retour_{client.id}', '').strip()

            if qte_normale:
                try:
                    qte = int(qte_normale)
                except (ValueError, TypeError):
                    qte = 0
                if qte > 0:
                    RetraitClient.objects.create(
                        client=client,
                        session=session,
                        quantite=qte,
                        type_retrait='normal',
                        saisi_par=request.user,
                    )
                    nb_saisis += 1

            if qte_retour:
                try:
                    qte = int(qte_retour)
                except (ValueError, TypeError):
                    qte = 0
                if qte > 0:
                    RetraitClient.objects.create(
                        client=client,
                        session=session,
                        quantite=qte,
                        type_retrait='retour',
                        saisi_par=request.user,
                    )

        if nb_saisis:
            messages.success(request, f"{nb_saisis} saisie(s) enregistrée(s).")
        return redirect(
            f"{request.path}?distributeur={distrib_id}&session={type_session}&date={date_session.isoformat()}"
        )

    retraits_existants = {}
    totaux_client = {}
    if session and clients:
        for r in RetraitClient.objects.filter(
            session=session, client__in=clients
        ).select_related('client'):
            retraits_existants.setdefault(r.client_id, []).append(r)
            totaux_client[r.client_id] = totaux_client.get(r.client_id, 0) + r.quantite

    total_saisis = 0
    if journee:
        sessions_today = Session.objects.filter(journee=journee, type_session=type_session)
        total_saisis = RetraitClient.objects.filter(
            session__in=sessions_today,
            type_retrait='normal',
        ).values('client').distinct().count()

    return render(request, 'saisie_client.html', {
        'distributeurs':      distributeurs,
        'distributeur':       distributeur,
        'clients':            clients,
        'session':            session,
        'type_session':       type_session,
        'journee':            journee,
        'retraits_existants': retraits_existants,
        'totaux_client':      totaux_client,
        'today':              today,
        'total_saisis':       total_saisis,
        'date_session':       date_session,
        'date_prev':          date_session - timedelta(days=1),
        'date_next':          date_session + timedelta(days=1),
        'est_aujourdhui':     date_session == today,
        'est_futur':          date_session > today,
    })


# ─────────────────────────────────────────────────────────────────────────────
# CLÔTURE CLIENTS — liste
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def cloture_clients(request):
    """Liste de tous les clients actifs avec leur statut de clôture pour la date choisie."""
    search   = request.GET.get('q', '').strip()
    date_str = request.GET.get('date', '').strip()
    today = timezone.localdate()

    if date_str:
        try:
            date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            date_cloture = today
    else:
        date_cloture = today

    journee = Journee.objects.filter(date=date_cloture).first()

    clients_qs = Client.objects.filter(is_active=True).select_related('distributeur').order_by('nom')
    if search:
        clients_qs = clients_qs.filter(
            Q(nom__icontains=search) | Q(distributeur__nom__icontains=search)
        )

    versements_map = {}
    if journee:
        versements_map = {
            v.client_id: v
            for v in VersementClient.objects.filter(journee=journee)
        }

    a_cloturer = [
        {'client': c, 'versement': versements_map.get(c.id)}
        for c in clients_qs
    ]

    date_prev = date_cloture - timedelta(days=1)
    date_next = date_cloture + timedelta(days=1)

    return render(request, 'cloture_clients.html', {
        'a_cloturer':     a_cloturer,
        'search':         search,
        'date_cloture':   date_cloture,
        'date_prev':      date_prev,
        'date_next':      date_next,
        'est_aujourdhui': date_cloture == today,
        'est_futur':      date_cloture > today,
    })


# ─────────────────────────────────────────────────────────────────────────────
# CLÔTURE CLIENTS — détail d'un client (formulaire complet)
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def cloture_client_detail(request, client_id):
    """Fiche de clôture d'un client pour la date choisie (par défaut aujourd'hui)."""
    today = timezone.localdate()

    date_str = request.GET.get('date', '')
    if date_str:
        try:
            date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            date_cloture = today
    else:
        date_cloture = today

    hier    = date_cloture - timedelta(days=1)
    client  = get_object_or_404(Client, id=client_id, is_active=True)

    # Lecture seule : on ne crée plus rien en base sur un simple GET.
    journee      = Journee.objects.filter(date=date_cloture).first()
    journee_hier = Journee.objects.filter(date=hier).first()

    total_souba, total_nguone_veille = calculer_pains_client(client, journee, journee_hier)
    total_parti = total_souba + total_nguone_veille

    retraits_souba = retraits_client_session(client, journee, 'souba')
    retraits_nguone_veille = retraits_client_session(client, journee_hier, 'nguone') if journee_hier else []

    if not journee and date_cloture != today:
        messages.warning(request, f"Aucune donnée pour le {date_cloture.strftime('%d/%m/%Y')}.")
        return redirect('cloture_clients')

    # Versement existant (lecture seule) ou instance non sauvegardée pour l'affichage.
    versement = None
    if journee:
        versement = VersementClient.objects.filter(journee=journee, client=client).first()

    if versement is None:
        # Rien en base : on construit un objet en mémoire (jamais persisté ici)
        # uniquement pour l'affichage — la création réelle se fait au POST
        # (sauvegarder_versement_client), jamais sur un GET.
        versement = VersementClient(
            client=client,
            pains_souba=total_souba,
            pains_nguone_veille=total_nguone_veille,
            prix_unitaire=client.prix_unitaire,
            reliquat_precedent=client.reliquat,
        )
        versement.calculer()
        frais_lines = []
        historique_corrections = []
    else:
        if not versement.est_cloture:
            # Affichage à jour sans écrire en base : on recalcule en mémoire.
            versement.pains_souba         = total_souba
            versement.pains_nguone_veille = total_nguone_veille
            versement.prix_unitaire       = client.prix_unitaire
            versement.calculer()
        frais_lines = versement.frais_lines.all()
        historique_corrections = versement.historique_corrections.select_related('modifie_par').all()

    # Verrouillage : si déjà clôturé et pas explicitement déverrouillé via ?edit=1
    edit_mode  = request.GET.get('edit') == '1'
    verrouille = versement.est_cloture and not edit_mode

    date_prev = date_cloture - timedelta(days=1)
    date_next = date_cloture + timedelta(days=1)
    est_aujourdhui = (date_cloture == today)
    est_futur      = (date_cloture > today)

    return render(request, 'cloture_client_detail.html', {
        'today':                   today,
        'journee':                 journee,
        'client':                  client,
        'versement':               versement,
        'retraits_souba':          retraits_souba,
        'retraits_nguone_veille':  retraits_nguone_veille,
        'total_souba':             total_souba,
        'total_nguone_veille':     total_nguone_veille,
        'total_parti':             total_parti,
        'date_cloture':            date_cloture,
        'date_prev':               date_prev,
        'date_next':               date_next,
        'est_aujourdhui':          est_aujourdhui,
        'est_futur':               est_futur,
        'verrouille':              verrouille,
        'edit_mode':               edit_mode,
        'frais_lines':             frais_lines,
        'historique_corrections':  historique_corrections,
    })

@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def sauvegarder_versement_client(request, client_id):
    """Sauvegarde frais + versement réel, calcule écart, verrouille si clôture."""
    today = timezone.localdate()
    client = get_object_or_404(Client, id=client_id, is_active=True)

    date_str = request.POST.get('date_cloture', '')
    if date_str:
        try:
            date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            messages.error(request, "Date invalide.")
            return redirect('cloture_clients')
    else:
        date_cloture = today

    journee, _ = Journee.objects.get_or_create(date=date_cloture)
    redirect_url = f"{reverse('cloture_client_detail', args=[client.id])}?date={date_cloture.isoformat()}"

    hier = date_cloture - timedelta(days=1)
    journee_hier = Journee.objects.filter(date=hier).first()
    total_souba, total_nguone_veille = calculer_pains_client(client, journee, journee_hier)

    versement, created = VersementClient.objects.get_or_create(
        journee=journee,
        client=client,
        defaults={
            'pains_souba':         total_souba,
            'pains_nguone_veille': total_nguone_veille,
            'prix_unitaire':       client.prix_unitaire,
            'reliquat_precedent':  client.reliquat,
        }
    )

    edit_mode = request.POST.get('edit') == '1'
    if versement.est_cloture and not edit_mode:
        messages.warning(request, "Cette journée est déjà clôturée. Déverrouillez-la pour modifier.")
        return redirect(redirect_url)

    etait_deja_cloture   = versement.est_cloture
    ancien_montant_verse = versement.montant_verse
    ancien_reliquat      = versement.nouveau_reliquat

    if not versement.est_cloture:
        versement.pains_souba         = total_souba
        versement.pains_nguone_veille = total_nguone_veille
        versement.prix_unitaire       = client.prix_unitaire
        if created:
            versement.reliquat_precedent = client.reliquat

    try:
        import json
        from .models import VersementClientFrais

        with transaction.atomic():
            try:
                pains_retournes = int(request.POST.get('pains_retournes', 0) or 0)
            except (ValueError, TypeError):
                pains_retournes = 0
            versement.pains_retournes = max(0, pains_retournes)

            try:
                montant_verse = int(request.POST.get('montant_verse', 0) or 0)
            except (ValueError, TypeError):
                montant_verse = 0
            versement.montant_verse = max(0, montant_verse)

            frais_items_raw = request.POST.get('frais_items', '')
            if frais_items_raw:
                try:
                    items = json.loads(frais_items_raw)
                except Exception:
                    items = []
            else:
                items = []
                try:
                    legacy = int(request.POST.get('frais', versement.frais) or 0)
                except (ValueError, TypeError):
                    legacy = 0
                if legacy:
                    items = [{'amount': legacy, 'text': 'Frais'}]

            versement.frais = 0
            versement.frais_lines.all().delete()
            total_frais = 0
            for it in items:
                amt = int(it.get('amount') or 0)
                lbl = it.get('text') or it.get('label') or ''
                if amt > 0:
                    VersementClientFrais.objects.create(versement=versement, amount=amt, label=lbl)
                    total_frais += amt
            versement.frais = total_frais

            versement.calculer()
            versement.saisi_par = request.user

            action = request.POST.get('action', 'sauvegarder')
            if action == 'cloture':
                versement.est_cloture  = True
                versement.valide_par   = request.user
                versement.date_cloture = timezone.now()

                # Ne mettre à jour le reliquat global du client QUE si cette
                # journée est bien la plus récente clôturée pour lui.
                derniere_cloture = VersementClient.objects.filter(
                    client=client, est_cloture=True
                ).exclude(pk=versement.pk).order_by('-journee__date').first()
                if not derniere_cloture or derniere_cloture.journee.date <= journee.date:
                    client.reliquat = versement.nouveau_reliquat
                    client.save()

                messages.success(
                    request,
                    f"{'Re-' if edit_mode else ''}Clôture de {client.nom} enregistrée. "
                    f"Reliquat : {versement.nouveau_reliquat} F"
                )
            else:
                messages.success(request, "Données sauvegardées.")

            versement.save()

            if etait_deja_cloture:
                HistoriqueVersementClient.objects.create(
                    versement             = versement,
                    modifie_par           = request.user,
                    ancien_montant_verse  = ancien_montant_verse,
                    nouveau_montant_verse = versement.montant_verse,
                    ancien_reliquat       = ancien_reliquat,
                    nouveau_reliquat      = versement.nouveau_reliquat,
                )

    except (ValueError, TypeError) as e:
        messages.error(request, f"Erreur : {e}")

    return redirect(redirect_url)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def deverrouiller_versement_client(request, client_id):
    """Déverrouille la clôture d'un client pour une date donnée."""
    client = get_object_or_404(Client, id=client_id, is_active=True)

    date_str = request.POST.get('date', '')
    try:
        date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else timezone.localdate()
    except ValueError:
        date_cloture = timezone.localdate()

    journee = Journee.objects.filter(date=date_cloture).first()
    versement = VersementClient.objects.filter(client=client, journee=journee, est_cloture=True).first() if journee else None

    if not versement:
        messages.warning(request, "Aucun versement clôturé à déverrouiller pour cette date.")
        return redirect(f"{reverse('cloture_client_detail', args=[client.id])}?date={date_cloture.isoformat()}")

    versement.est_cloture  = False
    versement.date_cloture = None
    versement.save()
    messages.info(
        request,
        f"Versement de {client.nom} déverrouillé — reliquat recalculé à la prochaine clôture."
    )
    return redirect(f"{reverse('cloture_client_detail', args=[client.id])}?date={date_cloture.isoformat()}&edit=1")


# ─────────────────────────────────────────────────────────────────────────────
# HISTORIQUE CLIENTS
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def historique_clients(request):
    """Historique de tous les versements clients : filtres, tri, pagination."""
    today = timezone.localdate()

    # ── Filtres ──────────────────────────────────────────────────────────────
    search     = request.GET.get('q', '').strip()
    filtre     = request.GET.get('filtre', 'tous')
    tri        = request.GET.get('tri', 'date_desc')
    distrib_id = request.GET.get('distributeur', '')

    # ── Résumé mensuel ───────────────────────────────────────────────────────
    try:
        mois_filtre  = int(request.GET.get('mois', today.month))
        annee_filtre = int(request.GET.get('annee', today.year))
    except (ValueError, TypeError):
        mois_filtre  = today.month
        annee_filtre = today.year

    if mois_filtre == 1:
        mois_prev, annee_prev = 12, annee_filtre - 1
    else:
        mois_prev, annee_prev = mois_filtre - 1, annee_filtre
    if mois_filtre == 12:
        mois_next, annee_next = 1, annee_filtre + 1
    else:
        mois_next, annee_next = mois_filtre + 1, annee_filtre

    versements_mois = VersementClient.objects.filter(
        journee__date__year=annee_filtre,
        journee__date__month=mois_filtre,
    )
    resume_mensuel = versements_mois.aggregate(
        nb_clotures    = Count('id', filter=Q(est_cloture=True)),
        total_attendu  = Sum('montant_attendu'),
        total_verse    = Sum('montant_verse'),
        total_reliquat = Sum('nouveau_reliquat'),
        total_pains    = Sum('pains_vendus'),
    )
    resume_mensuel['nb_clotures'] = resume_mensuel['nb_clotures'] or 0
    resume_mensuel['total_attendu'] = resume_mensuel['total_attendu'] or 0
    resume_mensuel['total_verse']   = resume_mensuel['total_verse'] or 0
    resume_mensuel['total_reliquat']= resume_mensuel['total_reliquat'] or 0
    resume_mensuel['total_pains']   = resume_mensuel['total_pains'] or 0

    # ── Liste versements ─────────────────────────────────────────────────────
    versements = VersementClient.objects.select_related(
        'client', 'client__distributeur', 'journee', 'valide_par'
    )

    if search:
        versements = versements.filter(
            Q(client__nom__icontains=search) |
            Q(client__distributeur__nom__icontains=search)
        )
    if distrib_id:
        versements = versements.filter(client__distributeur__id=distrib_id)
    if filtre == 'solde':
        versements = versements.filter(est_cloture=True, nouveau_reliquat=0)
    elif filtre == 'reliquat':
        versements = versements.filter(nouveau_reliquat__gt=0)
    elif filtre == 'attente':
        versements = versements.filter(est_cloture=False)

    if tri == 'date_asc':
        versements = versements.order_by('journee__date')
    elif tri == 'montant_desc':
        versements = versements.order_by('-montant_attendu')
    elif tri == 'nom':
        versements = versements.order_by('client__nom')
    elif tri == 'reliquat':
        versements = versements.order_by('-nouveau_reliquat')
    else:
        versements = versements.order_by('-journee__date')

    synthese = VersementClient.objects.aggregate(
        total_attendu  = Sum('montant_attendu'),
        total_verse    = Sum('montant_verse'),
        total_reliquat = Sum('nouveau_reliquat'),
    )

    paginator = Paginator(versements, 20)
    page_obj  = paginator.get_page(request.GET.get('page'))

    MOIS_FR = [
        '', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
        'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre',
    ]

    return render(request, 'historique_clients.html', {
        # Résumé mensuel
        'resume_mensuel': resume_mensuel,
        'mois_filtre':    mois_filtre,
        'annee_filtre':   annee_filtre,
        'mois_nom':       MOIS_FR[mois_filtre],
        'mois_prev':      mois_prev,
        'annee_prev':     annee_prev,
        'mois_next':      mois_next,
        'annee_next':     annee_next,
        # Liste
        'versements':     page_obj,
        'page_obj':       page_obj,
        'synthese':       synthese,
        'distributeurs':  Utilisateur.objects.filter(
                              role='distributeur', is_active=True
                          ).order_by('nom'),
        'search':         search,
        'filtre':         filtre,
        'tri':            tri,
        'distrib_id':     distrib_id,
    })


# ───────────────────────────────────────────────────────────────────────────── 


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def ajouter_retrait_client(request):
    """Enregistre un retrait (ou retour) de pains pour un client."""
    from datetime import datetime as dt
    client_id    = request.POST.get('client_id')
    date_str     = request.POST.get('date_session', '')
    type_session = request.POST.get('type_session', 'souba')
    type_retrait = request.POST.get('type_retrait', 'normal')
    client       = get_object_or_404(Client, id=client_id)

    try:
        quantite = int(request.POST.get('quantite', 0))
    except (ValueError, TypeError):
        quantite = 0

    if quantite <= 0:
        messages.error(request, "La quantité doit être supérieure à 0.")
        return redirect('client_detail', client_id=client.id)

    date_cible = dt.strptime(date_str, '%Y-%m-%d').date() if date_str else timezone.localdate()
    journee, _ = Journee.objects.get_or_create(date=date_cible)
    session, _ = Session.objects.get_or_create(journee=journee, type_session=type_session)

    RetraitClient.objects.create(
        client=client, session=session,
        quantite=quantite, type_retrait=type_retrait,
        saisi_par=request.user,
    )
    messages.success(request, f"{quantite} pains enregistrés pour {client.nom}.")
    return _redirect_client_action(request, client.id)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def valider_retrait_client(request, retrait_id):
    """Valide un retrait client en attente."""
    retrait = get_object_or_404(RetraitClient, id=retrait_id)
    retrait.est_valide = True
    retrait.save()
    messages.success(request, "Retrait validé.")
    return _redirect_client_action(request, retrait.client_id)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def supprimer_retrait_client(request, retrait_id):
    """Supprime un retrait client."""
    retrait   = get_object_or_404(RetraitClient, id=retrait_id)
    client_id = retrait.client_id
    quantite  = retrait.quantite
    retrait.delete()
    messages.success(request, f"Retrait de {quantite} pains supprimé.")
    return _redirect_client_action(request, client_id)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def modifier_retrait_client(request, retrait_id):
    """Modifie la quantité d'un retrait client déjà enregistré."""
    retrait = get_object_or_404(RetraitClient, id=retrait_id)

    # Le champ peut être générique ('quantite', ex: depuis client_detail) ou
    # nommé par retrait ('quantite_<id>', ex: depuis saisie_client où
    # plusieurs lignes cohabitent dans le même <form>).
    raw = request.POST.get(f'quantite_{retrait_id}')
    if raw is None:
        raw = request.POST.get('quantite', 0)
    try:
        nouvelle_quantite = int(raw)
    except (ValueError, TypeError):
        nouvelle_quantite = 0

    if nouvelle_quantite <= 0:
        messages.error(request, "La quantité doit être supérieure à 0.")
        return _redirect_client_action(request, retrait.client_id)

    retrait.quantite = nouvelle_quantite
    retrait.save(update_fields=['quantite'])
    messages.success(request, f"Retrait mis à jour : {nouvelle_quantite} pains pour {retrait.client.nom}.")
    return _redirect_client_action(request, retrait.client_id)