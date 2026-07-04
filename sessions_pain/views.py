from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.http import JsonResponse
from django.views.decorators.http import require_POST
import json

from .models import Journee, Session, Retrait, Transfert, Presence
from .services import calculer_total_pains
from users.models import Utilisateur
from users.decorators import role_required
from versements.models import Versement


def get_or_create_session(journee, type_session):
    session, _ = Session.objects.get_or_create(
        journee=journee,
        type_session=type_session
    )
    return session


@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def sessions_view(request, type_session='souba'):
    today = timezone.localdate()

    # Date demandée via ?date=YYYY-MM-DD — par défaut aujourd'hui
    date_str = request.GET.get('date', '')
    if date_str:
        try:
            from datetime import datetime
            date_session = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            date_session = today
    else:
        date_session = today

    # On ne crée la journée que si c'est aujourd'hui (pas de création pour le futur/passé arbitraire)
    if date_session == today:
        journee, _ = Journee.objects.get_or_create(date=date_session)
    else:
        journee = Journee.objects.filter(date=date_session).first()
        if journee is None:
            # Aucune donnée pour cette date — on affiche quand même la page,
            # avec une session "virtuelle" non sauvegardée
            journee = Journee(date=date_session)
            journee.pk = None  # ne pas confondre avec une vraie journée

    if journee.pk:
        session = get_or_create_session(journee, type_session)
    else:
        session = None

    # Distributeurs marqués absents pour CETTE journée précise (date_session) —
    # exclus de la saisie, sans toucher à leur statut "aujourd'hui" global
    absents_ids = set()
    if journee.pk:
        absents_ids = set(
            Presence.objects.filter(
                journee=journee, statut='absent'
            ).values_list('distributeur_id', flat=True)
        )

    distributeurs = Utilisateur.objects.filter(
        role='distributeur',
        is_active=True
    ).exclude(id__in=absents_ids).order_by('nom')

    # Retraits par distributeur pour cette session — UNE requête pour tous
    # les retraits de la session, puis regroupement en Python (au lieu
    # d'une requête par distributeur).
    retraits_par_distrib = {distrib.id: [] for distrib in distributeurs}
    tous_retraits_session = []
    if session:
        tous_retraits_session = list(
            Retrait.objects.filter(session=session)
            .select_related('saisi_par', 'distributeur')
            .order_by('heure')
        )
        for r in tous_retraits_session:
            if r.distributeur_id in retraits_par_distrib:
                retraits_par_distrib[r.distributeur_id].append(r)

    # Distributeurs dont la journée est clôturée pour cette date (ciblée par leur Versement).
    distributeurs_verrouilles_ids = set()
    if journee.pk:
        distributeurs_verrouilles_ids = set(
            Versement.objects.filter(
                journee=journee,
                est_cloture=True,
            ).values_list('distributeur_id', flat=True)
        )

    # Total pains sortis session — réutilise la même liste, pas de requête supplémentaire
    total_pains = calculer_total_pains(tous_retraits_session)

    # Navigation jour précédent / suivant
    from datetime import timedelta
    date_prev = date_session - timedelta(days=1)
    date_next = date_session + timedelta(days=1)
    est_aujourdhui = (date_session == today)
    est_futur       = (date_session > today)

    context = {
        'journee':                      journee if journee.pk else None,
        'session':                      session,
        'type_session':                 type_session,
        'distributeurs':                distributeurs,
        'retraits_par_distrib':         retraits_par_distrib,
        'total_pains':                  total_pains,
        'today':                        today,
        'date_session':                 date_session,
        'date_prev':                    date_prev,
        'date_next':                    date_next,
        'est_aujourdhui':               est_aujourdhui,
        'est_futur':                    est_futur,
        'distributeurs_verrouilles_ids': distributeurs_verrouilles_ids,
    }
    return render(request, 'sessions.html', context)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def ajouter_retrait(request):
    """Enregistre un retrait via formulaire POST. Supporte une date passée."""
    type_session = request.POST.get('type_session', 'souba')
    date_str     = request.POST.get('date_session', '')

    try:
        distributeur_id = request.POST.get('distributeur_id')
        quantite        = int(request.POST.get('quantite', 0))
        type_retrait    = request.POST.get('type_retrait', 'normal')
        note            = request.POST.get('note', '').strip()
        dest_id         = request.POST.get('distributeur_dest_id')

        if quantite <= 0:
            messages.error(request, "La quantité doit être supérieure à 0.")
            return redirect(_redirect_session_url(type_session, date_str))

        # Date cible — par défaut aujourd'hui
        if date_str:
            from datetime import datetime
            date_cible = datetime.strptime(date_str, '%Y-%m-%d').date()
        else:
            date_cible = timezone.localdate()

        journee, _ = Journee.objects.get_or_create(date=date_cible)
        distrib = get_object_or_404(Utilisateur, id=distributeur_id)
        if Versement.objects.filter(journee=journee, distributeur=distrib, est_cloture=True).exists():
            messages.warning(request,
                f"Le compte de {distrib.nom} est déjà clôturé pour le {date_cible.strftime('%d/%m/%Y')} — saisie impossible.")
            return redirect(_redirect_session_url(type_session, date_str))

        session = get_or_create_session(journee, type_session)

        # Sécurité côté serveur : un distributeur absent ce jour-là ne peut
        # recevoir aucune saisie de retrait, même via un appel direct au POST
        if Presence.objects.filter(
            journee=journee, distributeur=distrib, statut='absent'
        ).exists():
            messages.error(request,
                f"{distrib.nom} est marqué absent le {date_cible.strftime('%d/%m/%Y')} — "
                f"saisie de retrait impossible pour cette journée.")
            return redirect(_redirect_session_url(type_session, date_str))

        # Créer le retrait
        retrait = Retrait.objects.create(
            session      = session,
            distributeur = distrib,
            saisi_par    = request.user,
            quantite     = quantite,
            type_retrait = type_retrait,
            note         = note,
        )

        # Si transfert → créer aussi la réception chez le destinataire
        if type_retrait == 'transfert' and dest_id:
            dest = get_object_or_404(Utilisateur, id=dest_id)
            retrait_reception = Retrait.objects.create(
                session      = session,
                distributeur = dest,
                saisi_par    = request.user,
                quantite     = quantite,
                type_retrait = 'reception',
                note         = f"Reçu depuis {distrib.nom}",
            )
            Transfert.objects.create(
                retrait_source      = retrait,
                distributeur_dest   = dest,
                retrait_destination = retrait_reception,
            )

        messages.success(request,
            f"{quantite} pains enregistrés pour {distrib.nom} "
            f"({date_cible.strftime('%d/%m/%Y')}).")

    except (ValueError, TypeError) as e:
        messages.error(request, f"Erreur de saisie : {e}")

    return redirect(_redirect_session_url(type_session, date_str))


def _redirect_session_url(type_session, date_str):
    """Construit l'URL de retour vers la session, en conservant la date si fournie."""
    url = f'/sessions/{type_session}/'
    if date_str:
        url += f'?date={date_str}'
    return url


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def valider_retrait(request, retrait_id):
    """Valide un retrait saisi par un distributeur."""
    if not request.user.peut_valider:
        messages.error(request, "Vous n'avez pas la permission de valider.")
        return redirect('/sessions/souba/')

    retrait = get_object_or_404(Retrait, id=retrait_id)
    if Versement.objects.filter(
        journee=retrait.session.journee,
        distributeur=retrait.distributeur,
        est_cloture=True,
    ).exists():
        messages.warning(request, "La clôture du distributeur bloque cette action.")
        return redirect(f'/sessions/{retrait.session.type_session}/?date={retrait.session.journee.date.isoformat()}')

    retrait.est_valide  = True
    retrait.valide_par  = request.user
    retrait.save()
    messages.success(request, "Retrait validé.")

    type_session = retrait.session.type_session
    date_session = retrait.session.journee.date
    today = timezone.localdate()
    if date_session != today:
        return redirect(f'/sessions/{type_session}/?date={date_session.isoformat()}')
    return redirect(f'/sessions/{type_session}/')

@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def supprimer_retrait(request, retrait_id):
    """Supprime un retrait — réservé au patron/gestionnaire.
    Si le retrait fait partie d'un transfert, supprime aussi la réception liée."""
    if not request.user.peut_valider:
        messages.error(request, "Vous n'avez pas la permission de supprimer.")
        return redirect('/sessions/souba/')

    retrait = get_object_or_404(Retrait, id=retrait_id)
    if Versement.objects.filter(
        journee=retrait.session.journee,
        distributeur=retrait.distributeur,
        est_cloture=True,
    ).exists():
        messages.warning(request, "La clôture du distributeur bloque cette action.")
        return redirect(f'/sessions/{retrait.session.type_session}/?date={retrait.session.journee.date.isoformat()}')

    type_session = retrait.session.type_session
    date_session = retrait.session.journee.date
    nom = retrait.distributeur.nom
    quantite = retrait.quantite

    # Si c'est un transfert, supprimer aussi la réception associée
    transfert = Transfert.objects.filter(retrait_source=retrait).first()
    if transfert and transfert.retrait_destination:
        transfert.retrait_destination.delete()

    # Si c'est une réception, supprimer aussi le transfert source associé
    transfert_dest = Transfert.objects.filter(retrait_destination=retrait).first()
    if transfert_dest:
        if transfert_dest.retrait_source:
            transfert_dest.retrait_source.delete()
        transfert_dest.delete()

    if transfert:
        transfert.delete()

    retrait.delete()

    messages.success(request, f"Retrait de {quantite} pains ({nom}) supprimé.")

    today = timezone.localdate()
    if date_session != today:
        return redirect(f'/sessions/{type_session}/?date={date_session.isoformat()}')
    return redirect(f'/sessions/{type_session}/')
