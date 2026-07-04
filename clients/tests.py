from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from users.models import Utilisateur
from sessions_pain.models import Journee, Session
from .models import Client, RetraitClient, VersementClient
from .services import (
    calculer_pains_client,
    calculer_total_pains_client,
    retraits_client_session,
)


class ClientServicesTest(TestCase):
    def setUp(self):
        self.distrib = Utilisateur.objects.create(
            nom='Assane', telephone='770000001',
            role='distributeur', prix_unitaire=150,
        )
        self.client_obj = Client.objects.create(
            nom='Client A', distributeur=self.distrib,
            prix_unitaire=150,
        )
        self.journee = Journee.objects.create(date=timezone.localdate())
        self.journee_hier = Journee.objects.create(
            date=timezone.localdate() - timedelta(days=1)
        )
        self.session_souba = Session.objects.create(
            journee=self.journee, type_session='souba'
        )
        self.session_nguone_veille = Session.objects.create(
            journee=self.journee_hier, type_session='nguone'
        )

    def test_retraits_client_session_returns_normal_retraits(self):
        RetraitClient.objects.create(
            client=self.client_obj, session=self.session_souba,
            quantite=10, type_retrait='normal',
        )
        RetraitClient.objects.create(
            client=self.client_obj, session=self.session_souba,
            quantite=2, type_retrait='retour',
        )
        retraits = retraits_client_session(self.client_obj, self.journee, 'souba')
        self.assertEqual(retraits.count(), 1)
        self.assertEqual(retraits.first().quantite, 10)

    def test_retraits_client_session_without_journee_returns_empty(self):
        retraits = retraits_client_session(self.client_obj, None, 'souba')
        self.assertEqual(retraits.count(), 0)

    def test_retraits_client_session_without_session_returns_empty(self):
        retraits = retraits_client_session(self.client_obj, self.journee, 'nguone')
        self.assertEqual(retraits.count(), 0)

    def test_calculer_total_pains_client(self):
        RetraitClient.objects.create(
            client=self.client_obj, session=self.session_souba,
            quantite=10, type_retrait='normal',
        )
        RetraitClient.objects.create(
            client=self.client_obj, session=self.session_souba,
            quantite=5, type_retrait='normal',
        )
        retraits = retraits_client_session(self.client_obj, self.journee, 'souba')
        self.assertEqual(calculer_total_pains_client(retraits), 15)

    def test_calculer_pains_client_combines_souba_et_nguone_veille(self):
        RetraitClient.objects.create(
            client=self.client_obj, session=self.session_souba,
            quantite=10, type_retrait='normal',
        )
        RetraitClient.objects.create(
            client=self.client_obj, session=self.session_nguone_veille,
            quantite=4, type_retrait='normal',
        )
        total_souba, total_nguone_veille = calculer_pains_client(
            self.client_obj, self.journee, self.journee_hier
        )
        self.assertEqual(total_souba, 10)
        self.assertEqual(total_nguone_veille, 4)

    def test_calculer_pains_client_sans_journee_hier(self):
        RetraitClient.objects.create(
            client=self.client_obj, session=self.session_souba,
            quantite=7, type_retrait='normal',
        )
        total_souba, total_nguone_veille = calculer_pains_client(
            self.client_obj, self.journee, None
        )
        self.assertEqual(total_souba, 7)
        self.assertEqual(total_nguone_veille, 0)


class VersementClientCalculerTest(TestCase):
    def setUp(self):
        self.distrib = Utilisateur.objects.create(
            nom='Assane', telephone='770000001',
            role='distributeur', prix_unitaire=150,
        )
        self.client_obj = Client.objects.create(
            nom='Client A', distributeur=self.distrib,
            prix_unitaire=150,
        )
        self.journee = Journee.objects.create(date=timezone.localdate())

    def test_calculer_calcule_montant_attendu_et_reliquat(self):
        versement = VersementClient.objects.create(
            client=self.client_obj, journee=self.journee,
            pains_souba=100, pains_nguone_veille=0, pains_retournes=10,
            prix_unitaire=150, reliquat_precedent=500, frais=200,
            montant_verse=13000,
        )
        versement.calculer()
        # (100 - 10) * 150 + 500 - 200 = 13500 + 500 - 200 = 13800
        self.assertEqual(versement.pains_vendus, 90)
        self.assertEqual(versement.montant_attendu, 13800)
        self.assertEqual(versement.nouveau_reliquat, 800)


class ClientViewsTest(TestCase):
    def setUp(self):
        self.patron = Utilisateur.objects.create_user(
            telephone='770000099', password='testpass123',
            nom='Patron', role='patron',
        )
        self.client = self.client_class = self.client
        self.client.login(username='770000099', password='testpass123')

        self.distrib = Utilisateur.objects.create(
            nom='Gouro', telephone='770000002',
            role='distributeur', prix_unitaire=130,
        )
        self.client_obj = Client.objects.create(
            nom='Client B', distributeur=self.distrib,
            prix_unitaire=130,
        )
        self.journee_ancienne = Journee.objects.create(
            date=timezone.localdate() - timedelta(days=10)
        )

    def test_cloture_clients_view_shows_client(self):
        response = self.client.get(reverse('cloture_clients'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Clôture clients')
        self.assertContains(response, self.client_obj.nom)

    def test_cloture_clients_view_shows_all_active_clients(self):
        client_autre = Client.objects.create(
            nom='Client C', distributeur=self.distrib,
            prix_unitaire=130,
        )
        response = self.client.get(reverse('cloture_clients'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.client_obj.nom)
        self.assertContains(response, client_autre.nom)

    def test_cloture_client_detail_view_renders(self):
        url = reverse('cloture_client_detail', args=[self.client_obj.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Pains pris ce matin')
        self.assertContains(response, 'Karou Souba')
        self.assertContains(response, 'Karou Nguone')

    def test_cloture_client_detail_ne_persiste_rien_au_get(self):
        """Le GET est désormais en lecture seule : le versement affiché est
        calculé en mémoire mais n'est jamais écrit en base tant qu'il n'y a
        pas eu de POST sur sauvegarder_versement_client."""
        url = reverse('cloture_client_detail', args=[self.client_obj.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            VersementClient.objects.filter(client=self.client_obj).exists()
        )
        self.assertIsNotNone(response.context['versement'])

    def test_historique_clients_view_shows_resume(self):
        response = self.client.get(reverse('historique_clients'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Historique clients')
        self.assertContains(response, 'Résumé —')

    def test_client_detail_view_displays_history(self):
        url = reverse('client_detail', args=[self.client_obj.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.client_obj.nom)
        self.assertContains(response, 'Historique versements')

    def test_cloture_clients_view_contains_nav_links(self):
        response = self.client.get(reverse('cloture_clients'))
        self.assertContains(response, f'href="{reverse("clients_liste")}"')
        self.assertContains(response, f'href="{reverse("saisie_client")}"')
        self.assertContains(response, f'href="{reverse("cloture_clients")}"')
        self.assertContains(response, f'href="{reverse("historique_clients")}"')

    def test_historique_clients_view_contains_nav_links(self):
        response = self.client.get(reverse('historique_clients'))
        self.assertContains(response, f'href="{reverse("clients_liste")}"')
        self.assertContains(response, f'href="{reverse("saisie_client")}"')
        self.assertContains(response, f'href="{reverse("cloture_clients")}"')
        self.assertContains(response, f'href="{reverse("historique_clients")}"')

    def test_sauvegarder_versement_client_met_a_jour_versement_existant(self):
        # cloture_client_detail crée le Journee + VersementClient du jour
        self.client.get(reverse('cloture_client_detail', args=[self.client_obj.id]))

        url = reverse('sauvegarder_versement_client', args=[self.client_obj.id])
        response = self.client.post(url, data={
            'date_cloture': timezone.localdate().strftime('%Y-%m-%d'),
            'pains_retournes': '0',
            'montant_verse': '1000',
            'frais_items': '[]',
            'action': 'sauvegarder',
        })

        self.assertEqual(response.status_code, 302)
        versement = VersementClient.objects.get(client=self.client_obj)
        self.assertEqual(versement.montant_verse, 1000)

    def test_sauvegarder_versement_client_sans_get_prealable_cree_tout(self):
        """sauvegarder_versement_client ne dépend plus d'un GET préalable :
        il crée lui-même la Journee et le VersementClient manquants
        (get_or_create), puisque le GET de cloture_client_detail est
        désormais en lecture seule et ne persiste plus rien."""
        url = reverse('sauvegarder_versement_client', args=[self.client_obj.id])
        response = self.client.post(url, data={
            'date_cloture': timezone.localdate().strftime('%Y-%m-%d'),
            'pains_retournes': '0',
            'montant_verse': '1000',
            'frais_items': '[]',
            'action': 'sauvegarder',
        })
        self.assertEqual(response.status_code, 302)
        versement = VersementClient.objects.get(
            client=self.client_obj, journee__date=timezone.localdate()
        )
        self.assertEqual(versement.montant_verse, 1000)

        
    def test_sauvegarder_versement_client_cloture_met_a_jour_reliquat(self):
        # cloture_client_detail crée le versement pour aujourd'hui
        self.client.get(reverse('cloture_client_detail', args=[self.client_obj.id]))

        url = reverse('sauvegarder_versement_client', args=[self.client_obj.id])
        self.client.post(url, data={
            'date_cloture': timezone.localdate().strftime('%Y-%m-%d'),
            'pains_retournes': '0',
            'montant_verse': '0',
            'frais_items': '[]',
            'action': 'cloture',
        })

        versement = VersementClient.objects.get(client=self.client_obj)
        self.assertTrue(versement.est_cloture)
        self.client_obj.refresh_from_db()
        self.assertEqual(self.client_obj.reliquat, versement.nouveau_reliquat)

    def test_deverrouiller_versement_client(self):
        self.client.get(reverse('cloture_client_detail', args=[self.client_obj.id]))
        url_cloture = reverse('sauvegarder_versement_client', args=[self.client_obj.id])
        self.client.post(url_cloture, data={
            'date_cloture': timezone.localdate().strftime('%Y-%m-%d'),
            'pains_retournes': '0',
            'montant_verse': '0',
            'frais_items': '[]',
            'action': 'cloture',
        })

        url_deverrouiller = reverse('deverrouiller_versement_client', args=[self.client_obj.id])
        response = self.client.post(url_deverrouiller, data={
            'date': timezone.localdate().strftime('%Y-%m-%d'),
        })
        self.assertEqual(response.status_code, 302)
        versement = VersementClient.objects.get(client=self.client_obj)
        self.assertFalse(versement.est_cloture)

    def test_routes_resolve_client_pages(self):
        self.assertEqual(reverse('cloture_clients'), '/clients/cloture/')
        self.assertEqual(reverse('historique_clients'), '/clients/historique/')
        self.assertEqual(reverse('cloture_client_detail', args=[self.client_obj.id]), f'/clients/cloture/{self.client_obj.id}/detail/')
        self.assertEqual(reverse('sauvegarder_versement_client', args=[self.client_obj.id]), f'/clients/cloture/{self.client_obj.id}/sauvegarder/')
        self.assertEqual(reverse('deverrouiller_versement_client', args=[self.client_obj.id]), f'/clients/cloture/{self.client_obj.id}/deverrouiller/')