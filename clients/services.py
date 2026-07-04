"""
Logique métier pour les clients des distributeurs.
Clôture journalière (une clôture = une journée) — même principe que
versements/services.py côté distributeurs, appliqué au niveau client.
"""

from django.db.models import Sum
from sessions_pain.models import Session


def retraits_client_session(client, journee, type_session):
    """
    Retourne les retraits normaux d'un client pour une journée et un
    type de session (souba / nguone) donnés.

    Utilisé pour l'affichage détaillé (liste des saisies) sur la fiche
    de clôture d'un client.
    """
    from .models import RetraitClient

    if not journee:
        return RetraitClient.objects.none()

    session = Session.objects.filter(
        journee=journee, type_session=type_session
    ).first()
    if not session:
        return RetraitClient.objects.none()

    return RetraitClient.objects.filter(
        client=client,
        session=session,
        type_retrait='normal',
    ).select_related('saisi_par').order_by('id')


def calculer_total_pains_client(retraits_qs):
    """Somme des quantités d'un queryset de RetraitClient."""
    return retraits_qs.aggregate(s=Sum('quantite'))['s'] or 0


def calculer_pains_client(client, journee, journee_hier):
    """
    Calcule le total de pains pris par un client pour une journée de
    clôture donnée :
        - Karou Souba de `journee`
        - Karou Nguone de `journee_hier` (la veille)

    Retourne un tuple (total_souba, total_nguone_veille).
    """
    total_souba = calculer_total_pains_client(
        retraits_client_session(client, journee, 'souba')
    )

    total_nguone_veille = 0
    if journee_hier:
        total_nguone_veille = calculer_total_pains_client(
            retraits_client_session(client, journee_hier, 'nguone')
        )

    return total_souba, total_nguone_veille