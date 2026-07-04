"""
Tests automatisés pour le cœur métier de DiackPain : le calcul du versement.

Deux niveaux de test :

1. VersementCalculTest — teste Versement.calculer() en isolation (la formule
   pure). Rapide, pas de HTTP, sert de garde-fou si quelqu'un modifie la
   formule.

2. VersementIntegrationTest — teste le pipeline complet à travers les vues :
   agrégation des Retraits (y compris transferts), report du Nguone veille
   sur le Souba du lendemain, report du reliquat d'une clôture à l'autre,
   et verrouillage d'une journée déjà clôturée. C'est là que les bugs les
   plus coûteux se cachent, car la logique d'agrégation est dans les vues,
   pas dans le modèle.

Lancer uniquement ces tests :
    python manage.py test versements
"""
from datetime import timedelta

from django.test import TestCase, Client
from django.utils import timezone

from users.models import Utilisateur
from sessions_pain.models import Journee, Retrait, Transfert
from versements.models import Versement, HistoriqueVersement
from versements.services import calculer_fiche_paie


class VersementCalculTest(TestCase):
    """Tests unitaires sur Versement.calculer() — la formule pure."""

    def setUp(self):
        self.distrib = Utilisateur.objects.create(
            nom='Test Distrib', telephone='770000001',
            role='distributeur', prix_unitaire=130,
        )
        self.journee = Journee.objects.create(date=timezone.localdate())

    def make_versement(self, **kwargs):
        defaults = dict(
            journee=self.journee,
            distributeur=self.distrib,
            prix_unitaire=130,
        )
        defaults.update(kwargs)
        return Versement(**defaults)

    def test_calcul_simple_souba_seul(self):
        v = self.make_versement(pains_souba=100)
        v.calculer()
        self.assertEqual(v.pains_vendus, 100)
        self.assertEqual(v.montant_attendu, 100 * 130)
        self.assertEqual(v.nouveau_reliquat, v.montant_attendu)  # rien versé

    def test_calcul_avec_nguone_veille(self):
        v = self.make_versement(pains_souba=100, pains_nguone_veille=40)
        v.calculer()
        self.assertEqual(v.pains_vendus, 140)
        self.assertEqual(v.montant_attendu, 140 * 130)

    def test_calcul_avec_pains_retournes(self):
        v = self.make_versement(pains_souba=100, pains_nguone_veille=40,
                                 pains_retournes=15)
        v.calculer()
        self.assertEqual(v.pains_vendus, 125)
        self.assertEqual(v.montant_attendu, 125 * 130)

    def test_retours_superieurs_au_total_ne_donne_pas_de_negatif(self):
        """Garde-fou : une saisie de retours trop élevée ne doit jamais
        produire un nombre de pains vendus négatif (donc pas de montant
        attendu négatif lié à ça)."""
        v = self.make_versement(pains_souba=10, pains_nguone_veille=0,
                                 pains_retournes=999)
        v.calculer()
        self.assertEqual(v.pains_vendus, 0)
        self.assertEqual(v.montant_attendu, 0)

    def test_calcul_avec_reliquat_anterieur_positif(self):
        """Le distributeur doit déjà de l'argent depuis la veille."""
        v = self.make_versement(pains_souba=50, reliquat_anterieur=500)
        v.calculer()
        self.assertEqual(v.montant_attendu, 50 * 130 + 500)

    def test_calcul_avec_reliquat_anterieur_negatif(self):
        """Le patron doit déjà de l'argent au distributeur (trop perçu hier)."""
        v = self.make_versement(pains_souba=50, reliquat_anterieur=-200)
        v.calculer()
        self.assertEqual(v.montant_attendu, 50 * 130 - 200)

    def test_calcul_avec_tous_les_frais(self):
        v = self.make_versement(
            pains_souba=100,
            frais_petit_dej=500, frais_commission=1000,
            frais_transport=300, frais_autres=200,
        )
        v.calculer()
        self.assertEqual(v.total_frais, 2000)
        self.assertEqual(v.montant_attendu, 100 * 130 - 2000)

    def test_nouveau_reliquat_positif_si_sous_verse(self):
        v = self.make_versement(pains_souba=100, montant_verse=10000)  # attendu = 13000
        v.calculer()
        self.assertEqual(v.montant_attendu, 13000)
        self.assertEqual(v.nouveau_reliquat, 3000)
        self.assertTrue(v.a_reliquat)
        self.assertFalse(v.est_solde)

    def test_nouveau_reliquat_nul_si_solde_exact(self):
        v = self.make_versement(pains_souba=100, montant_verse=13000)
        v.calculer()
        self.assertEqual(v.nouveau_reliquat, 0)
        self.assertTrue(v.est_solde)
        self.assertFalse(v.a_reliquat)

    def test_nouveau_reliquat_negatif_si_sur_verse(self):
        """Le distributeur verse plus que ce qui était attendu (ex : il
        rembourse un reliquat en plus de la vente du jour)."""
        v = self.make_versement(pains_souba=100, montant_verse=15000)
        v.calculer()
        self.assertEqual(v.nouveau_reliquat, -2000)
        self.assertFalse(v.a_reliquat)  # a_reliquat ne vérifie que > 0
        self.assertFalse(v.est_solde)

    def test_scenario_complet_realiste(self):
        """Reproduit la formule complète du cahier des charges :
        Versement = (Souba + Nguone veille - Retournés) x Prix
                    + Reliquat antérieur - Frais
        """
        v = self.make_versement(
            pains_souba=180,
            pains_nguone_veille=60,
            pains_retournes=20,
            prix_unitaire=130,
            reliquat_anterieur=1500,
            frais_petit_dej=500,
            frais_commission=2000,
            frais_transport=300,
            frais_autres=0,
        )
        v.calculer()
        vendus_attendus = 180 + 60 - 20  # 220
        frais_attendus = 500 + 2000 + 300  # 2800
        attendu_attendu = vendus_attendus * 130 + 1500 - frais_attendus
        self.assertEqual(v.pains_vendus, vendus_attendus)
        self.assertEqual(v.montant_attendu, attendu_attendu)


class VersementIntegrationTest(TestCase):
    """
    Tests de bout en bout à travers les vues : vérifie que l'agrégation des
    Retraits (transferts inclus), le report Nguone veille → Souba du
    lendemain, et le report du reliquat d'une clôture à l'autre produisent
    bien les bons montants — c'est là que se trouve la logique la plus
    fragile, car elle est dupliquée dans les vues plutôt que centralisée
    dans le modèle.
    """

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
        self.assane.set_unusable_password()
        self.assane.save()

        self.gouro = Utilisateur.objects.create(
            nom='Gouro', telephone='770000003',
            role='distributeur', prix_unitaire=125,
        )
        self.gouro.set_unusable_password()
        self.gouro.save()

    def ajouter_retrait(self, distrib, quantite, date, type_session='souba',
                         type_retrait='normal', dest=None):
        data = {
            'distributeur_id': distrib.id,
            'quantite': quantite,
            'type_retrait': type_retrait,
            'type_session': type_session,
            'date_session': date.isoformat(),
        }
        if dest:
            data['distributeur_dest_id'] = dest.id
        return self.client.post('/sessions/retrait/ajouter/', data, follow=True)

    def cloturer(self, distrib, date, montant_verse, pains_retournes=0,
                 frais_petit_dej=0, frais_commission=0, frais_transport=0,
                 frais_autres=0, action='cloture', edit=False):
        data = {
            'date_cloture': date.isoformat(),
            'pains_retournes': pains_retournes,
            'frais_petit_dej': frais_petit_dej,
            'frais_commission': frais_commission,
            'frais_transport': frais_transport,
            'frais_autres': frais_autres,
            'montant_verse': montant_verse,
            'action': action,
        }
        if edit:
            data['edit'] = '1'
        return self.client.post(f'/cloture/{distrib.id}/sauvegarder/', data,
                                 follow=True)

    def test_transfert_deduit_chez_la_source_et_credite_chez_la_destination(self):
        today = timezone.localdate()
        self.ajouter_retrait(self.assane, 200, today)  # Assane prend 200
        self.ajouter_retrait(self.assane, 50, today,
                              type_retrait='transfert', dest=self.gouro)

        reception = Retrait.objects.get(distributeur=self.gouro,
                                         type_retrait='reception')
        self.assertEqual(reception.quantite, 50)
        self.assertTrue(
            Transfert.objects.filter(distributeur_dest=self.gouro).exists()
        )

        # Clôture d'Assane (POST — le GET est désormais lecture seule) :
        # 200 pris - 50 transférés = 150 vendus
        self.cloturer(self.assane, today, montant_verse=0, action='sauvegarder')
        v_assane = Versement.objects.get(journee__date=today,
                                          distributeur=self.assane)
        self.assertEqual(v_assane.pains_souba, 150)

        # Clôture de Gouro : 0 pris directement + 50 reçus = 50 vendus
        self.cloturer(self.gouro, today, montant_verse=0, action='sauvegarder')
        v_gouro = Versement.objects.get(journee__date=today,
                                         distributeur=self.gouro)
        self.assertEqual(v_gouro.pains_souba, 50)

    def test_nguone_veille_s_ajoute_au_souba_du_lendemain(self):
        hier = timezone.localdate() - timedelta(days=1)
        aujourd_hui = timezone.localdate()

        self.ajouter_retrait(self.assane, 80, hier, type_session='nguone')
        self.ajouter_retrait(self.assane, 100, aujourd_hui, type_session='souba')

        self.cloturer(self.assane, aujourd_hui, montant_verse=0, action='sauvegarder')
        v = Versement.objects.get(journee__date=aujourd_hui,
                                   distributeur=self.assane)
        self.assertEqual(v.pains_souba, 100)
        self.assertEqual(v.pains_nguone_veille, 80)
        v.calculer()
        self.assertEqual(v.pains_vendus, 180)  # 100 + 80

    def test_reliquat_reporte_apres_cloture(self):
        """Le reliquat calculé à la clôture doit être repris comme
        reliquat_anterieur dès la clôture suivante."""
        hier = timezone.localdate() - timedelta(days=1)
        aujourd_hui = timezone.localdate()

        self.ajouter_retrait(self.assane, 100, hier)  # attendu = 13000 F
        self.cloturer(self.assane, hier, montant_verse=10000)

        v1 = Versement.objects.get(journee__date=hier, distributeur=self.assane)
        self.assertTrue(v1.est_cloture)
        self.assertEqual(v1.nouveau_reliquat, 3000)

        self.assane.refresh_from_db()
        self.assertEqual(self.assane.reliquat, 3000)

        # Aujourd'hui : on crée la nouvelle clôture via POST (le GET ne
        # persiste plus rien) — elle doit démarrer avec ce reliquat.
        self.cloturer(self.assane, aujourd_hui, montant_verse=0, action='sauvegarder')
        v2 = Versement.objects.get(journee__date=aujourd_hui,
                                    distributeur=self.assane)
        self.assertEqual(v2.reliquat_anterieur, 3000)

    def test_calcul_fiche_paie_ne_double_compte_pas_le_reliquat_global(self):
        """Le reliquat reporté au début du mois ne doit pas être soustrait deux fois."""
        debut_mois = timezone.localdate().replace(day=1)
        self.assane.salaire_journalier = 10000
        self.assane.save()

        versement = Versement.objects.create(
            journee=Journee.objects.create(date=debut_mois),
            distributeur=self.assane,
            prix_unitaire=130,
            pains_souba=100,
            reliquat_anterieur=0,
            montant_verse=9400,
        )
        versement.calculer()
        versement.save()

        data = calculer_fiche_paie(self.assane, debut_mois.month, debut_mois.year)
        self.assertEqual(data['reliquat_cumule'], 0)
        self.assertEqual(data['reliquat_du_mois'], 3600)
        self.assertEqual(data['salaire_net'], max(0, data['salaire_brut'] - 3600))

    def test_journee_cloturee_se_verrouille_contre_modification(self):
        """Une fois clôturée, une journée ne doit plus pouvoir être modifiée
        sans passer explicitement par le déverrouillage (edit=1)."""
        jour = timezone.localdate()
        self.ajouter_retrait(self.assane, 50, jour)
        self.client.get(f'/cloture/{self.assane.id}/?date={jour.isoformat()}')
        self.cloturer(self.assane, jour, montant_verse=6500)

        # Tentative de modification SANS déverrouillage → doit être ignorée
        self.cloturer(self.assane, jour, montant_verse=9999, action='sauvegarder')

        v = Versement.objects.get(journee__date=jour, distributeur=self.assane)
        self.assertEqual(v.montant_verse, 6500)  # inchangé
        self.assertTrue(v.est_cloture)

    def test_session_retrait_est_bloque_apres_cloture(self):
        """Après clôture, aucun retrait ne doit pouvoir être saisi sur cette journée."""
        jour = timezone.localdate()
        self.ajouter_retrait(self.assane, 50, jour)
        self.client.get(f'/cloture/{self.assane.id}/?date={jour.isoformat()}')
        self.cloturer(self.assane, jour, montant_verse=6500)

        before = Retrait.objects.filter(session__journee__date=jour,
                                        distributeur=self.assane).count()
        response = self.ajouter_retrait(self.assane, 20, jour)

        self.assertEqual(
            Retrait.objects.filter(session__journee__date=jour,
                                   distributeur=self.assane).count(),
            before
        )
        self.assertContains(response, "clôturé", status_code=200)

    def test_deverrouillage_permet_la_correction(self):
        """Avec edit=1, une journée clôturée doit pouvoir être recalculée."""
        jour = timezone.localdate()
        self.ajouter_retrait(self.assane, 50, jour)
        self.client.get(f'/cloture/{self.assane.id}/?date={jour.isoformat()}')
        self.cloturer(self.assane, jour, montant_verse=6500)

        # Cette fois avec edit=1 (déverrouillage explicite)
        self.cloturer(self.assane, jour, montant_verse=7000,
                       action='cloture', edit=True)

        v = Versement.objects.get(journee__date=jour, distributeur=self.assane)
        self.assertEqual(v.montant_verse, 7000)

    def test_correction_apres_cloture_genere_un_historique(self):
        """Modifier une journée déjà clôturée doit créer une trace
        (ancien montant, nouveau montant, qui, quand) — sinon l'ancienne
        valeur est juste perdue."""
        jour = timezone.localdate()
        self.ajouter_retrait(self.assane, 50, jour)
        self.client.get(f'/cloture/{self.assane.id}/?date={jour.isoformat()}')
        self.cloturer(self.assane, jour, montant_verse=6500)

        v = Versement.objects.get(journee__date=jour, distributeur=self.assane)
        self.assertEqual(HistoriqueVersement.objects.filter(versement=v).count(), 0)

        # Correction après déverrouillage
        self.cloturer(self.assane, jour, montant_verse=7000,
                       action='cloture', edit=True)

        self.assertEqual(HistoriqueVersement.objects.filter(versement=v).count(), 1)
        h = HistoriqueVersement.objects.get(versement=v)
        self.assertEqual(h.ancien_montant_verse, 6500)
        self.assertEqual(h.nouveau_montant_verse, 7000)
        self.assertEqual(h.modifie_par, self.patron)

    def test_premiere_cloture_ne_genere_pas_d_historique(self):
        """La toute première clôture d'une journée n'est pas une
        'correction' — pas d'entrée d'historique tant que rien n'a encore
        été clôturé."""
        jour = timezone.localdate()
        self.ajouter_retrait(self.assane, 50, jour)
        self.client.get(f'/cloture/{self.assane.id}/?date={jour.isoformat()}')
        self.cloturer(self.assane, jour, montant_verse=6500)

        v = Versement.objects.get(journee__date=jour, distributeur=self.assane)
        self.assertEqual(HistoriqueVersement.objects.filter(versement=v).count(), 0)


    def test_commission_fixe_pre_remplit_frais_commission_dans_le_contexte(self):
        """La commission fixe du distributeur doit apparaître par défaut dans
        le versement affiché (lecture seule) tant qu'aucune clôture n'a
        encore été sauvegardée pour ce jour — mais ne doit jamais écraser
        une valeur déjà corrigée manuellement en base."""
        self.assane.commission = 500
        self.assane.save()

        jour = timezone.localdate()
        self.ajouter_retrait(self.assane, 50, jour)

        # Première ouverture : lecture seule, rien en base, mais le contexte
        # affiche déjà la commission par défaut du distributeur.
        response = self.client.get(f'/cloture/{self.assane.id}/?date={jour.isoformat()}')
        self.assertFalse(
            Versement.objects.filter(journee__date=jour, distributeur=self.assane).exists()
        )
        self.assertEqual(response.context['versement'].frais_commission, 500)

        # Le patron clôture avec sa propre valeur de commission pour ce jour
        self.cloturer(self.assane, jour, montant_verse=6200,
                       frais_commission=300, action='sauvegarder')
        v = Versement.objects.get(journee__date=jour, distributeur=self.assane)
        self.assertEqual(v.frais_commission, 300)

        # Réouvrir la page (lecture seule) ne doit pas modifier ce qui est
        # déjà en base.
        self.client.get(f'/cloture/{self.assane.id}/?date={jour.isoformat()}')
        v.refresh_from_db()
        self.assertEqual(v.frais_commission, 300)