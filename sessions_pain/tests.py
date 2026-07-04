"""
Tests pour la logique partagée de sessions_pain/services.py.
"""
from datetime import date

from django.test import Client, TestCase
from django.utils import timezone

from users.models import Utilisateur
from sessions_pain.models import Journee, Session, Retrait, Presence
from sessions_pain.services import calculer_total_pains, stats_presence_mensuelle
from versements.models import Versement


class _RetraitFactice:
    """Objet minimal avec les attributs attendus par calculer_total_pains,
    pour tester la fonction sans dépendre de la base de données."""
    def __init__(self, type_retrait, quantite):
        self.type_retrait = type_retrait
        self.quantite = quantite


class CalculerTotalPainsTest(TestCase):

    def test_normal_s_additionne(self):
        retraits = [_RetraitFactice('normal', 100), _RetraitFactice('normal', 50)]
        self.assertEqual(calculer_total_pains(retraits), 150)

    def test_reception_s_additionne(self):
        retraits = [_RetraitFactice('normal', 100), _RetraitFactice('reception', 30)]
        self.assertEqual(calculer_total_pains(retraits), 130)

    def test_transfert_se_soustrait(self):
        retraits = [_RetraitFactice('normal', 100), _RetraitFactice('transfert', 40)]
        self.assertEqual(calculer_total_pains(retraits), 60)

    def test_liste_vide(self):
        self.assertEqual(calculer_total_pains([]), 0)

    def test_fonctionne_avec_un_queryset_reel(self):
        """Garde-fou : la fonction doit aussi marcher avec un vrai queryset
        de Retrait, pas seulement des objets factices."""
        distrib = Utilisateur.objects.create(
            nom='Test', telephone='770000010', role='distributeur', prix_unitaire=130,
        )
        journee = Journee.objects.create(date=date(2026, 6, 1))
        session = Session.objects.create(journee=journee, type_session='souba')
        Retrait.objects.create(session=session, distributeur=distrib,
                                quantite=100, type_retrait='normal')
        Retrait.objects.create(session=session, distributeur=distrib,
                                quantite=20, type_retrait='transfert')

        total = calculer_total_pains(Retrait.objects.filter(session=session))
        self.assertEqual(total, 80)


class StatsPresenceMensuelleTest(TestCase):

    def setUp(self):
        self.distrib = Utilisateur.objects.create(
            nom='Assane', telephone='770000011', role='distributeur', prix_unitaire=130,
        )
        # 5 journées en juin 2026
        self.journees = [
            Journee.objects.create(date=date(2026, 6, d))
            for d in (1, 2, 3, 4, 5)
        ]

    def test_aucune_journee_le_mois(self):
        stats = stats_presence_mensuelle(self.distrib, 2026, 7)
        self.assertEqual(stats['jours_ouverts'], 0)
        self.assertEqual(stats['jours_presents'], 0)
        self.assertIsNone(stats['taux_presence'])

    def test_present_par_defaut_sans_fiche_presence(self):
        """Sans aucune fiche Presence créée, le distributeur est considéré
        présent tous les jours ouverts (cohérent avec sessions_view /
        cloture_view qui n'excluent que les absences explicites)."""
        stats = stats_presence_mensuelle(self.distrib, 2026, 6)
        self.assertEqual(stats['jours_ouverts'], 5)
        self.assertEqual(stats['jours_presents'], 5)
        self.assertEqual(stats['jours_absent'], 0)
        self.assertEqual(stats['taux_presence'], 100)

    def test_jours_absents_sont_deduits(self):
        Presence.objects.create(journee=self.journees[0], distributeur=self.distrib, statut='absent')
        Presence.objects.create(journee=self.journees[1], distributeur=self.distrib, statut='absent')

        stats = stats_presence_mensuelle(self.distrib, 2026, 6)
        self.assertEqual(stats['jours_ouverts'], 5)
        self.assertEqual(stats['jours_absent'], 2)
        self.assertEqual(stats['jours_presents'], 3)
        self.assertEqual(stats['taux_presence'], 60)

    def test_retard_compte_comme_present(self):
        """Un jour 'en retard' compte présent (il est venu, juste en
        retard) — seul 'absent' réduit jours_presents."""
        Presence.objects.create(journee=self.journees[0], distributeur=self.distrib, statut='retard')

        stats = stats_presence_mensuelle(self.distrib, 2026, 6)
        self.assertEqual(stats['jours_retard'], 1)
        self.assertEqual(stats['jours_absent'], 0)
        self.assertEqual(stats['jours_presents'], 5)

    def test_un_autre_distributeur_n_est_pas_affecte(self):
        """Les absences d'un distributeur ne doivent pas impacter les
        stats d'un autre."""
        autre = Utilisateur.objects.create(
            nom='Gouro', telephone='770000012', role='distributeur', prix_unitaire=130,
        )
        Presence.objects.create(journee=self.journees[0], distributeur=self.distrib, statut='absent')

        stats_autre = stats_presence_mensuelle(autre, 2026, 6)
        self.assertEqual(stats_autre['jours_absent'], 0)
        self.assertEqual(stats_autre['jours_presents'], 5)


class SessionsViewTest(TestCase):

    def setUp(self):
        self.patron = Utilisateur.objects.create_user(
            telephone='770000099', password='testpass123',
            nom='Patron', role='patron',
        )
        self.client = Client()
        self.client.login(username='770000099', password='testpass123')

        self.assane = Utilisateur.objects.create(
            nom='Assane', telephone='770000002',
            role='distributeur', prix_unitaire=130,
        )
        self.gouro = Utilisateur.objects.create(
            nom='Gouro', telephone='770000003',
            role='distributeur', prix_unitaire=125,
        )

        self.journee = Journee.objects.create(date=timezone.localdate())
        self.session = Session.objects.create(journee=self.journee, type_session='souba')

        self.versement = Versement.objects.create(
            journee=self.journee,
            distributeur=self.assane,
            prix_unitaire=self.assane.prix_unitaire,
            est_cloture=True,
            montant_verse=1000,
            montant_attendu=1000,
            nouveau_reliquat=0,
            date_cloture=timezone.now(),
        )

        self.retrait = Retrait.objects.create(
            session=self.session,
            distributeur=self.assane,
            saisi_par=None,
            quantite=50,
            type_retrait='normal',
            note='Test retrait',
        )

    def test_sessions_view_affiche_verrouillage_pour_distributeur_cloture(self):
        response = self.client.get(f'/sessions/souba/?date={self.journee.date.isoformat()}')
        self.assertContains(response, f'Clôturé pour {self.journee.date.strftime("%d/%m")}')
        self.assertContains(response, f'Le compte de {self.assane.nom} est clôturé pour ce jour')

    def test_valider_retrait_rejete_si_distributeur_cloture(self):
        response = self.client.post(
            f'/sessions/retrait/{self.retrait.id}/valider/', follow=True
        )
        self.assertContains(response, 'La clôture du distributeur bloque cette action.')
        self.retrait.refresh_from_db()
        self.assertFalse(self.retrait.est_valide)

    def test_supprimer_retrait_rejete_si_distributeur_cloture(self):
        retrait = Retrait.objects.create(
            session=self.session,
            distributeur=self.assane,
            saisi_par=self.patron,
            quantite=20,
            type_retrait='normal',
        )
        response = self.client.post(
            f'/sessions/retrait/{retrait.id}/supprimer/', follow=True
        )
        self.assertContains(response, 'La clôture du distributeur bloque cette action.')
        self.assertTrue(Retrait.objects.filter(id=retrait.id).exists())

    def test_ajouter_retrait_rejete_si_distributeur_cloture(self):
        before = Retrait.objects.filter(session__journee=self.journee,
                                        distributeur=self.assane).count()
        response = self.client.post(
            '/sessions/retrait/ajouter/',
            {
                'distributeur_id': self.assane.id,
                'quantite': 10,
                'type_retrait': 'normal',
                'type_session': 'souba',
                'date_session': self.journee.date.isoformat(),
            },
            follow=True,
        )
        self.assertEqual(
            Retrait.objects.filter(session__journee=self.journee,
                                   distributeur=self.assane).count(),
            before
        )
        self.assertContains(response, 'est déjà clôturé pour le')

    def test_sessions_view_refuse_distributeur_connecte(self):
        distributeur = Utilisateur.objects.create(
            nom='Distributeur', telephone='770000010',
            role='distributeur', prix_unitaire=130,
        )
        self.client.force_login(distributeur)

        response = self.client.get('/sessions/souba/')
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'Accès non autorisé.', status_code=403)

    def test_ajouter_retrait_refuse_distributeur_connecte(self):
        distributeur = Utilisateur.objects.create(
            nom='Distributeur', telephone='770000011',
            role='distributeur', prix_unitaire=130,
        )
        self.client.force_login(distributeur)

        response = self.client.post(
            '/sessions/retrait/ajouter/',
            {
                'distributeur_id': self.assane.id,
                'quantite': 5,
                'type_retrait': 'normal',
                'type_session': 'souba',
                'date_session': self.journee.date.isoformat(),
            }
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'Accès non autorisé.', status_code=403)

    def test_valider_retrait_refuse_distributeur_connecte(self):
        distributeur = Utilisateur.objects.create(
            nom='Distributeur', telephone='770000012',
            role='distributeur', prix_unitaire=130,
        )
        self.client.force_login(distributeur)

        response = self.client.post(f'/sessions/retrait/{self.retrait.id}/valider/')
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'Accès non autorisé.', status_code=403)
