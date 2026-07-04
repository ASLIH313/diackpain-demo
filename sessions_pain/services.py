"""
Logique métier partagée pour l'app sessions_pain.

Avant : le calcul du total net de pains (retraits normaux + réceptions -
transferts) était dupliqué dans Session.total_pains_sortis, sessions_view
et versements.cloture_detail. Si la règle changeait, il fallait se rappeler
de la modifier aux 3 endroits — source d'incohérence garantie.

Désormais, toute agrégation de Retrait passe par calculer_total_pains().
"""


def calculer_total_pains(retraits):
    """Calcule le total net de pains à partir d'un ensemble de Retrait.

    Règle :
    - 'normal'    -> s'additionne (le distributeur a pris des pains)
    - 'reception' -> s'additionne (reçu via un transfert d'un collègue)
    - 'transfert' -> se soustrait (parti chez un autre distributeur)

    Accepte un queryset ou une liste de Retrait (ou de tout objet ayant
    les attributs `type_retrait` et `quantite`).
    """
    total = 0
    for r in retraits:
        if r.type_retrait in ('normal', 'reception'):
            total += r.quantite
        elif r.type_retrait == 'transfert':
            total -= r.quantite
    return total


def stats_presence_mensuelle(distributeur, annee, mois):
    """Calcule les statistiques de présence d'un distributeur pour un mois donné.

    Convention déjà utilisée ailleurs dans l'app (sessions_view,
    cloture_view) : un distributeur est considéré présent un jour donné
    SAUF s'il est explicitement marqué absent ce jour-là. L'absence de
    fiche Presence pour un jour = présence implicite (pas d'enregistrement
    "actif" systématique).

    Retourne un dict avec :
    - jours_ouverts  : nombre de Journee existantes ce mois (jours où la
                        boulangerie a effectivement tourné)
    - jours_presents : jours_ouverts - jours_absent
    - jours_absent   : jours marqués explicitement absent
    - jours_retard   : jours marqués en retard (inclus dans jours_presents)
    - taux_presence  : pourcentage (0-100), None si aucun jour ouvert
    """
    from .models import Journee, Presence

    jours_ouverts = Journee.objects.filter(
        date__year=annee, date__month=mois
    ).count()

    presences_du_mois = Presence.objects.filter(
        distributeur=distributeur,
        journee__date__year=annee,
        journee__date__month=mois,
    )
    jours_absent = presences_du_mois.filter(statut='absent').count()
    jours_retard = presences_du_mois.filter(statut='retard').count()

    jours_presents = jours_ouverts - jours_absent

    taux_presence = None
    if jours_ouverts > 0:
        taux_presence = round(100 * jours_presents / jours_ouverts)

    return {
        'jours_ouverts':  jours_ouverts,
        'jours_presents': jours_presents,
        'jours_absent':   jours_absent,
        'jours_retard':   jours_retard,
        'taux_presence':  taux_presence,
    }
