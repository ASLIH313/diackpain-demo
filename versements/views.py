#versements/views
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.db import transaction
from datetime import timedelta, datetime

from .models import Versement, HistoriqueVersement, FichePaie
from .services import calculer_fiche_paie, calculer_resume_mensuel
from sessions_pain.models import Journee, Session, Retrait, Presence
from sessions_pain.services import calculer_total_pains
from users.models import Utilisateur
from users.decorators import role_required


@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def cloture_view(request):
    """Liste tous les distributeurs avec leur statut de versement pour la date choisie."""
    today = timezone.localdate()

    date_str = request.GET.get('date', '')
    if date_str:
        try:
            from datetime import datetime
            date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            date_cloture = today
    else:
        date_cloture = today

    journee = Journee.objects.filter(date=date_cloture).first()

    # Distributeurs marqués absents pour cette journée précise — exclus de la clôture
    absents_ids = set()
    if journee:
        absents_ids = set(
            Presence.objects.filter(
                journee=journee, statut='absent'
            ).values_list('distributeur_id', flat=True)
        )

    distributeurs = Utilisateur.objects.filter(
        role='distributeur',
        is_active=True
    ).exclude(id__in=absents_ids).order_by('nom')

    # Préparer les données de versement pour chaque distributeur — UNE
    # requête pour tous les versements de la journée, regroupés en Python
    # (au lieu d'une requête par distributeur).
    versements_map = {}
    if journee:
        versements_map = {
            v.distributeur_id: v
            for v in Versement.objects.filter(journee=journee)
        }

    versements_data = [
        {'distributeur': distrib, 'versement': versements_map.get(distrib.id)}
        for distrib in distributeurs
    ]

    date_prev = date_cloture - timedelta(days=1)
    date_next = date_cloture + timedelta(days=1)
    est_aujourdhui = (date_cloture == today)
    est_futur      = (date_cloture > today)

    context = {
        'today':           today,
        'journee':         journee,
        'versements_data': versements_data,
        'date_cloture':    date_cloture,
        'date_prev':       date_prev,
        'date_next':       date_next,
        'est_aujourdhui':  est_aujourdhui,
        'est_futur':       est_futur,
    }
    return render(request, 'cloture.html', context)


@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def cloture_detail(request, distrib_id):
    """Fiche de clôture d'un distributeur pour la date choisie (par défaut aujourd'hui)."""
    today = timezone.localdate()

    date_str = request.GET.get('date', '')
    if date_str:
        try:
            from datetime import datetime
            date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            date_cloture = today
    else:
        date_cloture = today

    hier    = date_cloture - timedelta(days=1)
    journee = Journee.objects.filter(date=date_cloture).first()
    distrib = get_object_or_404(Utilisateur, id=distrib_id)

    # Lecture seule : on ne crée plus rien en base sur un simple GET.
    if not journee and date_cloture != today:
        messages.warning(request,
            f"Aucune donnée pour le {date_cloture.strftime('%d/%m/%Y')}.")
        return redirect('cloture')

    # Distributeurs marqués absents pour cette journée précise (date_cloture)
    absents_ids = set()
    if journee:
        absents_ids = set(
            Presence.objects.filter(
                journee=journee, statut='absent'
            ).values_list('distributeur_id', flat=True)
        )
    if distrib.id in absents_ids:
        messages.warning(request,
            f"{distrib.nom} est marqué absent le {date_cloture.strftime('%d/%m/%Y')} — "
            f"pas de clôture pour cette journée.")
        return redirect(f'/cloture/?date={date_cloture.isoformat()}')

    # Retraits Karou Souba du jour choisi
    session_souba = Session.objects.filter(
        journee=journee, type_session='souba'
    ).first() if journee else None
    retraits_souba = []
    total_souba = 0
    if session_souba:
        retraits_souba = Retrait.objects.filter(
            session=session_souba,
            distributeur=distrib
        ).order_by('heure')
        total_souba = calculer_total_pains(retraits_souba)

    # Retraits Karou Nguone de la veille (par rapport à la date choisie)
    journee_hier = Journee.objects.filter(date=hier).first()
    retraits_nguone_veille = []
    total_nguone_veille = 0
    if journee_hier:
        session_nguone_hier = Session.objects.filter(
            journee=journee_hier, type_session='nguone'
        ).first()
        if session_nguone_hier:
            retraits_nguone_veille = Retrait.objects.filter(
                session=session_nguone_hier,
                distributeur=distrib
            ).order_by('heure')
            total_nguone_veille = calculer_total_pains(retraits_nguone_veille)

    total_parti = total_souba + total_nguone_veille

    # Versement existant (lecture seule) ou instance non sauvegardée pour
    # l'affichage — la création réelle se fait uniquement au POST
    # (sauvegarder_versement), jamais sur un GET.
    versement = None
    if journee:
        versement = Versement.objects.filter(journee=journee, distributeur=distrib).first()

    if versement is None:
        versement = Versement(
            distributeur=distrib,
            pains_souba=total_souba,
            pains_nguone_veille=total_nguone_veille,
            prix_unitaire=distrib.prix_unitaire,
            reliquat_anterieur=distrib.reliquat,
            frais_commission=distrib.commission,
        )
        versement.calculer()
        historique_corrections = []
        frais_lines = []
    else:
        if not versement.est_cloture:
            versement.pains_souba         = total_souba
            versement.pains_nguone_veille = total_nguone_veille
            versement.prix_unitaire       = distrib.prix_unitaire
            versement.calculer()
        # Historique des corrections — vide la plupart du temps, ne sert que
        # si la journée a été déverrouillée puis re-clôturée au moins une fois
        historique_corrections = versement.historique.select_related('modifie_par').all()
        frais_lines = versement.frais_lines.all()

    # Verrouillage : si déjà clôturé et pas explicitement déverrouillé via ?edit=1
    edit_mode = request.GET.get('edit') == '1'
    verrouille = versement.est_cloture and not edit_mode

    date_prev = date_cloture - timedelta(days=1)
    date_next = date_cloture + timedelta(days=1)
    est_aujourdhui = (date_cloture == today)
    est_futur      = (date_cloture > today)

    context = {
        'today':                  today,
        'journee':                journee,
        'distrib':                distrib,
        'versement':              versement,
        'retraits_souba':         retraits_souba,
        'retraits_nguone_veille': retraits_nguone_veille,
        'total_souba':            total_souba,
        'total_nguone_veille':    total_nguone_veille,
        'total_parti':            total_parti,
        'date_cloture':           date_cloture,
        'date_prev':              date_prev,
        'date_next':              date_next,
        'est_aujourdhui':         est_aujourdhui,
        'est_futur':              est_futur,
        'verrouille':             verrouille,
        'edit_mode':              edit_mode,
        'historique_corrections': historique_corrections,
        'frais_lines':            frais_lines,
        'distributeurs':          Utilisateur.objects.filter(
                                      role='distributeur',
                                      is_active=True
                                  ).exclude(id__in=absents_ids).order_by('nom'),
    }
    return render(request, 'cloture_detail.html', context)


@login_required(login_url='/login/')
@require_POST
@role_required('patron', 'gestionnaire')
def sauvegarder_versement(request, distrib_id):
    """Sauvegarde les frais et le versement réel, calcule l'écart."""
    today = timezone.localdate()

    date_str = request.POST.get('date_cloture', '')
    if date_str:
        try:
            date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            messages.error(request, "Date invalide.")
            return redirect('cloture')
    else:
        date_cloture = today

    journee, _ = Journee.objects.get_or_create(date=date_cloture)
    distrib = get_object_or_404(Utilisateur, id=distrib_id)

    hier = date_cloture - timedelta(days=1)
    session_souba = Session.objects.filter(journee=journee, type_session='souba').first()
    total_souba = 0
    if session_souba:
        total_souba = calculer_total_pains(
            Retrait.objects.filter(session=session_souba, distributeur=distrib)
        )
    journee_hier = Journee.objects.filter(date=hier).first()
    total_nguone_veille = 0
    if journee_hier:
        session_nguone_hier = Session.objects.filter(journee=journee_hier, type_session='nguone').first()
        if session_nguone_hier:
            total_nguone_veille = calculer_total_pains(
                Retrait.objects.filter(session=session_nguone_hier, distributeur=distrib)
            )

    versement, created = Versement.objects.get_or_create(
        journee=journee,
        distributeur=distrib,
        defaults={
            'pains_souba':          total_souba,
            'pains_nguone_veille':  total_nguone_veille,
            'prix_unitaire':        distrib.prix_unitaire,
            'reliquat_anterieur':   distrib.reliquat,
            'frais_commission':     distrib.commission,
        }
    )

    redirect_url = f'/cloture/{distrib_id}/?date={date_cloture.isoformat()}'

    edit_mode = request.POST.get('edit') == '1'
    if versement.est_cloture and not edit_mode:
        messages.warning(request, "Cette journée est déjà clôturée. Déverrouillez-la pour modifier.")
        return redirect(redirect_url)

    # Audit : si la journée était déjà clôturée avant cette requête, on
    # garde une trace de l'état précédent — sinon il est simplement écrasé
    # et perdu, ce qui rend impossible de savoir ce qui a changé après coup.
    etait_deja_cloture     = versement.est_cloture
    ancien_montant_verse   = versement.montant_verse
    ancien_reliquat        = versement.nouveau_reliquat

    if not versement.est_cloture:
        versement.pains_souba         = total_souba
        versement.pains_nguone_veille = total_nguone_veille
        versement.prix_unitaire       = distrib.prix_unitaire
        if created:
            versement.reliquat_anterieur = distrib.reliquat

    try:
        import json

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

            # Frais : accept either legacy individual fields OR JSON 'frais_items'
            frais_items_raw = request.POST.get('frais_items', '')
            legacy_mode = False
            f1 = f2 = f3 = f4 = 0
            if frais_items_raw:
                try:
                    items = json.loads(frais_items_raw)
                except Exception:
                    items = []
            else:
                # fallback to legacy fields
                items = []
                try:
                    f1 = int(request.POST.get('frais_petit_dej', 0))
                    f2 = int(request.POST.get('frais_commission', 0))
                    f3 = int(request.POST.get('frais_transport', 0))
                    f4 = int(request.POST.get('frais_autres', 0))
                except (ValueError, TypeError):
                    f1 = f2 = f3 = f4 = 0
                if any([f1, f2, f3, f4]):
                    legacy_mode = True
                    items = [
                        {'amount': f1, 'text': 'Petit-déjeuner'},
                        {'amount': f2, 'text': 'Commission'},
                        {'amount': f3, 'text': 'Transport'},
                        {'amount': f4, 'text': 'Autres'},
                    ]

            from .models import VersementFrais
            total_frais = 0
            if legacy_mode:
                # Preserve legacy fields on the versement model
                versement.frais_petit_dej = f1
                versement.frais_commission = f2
                versement.frais_transport = f3
                versement.frais_autres = f4
                versement.frais_lines.all().delete()
                total_frais = f1 + f2 + f3 + f4
            else:
                # JSON mode: clear legacy fields and replace frais_lines
                versement.frais_petit_dej = 0
                versement.frais_commission = 0
                versement.frais_transport = 0
                versement.frais_autres = 0
                versement.frais_lines.all().delete()
                for it in items:
                    amt = int(it.get('amount') or 0)
                    lbl = it.get('text') or it.get('label') or ''
                    if amt > 0:
                        VersementFrais.objects.create(versement=versement, amount=amt, label=lbl)
                        total_frais += amt

            # Si on était clôturé et qu'on republie, le reliquat sera de toute façon
            # réécrasé ci-dessous (nouveau_reliquat remplace l'ancien, pas s'ajoute)
            versement.calculer()

            action = request.POST.get('action', 'sauvegarder')
            if action == 'cloture':
                versement.est_cloture  = True
                versement.valide_par   = request.user
                versement.date_cloture = timezone.now()

                # Ne mettre à jour le reliquat global du distributeur QUE
                # si cette journée est bien la plus récente clôturée pour
                # lui. Sinon, rouvrir/re-clôturer une vieille journée
                # écraserait silencieusement le reliquat courant avec une
                # valeur périmée.
                derniere_cloture = Versement.objects.filter(
                    distributeur=distrib, est_cloture=True
                ).exclude(pk=versement.pk).order_by('-journee__date').first()

                est_plus_recente = (
                    derniere_cloture is None
                    or journee.date >= derniere_cloture.journee.date
                )

                if est_plus_recente:
                    distrib.reliquat = versement.nouveau_reliquat
                    distrib.save()
                else:
                    messages.info(
                        request,
                        "Cette journée n'est pas la plus récente clôturée pour "
                        f"{distrib.nom} — le reliquat global n'a pas été modifié "
                        "afin de ne pas écraser une valeur plus à jour."
                    )

                if journee.statut != 'cloturee':
                    journee.statut = 'cloturee'
                    journee.save()
                messages.success(request,
                    f"Journée du {date_cloture.strftime('%d/%m/%Y')} de {distrib.nom} "
                    f"{'re' if edit_mode else ''}clôturée. "
                    f"Reliquat : {versement.nouveau_reliquat} F")
            else:
                messages.success(request, "Données sauvegardées.")

            versement.save()

            if etait_deja_cloture:
                HistoriqueVersement.objects.create(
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
def deverrouiller_versement(request, distrib_id):
    """Permet de rouvrir une journée déjà clôturée pour la corriger."""
    from .models import Versement

    date_str = request.POST.get('date_cloture', '')
    if date_str:
        try:
            date_cloture = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            messages.error(request, "Date invalide.")
            return redirect('cloture')
    else:
        date_cloture = timezone.localdate()

    versement = Versement.objects.filter(
        distributeur_id=distrib_id,
        journee__date=date_cloture,
        est_cloture=True,
    ).first()
    if versement:
        journee = versement.journee
        versement.est_cloture = False
        versement.date_cloture = None
        versement.save()
        if not Versement.objects.filter(journee=journee, est_cloture=True).exists():
            journee.statut = 'ouverte'
            journee.save()

    messages.info(request,
        f"Journée du {date_cloture.strftime('%d/%m/%Y')} déverrouillée pour modification. "
        f"Le reliquat sera recalculé à la prochaine clôture.")
    return redirect(f'/cloture/{distrib_id}/?date={date_cloture.isoformat()}&edit=1')


@login_required(login_url='/login/')
@role_required('patron', 'gestionnaire')
def historique_view(request):
    """
    Historique enrichi :
    - Section A : résumé mensuel (présences, pains/jour, CA)  ← NOUVEAU
    - Section B : historique par jour par distributeur         ← INCHANGÉ
    """
    from sessions_pain.models import Journee
    from django.core.paginator import Paginator
    from django.db.models import Sum

    today = timezone.localdate()

    # ── Filtre mois (résumé mensuel) ─────────────────────────────────────────
    try:
        mois_filtre = int(request.GET.get('mois', today.month))
        annee_filtre = int(request.GET.get('annee', today.year))
    except (ValueError, TypeError):
        mois_filtre  = today.month
        annee_filtre = today.year

    # Navigation mois précédent / suivant
    if mois_filtre == 1:
        mois_prev, annee_prev = 12, annee_filtre - 1
    else:
        mois_prev, annee_prev = mois_filtre - 1, annee_filtre
    if mois_filtre == 12:
        mois_next, annee_next = 1, annee_filtre + 1
    else:
        mois_next, annee_next = mois_filtre + 1, annee_filtre

    # Résumé mensuel (section A)
    resume_mensuel = calculer_resume_mensuel(mois_filtre, annee_filtre)

    # ── Section B : historique par jour (existant, inchangé) ─────────────────
    search     = request.GET.get('q', '').strip()
    filtre     = request.GET.get('filtre', 'tous')
    tri        = request.GET.get('tri', 'date_desc')
    distrib_id = request.GET.get('distributeur', '')

    versements = Versement.objects.select_related(
        'distributeur', 'journee', 'valide_par'
    ).all()

    if search:
        versements = versements.filter(distributeur__nom__icontains=search)
    if distrib_id:
        versements = versements.filter(distributeur__id=distrib_id)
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
        versements = versements.order_by('distributeur__nom')
    elif tri == 'reliquat':
        versements = versements.order_by('-nouveau_reliquat')
    else:
        versements = versements.order_by('-journee__date')

    from collections import defaultdict
    versements_par_date = defaultdict(list)
    for v in versements:
        versements_par_date[v.journee.date].append(v)

    dates_triees_toutes = sorted(
        versements_par_date.keys(), reverse=(tri != 'date_asc')
    )
    paginator = Paginator(dates_triees_toutes, 15)
    page_obj  = paginator.get_page(request.GET.get('page'))
    dates_triees = list(page_obj)
    versements_par_date = {d: versements_par_date[d] for d in dates_triees}

    synthese = Versement.objects.aggregate(
        total_attendu=Sum('montant_attendu'),
        total_verse=Sum('montant_verse'),
        total_reliquat=Sum('nouveau_reliquat'),
    )
    total_journees = Journee.objects.count()

    distributeurs = Utilisateur.objects.filter(
        role='distributeur', is_active=True
    ).order_by('nom')

    # Noms des mois en français pour l'affichage
    MOIS_FR = [
        '', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
        'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre',
    ]

    context = {
        # Résumé mensuel
        'resume_mensuel':  resume_mensuel,
        'mois_filtre':     mois_filtre,
        'annee_filtre':    annee_filtre,
        'mois_nom':        MOIS_FR[mois_filtre],
        'mois_prev':       mois_prev,
        'annee_prev':      annee_prev,
        'mois_next':       mois_next,
        'annee_next':      annee_next,
        # Historique existant
        'versements_par_date': versements_par_date,
        'dates_triees':        dates_triees,
        'page_obj':            page_obj,
        'synthese':            synthese,
        'total_journees':      total_journees,
        'distributeurs':       distributeurs,
        'search':              search,
        'filtre':              filtre,
        'tri':                 tri,
        'distrib_id':          distrib_id,
    }
    return render(request, 'historique.html', context)


# ─────────────────────────────────────────────────────────────────────────────
# FICHES DE PAIE
# ─────────────────────────────────────────────────────────────────────────────

@login_required(login_url='/login/')
@role_required('patron')
def fiche_paie_liste(request):
    """Liste de toutes les fiches de paie du mois sélectionné (patron only)."""
    today = timezone.localdate()

    try:
        mois  = int(request.GET.get('mois',  today.month))
        annee = int(request.GET.get('annee', today.year))
    except (ValueError, TypeError):
        mois  = today.month
        annee = today.year

    # Navigation mois
    if mois == 1:
        mois_prev, annee_prev = 12, annee - 1
    else:
        mois_prev, annee_prev = mois - 1, annee
    if mois == 12:
        mois_next, annee_next = 1, annee + 1
    else:
        mois_next, annee_next = mois + 1, annee

    distributeurs = Utilisateur.objects.filter(
        role='distributeur', is_active=True
    ).order_by('nom')

    # Construire la liste des fiches (calculées à la volée)
    fiches = []
    for d in distributeurs:
        data = calculer_fiche_paie(d, mois, annee)
        fiches.append({'distributeur': d, **data})

    nb_versees = sum(1 for f in fiches if f.get('est_verse'))

    MOIS_FR = [
        '', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
        'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre',
    ]

    context = {
        'fiches':      fiches,
        'nb_versees':  nb_versees,
        'mois':        mois,
        'annee':       annee,
        'mois_nom':    MOIS_FR[mois],
        'mois_prev':   mois_prev,
        'annee_prev':  annee_prev,
        'mois_next':   mois_next,
        'annee_next':  annee_next,
    }
    return render(request, 'fiche_paie_liste.html', context)


@login_required(login_url='/login/')
@role_required('patron')
def fiche_paie_detail(request, distrib_id):
    """Fiche de paie détaillée d'un distributeur pour le mois sélectionné."""
    today  = timezone.localdate()
    distrib = get_object_or_404(Utilisateur, id=distrib_id, role='distributeur')

    try:
        mois  = int(request.GET.get('mois',  today.month))
        annee = int(request.GET.get('annee', today.year))
    except (ValueError, TypeError):
        mois  = today.month
        annee = today.year

    data = calculer_fiche_paie(distrib, mois, annee)

    # Détail des versements du mois (pour le tableau de la fiche)
    versements_mois = list(Versement.objects.filter(
        distributeur=distrib,
        journee__date__year=annee,
        journee__date__month=mois,
    ).select_related('journee').order_by('journee__date'))
    versements_mois_count = len(versements_mois)

    MOIS_FR = [
        '', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
        'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre',
    ]

    context = {
        'distrib':             distrib,
        'versements_mois':     versements_mois,
        'versements_mois_count': versements_mois_count,
        'mois':                mois,
        'annee':               annee,
        'mois_nom':            MOIS_FR[mois],
        **data,
    }
    return render(request, 'fiche_paie_detail.html', context)


@login_required(login_url='/login/')
@require_POST
@role_required('patron')
def marquer_paie_versee(request, distrib_id):
    """
    Marque la paie du mois comme versée et enregistre le reliquat reporté.
    Si la paie est déjà versée, permet de la corriger (reliquat reporté).
    """
    distrib = get_object_or_404(Utilisateur, id=distrib_id, role='distributeur')

    mois_str = request.POST.get('mois')
    annee_str = request.POST.get('annee')
    if not mois_str or not annee_str:
        messages.error(request, "Mois ou année manquant. Impossible de marquer la paie.")
        return redirect('fiche_paie_liste')

    try:
        mois  = int(mois_str)
        annee = int(annee_str)
        reliquat_reporte = int(request.POST.get('reliquat_reporte', 0))
    except (ValueError, TypeError):
        messages.error(request, "Données invalides.")
        return redirect('fiche_paie_liste')

    fiche, _ = FichePaie.objects.get_or_create(
        distributeur=distrib,
        mois=mois,
        annee=annee,
        defaults={'salaire_journalier_snapshot': distrib.salaire_journalier},
    )

    fiche.est_verse               = True
    fiche.date_versement          = timezone.now()
    fiche.verse_par               = request.user
    fiche.reliquat_reporte        = reliquat_reporte
    fiche.salaire_journalier_snapshot = distrib.salaire_journalier
    fiche.save()

    # Mettre à jour le reliquat global du distributeur avec ce qui est reporté
    distrib.reliquat = reliquat_reporte
    distrib.save()

    MOIS_FR = [
        '', 'Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin',
        'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre',
    ]
    messages.success(
        request,
        f"Paie de {distrib.nom} pour {MOIS_FR[mois]} {annee} marquée comme versée. "
        f"Reliquat reporté : {reliquat_reporte} F."
    )
    return redirect(f'/paie/{distrib_id}/?mois={mois}&annee={annee}')
