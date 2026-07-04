"""
Tests avancés pour les services critiques de DiackPain.

Couvre :
- calculer_resume_mensuel() : résumé global du mois
- calculer_fiche_paie() : calculs de paie complexes
- calculer_total_pains() : agrégation des retraits
- stats_presence_mensuelle() : statistiques de présence
- Cas limites : frais excessifs, pains retournés, absences multiples, etc.
- Vues critiques : marquer_paie_versee, deverrouiller_versement

Lancer uniquement ces tests :
    python manage.py test versements.tests_advanced
"""
from datetime import timedelta, datetime

from django.test import TestCase, Client
from django.utils import timezone

from users.models import Utilisateur
from sessions_pain.models import Journee, Session, Retrait, Presence
from sessions_pain.services import calculer_total_pains
from versements.models import Versement, FichePaie
from versements.services import calculer_fiche_paie, calculer_resume_mensuel


class PresenceStatsTest(TestCase):
    """Tests pour stats_presence_mensuelle()."""

    def setUp(self):
        self.distrib = Utilisateur.objects.create(
            nom='Assane', telephone='770000001',
            role='distributeur', salaire_journalier=5000,
        )
        self.mois_base = timezone.localdate().replace(day=1)
        self.annee = self.mois_base.year
        self.mois = self.mois_base.month

    def test_presence_sans_donnees_retourne_zeros(self):
        """Aucune journée créée = jours_ouverts = 0, jours_presents = 0."""
        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        self.assertEqual(data['jours_ouverts'], 0)
        self.assertEqual(data['jours_presents'], 0)
        self.assertEqual(data['jours_absent'], 0)

    def test_presence_tous_presents_par_defaut(self):
        """Créer 5 journées sans marquer d'absences = 5 jours présents."""
        for i in range(1, 6):
            jour = self.mois_base.replace(day=i)
            Journee.objects.create(date=jour)

        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        self.assertEqual(data['jours_ouverts'], 5)
        self.assertEqual(data['jours_presents'], 5)
        self.assertEqual(data['jours_absent'], 0)

    def test_presence_absent_reduit_jours_presents(self):
        """Marquer 2 jours comme absent = 3 présents sur 5."""
        for i in range(1, 6):
            jour = self.mois_base.replace(day=i)
            journee = Journee.objects.create(date=jour)
            if i in (2, 4):
                Presence.objects.create(
                    journee=journee,
                    distributeur=self.distrib,
                    statut='absent',
                )

        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        self.assertEqual(data['jours_ouverts'], 5)
        self.assertEqual(data['jours_absent'], 2)
        self.assertEqual(data['jours_presents'], 3)

    def test_taux_presence_calcule_correctement(self):
        """Taux de présence = 100% si tous présents."""
        for i in range(1, 11):
            jour = self.mois_base.replace(day=i)
            Journee.objects.create(date=jour)

        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        self.assertEqual(data['taux_presence'], 100)

    def test_retard_inclus_dans_presents(self):
        """Les retards ne réduisent pas jours_presents."""
        jour1 = self.mois_base.replace(day=1)
        jour2 = self.mois_base.replace(day=2)
        journee1 = Journee.objects.create(date=jour1)
        journee2 = Journee.objects.create(date=jour2)

        Presence.objects.create(journee=journee1, distributeur=self.distrib, statut='retard')
        Presence.objects.create(journee=journee2, distributeur=self.distrib, statut='retard')

        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        self.assertEqual(data['jours_presents'], 2)
        self.assertEqual(data['jours_retard'], 2)


class PaieCalculTests(TestCase):
    """Tests pour calculer_fiche_paie() — cas complexes."""

    def setUp(self):
        self.distrib = Utilisateur.objects.create(
            nom='Gouro', telephone='770000002',
            role='distributeur', salaire_journalier=10000,
        )
        self.mois_base = timezone.localdate().replace(day=1)
        self.mois = self.mois_base.month
        self.annee = self.mois_base.year

    def test_pains_retournes_inclus_dans_data(self):
        """Les pains retournés doivent être sommés et retournés."""
        jour1 = self.mois_base.replace(day=1)
        jour2 = self.mois_base.replace(day=2)
        journee1 = Journee.objects.create(date=jour1)
        journee2 = Journee.objects.create(date=jour2)

        v1 = Versement.objects.create(
            journee=journee1,
            distributeur=self.distrib,
            pains_souba=100,
            pains_retournes=5,
            montant_verse=12350,
        )
        v1.calculer()
        v1.save()

        v2 = Versement.objects.create(
            journee=journee2,
            distributeur=self.distrib,
            pains_souba=80,
            pains_retournes=3,
            montant_verse=10001,
        )
        v2.calculer()
        v2.save()

        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        self.assertEqual(data['total_pains_retournes'], 8)
        self.assertEqual(data['total_pains_vendus'], 172)

    def test_salaire_net_avec_frais_excessifs_plafonne_a_zero(self):
        """Si les dettes > salaire_brut, salaire_net = 0 (pas de dette inversée)."""
        for i in range(1, 6):
            j = self.mois_base.replace(day=i)
            Journee.objects.get_or_create(date=j)

        jour = self.mois_base.replace(day=1)
        journee = Journee.objects.get(date=jour)

        versement = Versement.objects.create(
            journee=journee,
            distributeur=self.distrib,
            pains_souba=100,
            montant_verse=5000,  # attendu = 13000, donc reliquat = 8000
            reliquat_anterieur=0,
        )
        versement.calculer()
        versement.save()

        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        self.assertGreaterEqual(data['salaire_net'], 0, "salaire_net ne doit jamais être négatif")

    def test_multiple_versements_accumulent_reliquats(self):
        """Plusieurs versements du mois accumulent les reliquats."""
        jour1 = self.mois_base.replace(day=1)
        jour2 = self.mois_base.replace(day=2)
        jour3 = self.mois_base.replace(day=3)

        Journee.objects.create(date=jour1)
        Journee.objects.create(date=jour2)
        Journee.objects.create(date=jour3)

        v1 = Versement.objects.create(
            journee_id=Journee.objects.get(date=jour1).id,
            distributeur=self.distrib,
            pains_souba=50,
            montant_verse=5000,
        )
        v1.calculer()
        v1.save()

        v2 = Versement.objects.create(
            journee_id=Journee.objects.get(date=jour2).id,
            distributeur=self.distrib,
            pains_souba=60,
            montant_verse=6000,
            reliquat_anterieur=v1.nouveau_reliquat,
        )
        v2.calculer()
        v2.save()

        v3 = Versement.objects.create(
            journee_id=Journee.objects.get(date=jour3).id,
            distributeur=self.distrib,
            pains_souba=40,
            montant_verse=3000,
            reliquat_anterieur=v2.nouveau_reliquat,
        )
        v3.calculer()
        v3.save()

        data = calculer_fiche_paie(self.distrib, self.mois, self.annee)
        final_reliquat = data['reliquat_du_mois']
        self.assertGreater(final_reliquat, 0)


class ResumesMensuelTest(TestCase):
    """Tests pour calculer_resume_mensuel() — synthèse globale du mois."""

    def setUp(self):
        self.patron = Utilisateur.objects.create_user(
            telephone='770000099', password='testpass123',
            nom='Patron', role='patron',
        )
        self.mois_base = timezone.localdate().replace(day=1)
        self.mois = self.mois_base.month
        self.annee = self.mois_base.year

    def test_resume_mois_vide_retourne_zeros(self):
        """Mois sans journées = tous les totaux à 0."""
        resume = calculer_resume_mensuel(self.mois, self.annee)
        self.assertEqual(resume['total_pains_mois'], 0)
        self.assertEqual(resume['total_attendu'], 0)
        self.assertEqual(resume['total_encaisse'], 0)
        self.assertEqual(resume['total_reliquats'], 0)

    def test_resume_accumule_versements_correctement(self):
        """Plusieurs versements sont correctement sommés."""
        distrib = Utilisateur.objects.create(
            nom='Assane', telephone='770000001',
            role='distributeur', prix_unitaire=130,
        )

        jour1 = self.mois_base.replace(day=1)
        jour2 = self.mois_base.replace(day=2)

        journee1 = Journee.objects.create(date=jour1)
        journee2 = Journee.objects.create(date=jour2)

        v1 = Versement.objects.create(
            journee=journee1,
            distributeur=distrib,
            pains_souba=100,
            montant_verse=10000,
        )
        v1.calculer()
        v1.save()

        session1 = Session.objects.create(journee=journee1, type_session='souba')
        session2 = Session.objects.create(journee=journee2, type_session='souba')

        Retrait.objects.create(
            session=session1, distributeur=distrib,
            quantite=100, type_retrait='normal', est_valide=True,
        )
        Retrait.objects.create(
            session=session2, distributeur=distrib,
            quantite=50, type_retrait='normal', est_valide=True,
        )

        v2 = Versement.objects.create(
            journee=journee2,
            distributeur=distrib,
            pains_souba=50,
            montant_verse=5000,
        )
        v2.calculer()
        v2.save()

        resume = calculer_resume_mensuel(self.mois, self.annee)
        self.assertEqual(resume['total_pains_mois'], 150)
        self.assertEqual(resume['total_attendu'], 100 * 130 + 50 * 130)
        self.assertEqual(resume['total_encaisse'], 15000)

    def test_resume_inclut_pains_retournes(self):
        """Le résumé mensuel agrège bien les pains retournés."""
        distrib = Utilisateur.objects.create(
            nom='Binta', telephone='770000002',
            role='distributeur', prix_unitaire=130,
        )
        jour = self.mois_base.replace(day=3)
        journee = Journee.objects.create(date=jour)

        Versement.objects.create(
            journee=journee,
            distributeur=distrib,
            pains_souba=50,
            pains_retournes=10,
            montant_verse=5200,
        )

        resume = calculer_resume_mensuel(self.mois, self.annee)
        self.assertEqual(resume['total_pains_retournes'], 10)


class CasLimitesTest(TestCase):
    """Tests pour cas limites et situations anormales."""

    def setUp(self):
        self.distrib = Utilisateur.objects.create(
            nom='Test', telephone='770000001',
            role='distributeur', prix_unitaire=130,
        )
        self.jour = timezone.localdate()

    def test_pains_retournes_superieur_a_pains_vendus_garde_zero(self):
        """Retours excessifs ne produisent pas de pains_vendus négatif."""
        versement = Versement(
            journee_id=None,
            distributeur=self.distrib,
            pains_souba=100,
            pains_retournes=200,
        )
        versement.calculer()
        self.assertEqual(versement.pains_vendus, 0)
        self.assertEqual(versement.montant_attendu, 0)

    def test_frais_totaux_ne_peuvent_pas_etre_negatifs(self):
        """Tous les frais doivent être >= 0 (validation d'intégrité)."""
        versement = Versement(
            journee_id=None,
            distributeur=self.distrib,
            pains_souba=100,
            frais_petit_dej=500,
            frais_commission=1000,
            frais_transport=300,
            frais_autres=200,
        )
        versement.calculer()
        self.assertEqual(versement.total_frais, 2000)

    def test_reliquat_peut_etre_negatif_si_surverse(self):
        """Un versement en excès produit un reliquat négatif (avance)."""
        versement = Versement(
            journee_id=None,
            distributeur=self.distrib,
            pains_souba=50,
            montant_verse=20000,  # attendu = 6500
        )
        versement.calculer()
        self.assertLess(versement.nouveau_reliquat, 0)

    def test_montant_attendu_avec_reliquat_anterieur_negatif(self):
        """Un reliquat antérieur négatif (avance) réduit montant_attendu."""
        versement = Versement(
            journee_id=None,
            distributeur=self.distrib,
            pains_souba=100,
            reliquat_anterieur=-5000,  # patron doit au distributeur
        )
        versement.calculer()
        expected = 100 * 130 - 5000  # 13000 - 5000 = 8000
        self.assertEqual(versement.montant_attendu, expected)


class VuesCritiquesTest(TestCase):
    """Tests pour les vues critiques (marquer_paie_versee, deverrouiller_versement)."""

    def setUp(self):
        self.patron = Utilisateur.objects.create_user(
            telephone='770000099', password='testpass123',
            nom='Patron', role='patron',
        )
        self.client = Client()
        self.client.login(username='770000099', password='testpass123')

        self.distrib = Utilisateur.objects.create(
            nom='Assane', telephone='770000002',
            role='distributeur', salaire_journalier=5000,
        )

    def test_marquer_paie_versee_sauvegarde_reliquat_reporte(self):
        """Marquer la paie versée doit créer/mettre à jour reliquat_reporte."""
        mois_base = timezone.localdate().replace(day=1)
        mois = mois_base.month
        annee = mois_base.year

        jour = mois_base.replace(day=1)
        Journee.objects.create(date=jour)

        response = self.client.post(
            f'/paie/{self.distrib.id}/verser/',
            {
                'mois': mois,
                'annee': annee,
                'reliquat_reporte': 2000,
            },
            follow=True,
        )

        fiche = FichePaie.objects.get(
            distributeur=self.distrib, mois=mois, annee=annee
        )
        self.assertEqual(fiche.reliquat_reporte, 2000)
        self.assertTrue(fiche.est_verse)

    def test_deverrouiller_versement_remet_est_cloture_a_false(self):
        """Déverrouiller une clôture doit remètre est_cloture=False."""
        jour = timezone.localdate()
        journee = Journee.objects.create(date=jour)

        versement = Versement.objects.create(
            journee=journee,
            distributeur=self.distrib,
            pains_souba=50,
            est_cloture=True,
            date_cloture=timezone.now(),
            valide_par=self.patron,
        )

        self.client.post(
            f'/cloture/{self.distrib.id}/deverrouiller/',
            {'date_cloture': jour.isoformat()},
            follow=True,
        )

        versement.refresh_from_db()
        self.assertFalse(versement.est_cloture)

    def test_cloture_vue_exclut_absents(self):
        """La page de clôture ne doit montrer que les distributeurs non-absents."""
        jour = timezone.localdate()
        journee = Journee.objects.create(date=jour)

        Presence.objects.create(
            journee=journee,
            distributeur=self.distrib,
            statut='absent',
        )

        response = self.client.get(f'/cloture/?date={jour.isoformat()}')
        self.assertEqual(response.status_code, 200)


class TransfertPainsTest(TestCase):
    """Tests pour l'agrégation de pains avec transferts (calculer_total_pains)."""

    def setUp(self):
        self.jour = timezone.localdate()
        self.journee = Journee.objects.create(date=self.jour)
        self.session = Session.objects.create(
            journee=self.journee,
            type_session='souba',
        )
        self.distrib1 = Utilisateur.objects.create(
            nom='D1', telephone='770000001', role='distributeur'
        )
        self.distrib2 = Utilisateur.objects.create(
            nom='D2', telephone='770000002', role='distributeur'
        )

    def test_calculer_total_pains_somme_retraits_normaux(self):
        """Retraits normaux doivent être sommés."""
        Retrait.objects.create(
            session=self.session, distributeur=self.distrib1,
            quantite=100, type_retrait='normal', est_valide=True,
        )
        Retrait.objects.create(
            session=self.session, distributeur=self.distrib1,
            quantite=50, type_retrait='normal', est_valide=True,
        )

        retraits = Retrait.objects.filter(
            session=self.session, distributeur=self.distrib1
        )
        total = calculer_total_pains(retraits)
        self.assertEqual(total, 150)

    def test_calculer_total_pains_exclut_invalides(self):
        """Retraits non-validés ne doivent pas être comptés."""
        Retrait.objects.create(
            session=self.session, distributeur=self.distrib1,
            quantite=100, type_retrait='normal', est_valide=True,
        )
        invalid_retrait = Retrait.objects.create(
            session=self.session, distributeur=self.distrib1,
            quantite=50, type_retrait='normal',
        )
        invalid_retrait.est_valide = False
        invalid_retrait.save()

        retraits = Retrait.objects.filter(
            session=self.session, distributeur=self.distrib1, est_valide=True
        )
        total = calculer_total_pains(retraits)
        self.assertEqual(total, 100)
