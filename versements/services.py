"""
Logique métier pour les fiches de paie mensuelles.

Principe : on ne stocke dans FichePaie QUE ce qui ne peut pas être recalculé
(reliquat_reporte, est_verse, verse_par). Tout le reste est recalculé ici à
la volée depuis les Versements et Presences existants.
"""

from django.db.models import Count, Sum


def calculer_fiche_paie(distributeur, mois, annee):
    """
    Calcule toutes les données de la fiche de paie d'un distributeur
    pour un mois/année donnés.

    Séparation critique entre reliquat courant et reliquat du mois :
    - reliquat_cumule    = dette ANTÉRIEURE (reportée du mois précédent)
    - reliquat_du_mois   = NOUVELLE dette générée CE MOIS (delta)
    
    Formule :
        salaire_brut      = jours_presents × salaire_journalier
        salaire_net       = salaire_brut - reliquat_du_mois - reliquat_cumule

    ⚠️  IMPORTANT : Ne pas sommer tous les nouveau_reliquat journaliers
        (qui sont cumulatifs jour après jour). Utiliser plutôt le DELTA
        entre reliquat_anterieur (premier jour) et nouveau_reliquat (dernier jour).
        Sinon : double-comptage du reliquat reporté en début de mois.

    Retourne un dict prêt à passer au template.
    """
    from sessions_pain.services import stats_presence_mensuelle
    from .models import Versement, FichePaie

    # ── 1. Présence ──────────────────────────────────────────────────────────
    stats = stats_presence_mensuelle(distributeur, annee, mois)

    # ── 2. Pains du mois ─────────────────────────────────────────────────────
    versements_mois = Versement.objects.filter(
        distributeur=distributeur,
        journee__date__year=annee,
        journee__date__month=mois,
    )

    agregats = versements_mois.aggregate(
        total_pains_vendus=Sum('pains_vendus'),
        total_pains_retournes=Sum('pains_retournes'),
        total_montant_attendu=Sum('montant_attendu'),
        total_montant_verse=Sum('montant_verse'),
        total_reliquat_genere=Sum('nouveau_reliquat'),
    )

    total_pains_vendus     = agregats['total_pains_vendus']     or 0
    total_pains_retournes  = agregats['total_pains_retournes']  or 0
    total_montant_attendu  = agregats['total_montant_attendu']  or 0
    total_montant_verse    = agregats['total_montant_verse']    or 0

    # Reliquat généré CE mois : on calcule l'augmentation du reliquat courant
    # entre le début et la fin du mois pour séparer correctement la dette
    # antérieure de la dette produite ce mois.
    reliquat_du_mois = 0
    if versements_mois.exists():
        versements_mois_ordonnes = versements_mois.order_by('journee__date')
        premier_versement = versements_mois_ordonnes.first()
        dernier_versement = versements_mois_ordonnes.last()

        reliquat_cumule = max(0, premier_versement.reliquat_anterieur)
        reliquat_du_mois = max(0, dernier_versement.nouveau_reliquat - reliquat_cumule)
    else:
        reliquat_cumule = max(0, distributeur.reliquat)

    # ── 3. Salaire ───────────────────────────────────────────────────────────
    salaire_journalier = distributeur.salaire_journalier
    jours_presents     = stats['jours_presents']
    salaire_brut       = jours_presents * salaire_journalier

    # Salaire net : on soustrait d'abord le reliquat du mois (dette de ce mois),
    # puis le reliquat cumulé antérieur (dettes des mois précédents).
    # On ne descend pas en dessous de 0 (le patron ne doit pas au distributeur
    # s'il y a plus de dettes que de salaire).
    salaire_net = max(0, salaire_brut - reliquat_du_mois - reliquat_cumule)

    # ── 4. FichePaie existante (si déjà créée) ───────────────────────────────
    fiche = FichePaie.objects.filter(
        distributeur=distributeur,
        mois=mois,
        annee=annee,
    ).first()

    reliquat_reporte = fiche.reliquat_reporte if fiche else 0
    est_verse        = fiche.est_verse        if fiche else False
    date_versement   = fiche.date_versement   if fiche else None
    verse_par        = fiche.verse_par        if fiche else None

    return {
        # Présence
        'jours_ouverts':  stats['jours_ouverts'],
        'jours_presents': stats['jours_presents'],
        'jours_absent':   stats['jours_absent'],
        'jours_retard':   stats['jours_retard'],
        'taux_presence':  stats['taux_presence'],

        # Pains & encaissements
        'total_pains_vendus':    total_pains_vendus,
        'total_pains_retournes': total_pains_retournes,
        'total_montant_attendu': total_montant_attendu,
        'total_montant_verse':   total_montant_verse,
        'reliquat_du_mois':      reliquat_du_mois,

        # Paie
        'salaire_journalier':    salaire_journalier,
        'salaire_brut':          salaire_brut,
        'reliquat_cumule':       reliquat_cumule,
        'salaire_net':           salaire_net,

        # État de la fiche
        'fiche':             fiche,
        'reliquat_reporte':  reliquat_reporte,
        'est_verse':         est_verse,
        'date_versement':    date_versement,
        'verse_par':         verse_par,
    }


def calculer_resume_mensuel(mois, annee):
    """
    Calcule le résumé global du mois pour la page Historique enrichi.

    Retourne :
    - pains_par_jour    : liste de dicts {date, souba, nguone, total}
    - total_pains_mois  : int
    - total_encaisse    : int  (somme montant_verse du mois)
    - total_attendu     : int  (somme montant_attendu du mois)
    - total_reliquats   : int  (somme des reliquats > 0 non soldés du mois)
    - presences         : liste de dicts par distributeur
    """
    from sessions_pain.models import Journee, Session, Presence
    from sessions_pain.services import calculer_total_pains, stats_presence_mensuelle
    from users.models import Utilisateur
    from .models import Versement

    # ── Journées du mois ─────────────────────────────────────────────────────
    journees = Journee.objects.filter(
        date__year=annee,
        date__month=mois,
    ).order_by('date')

    # ── Pains par jour ───────────────────────────────────────────────────────
    pains_par_jour = []
    total_pains_mois = 0

    for journee in journees:
        session_souba  = Session.objects.filter(
            journee=journee, type_session='souba'
        ).prefetch_related('retraits').first()
        session_nguone = Session.objects.filter(
            journee=journee, type_session='nguone'
        ).prefetch_related('retraits').first()

        souba  = calculer_total_pains(
            session_souba.retraits.filter(est_valide=True)
        ) if session_souba else 0
        nguone = calculer_total_pains(
            session_nguone.retraits.filter(est_valide=True)
        ) if session_nguone else 0
        total_jour = souba + nguone
        total_pains_mois += total_jour

        pains_par_jour.append({
            'date':   journee.date,
            'souba':  souba,
            'nguone': nguone,
            'total':  total_jour,
        })

    # ── Chiffre d'affaires ───────────────────────────────────────────────────
    versements_mois = Versement.objects.filter(
        journee__date__year=annee,
        journee__date__month=mois,
    )
    agregats = versements_mois.aggregate(
        total_attendu=Sum('montant_attendu'),
        total_verse=Sum('montant_verse'),
        total_pains_retournes=Sum('pains_retournes'),
    )
    total_attendu          = agregats['total_attendu'] or 0
    total_encaisse         = agregats['total_verse']   or 0
    total_pains_retournes  = agregats['total_pains_retournes'] or 0

    # Reliquats non soldés du mois (dettes encore ouvertes)
    total_reliquats = versements_mois.filter(
        nouveau_reliquat__gt=0
    ).aggregate(s=Sum('nouveau_reliquat'))['s'] or 0

    # ── Présences par distributeur ───────────────────────────────────────────
    distributeurs = list(Utilisateur.objects.filter(
        role='distributeur', is_active=True
    ).order_by('nom'))

    # Comptage des presences pour tous les distributeurs en une seule requête.
    presences_par_distrib = {
        (item['distributeur_id'], item['statut']): item['total']
        for item in Presence.objects.filter(
            journee__date__year=annee,
            journee__date__month=mois,
            distributeur__role='distributeur',
        ).values('distributeur_id', 'statut').annotate(total=Count('id'))
    }

    jours_ouverts = journees.count()
    presences = []
    for d in distributeurs:
        jours_absent = presences_par_distrib.get((d.id, 'absent'), 0)
        jours_retard = presences_par_distrib.get((d.id, 'retard'), 0)
        jours_presents = max(0, jours_ouverts - jours_absent)
        taux_presence = round(100 * jours_presents / jours_ouverts) if jours_ouverts > 0 else None

        presences.append({
            'distributeur':  d,
            'jours_ouverts': jours_ouverts,
            'jours_presents': jours_presents,
            'jours_absent':  jours_absent,
            'jours_retard':  jours_retard,
            'taux_presence': taux_presence,
        })

    return {
        'pains_par_jour':    pains_par_jour,
        'total_pains_mois':  total_pains_mois,
        'total_attendu':     total_attendu,
        'total_encaisse':    total_encaisse,
        'total_pains_retournes': total_pains_retournes,
        'total_reliquats':   total_reliquats,
        'ecart':             total_attendu - total_encaisse,
        'presences':         presences,
    }
