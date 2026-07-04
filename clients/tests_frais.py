from django.test import TestCase
from django.utils import timezone

from users.models import Utilisateur
from sessions_pain.models import Journee
from clients.models import Client, VersementClient, VersementClientFrais


class VersementClientFraisTests(TestCase):
    def setUp(self):
        self.journee = Journee.objects.create(date=timezone.localdate())
        self.distrib = Utilisateur.objects.create_user(
            telephone='888', password='pw', nom='Distrib Owner', role='distributeur'
        )
        self.client_obj = Client.objects.create(
            nom='Client A', distributeur=self.distrib, prix_unitaire=100
        )
        self.versement_client = VersementClient.objects.create(
            client=self.client_obj,
            journee=self.journee,
            montant_verse=0,
            frais=0,
        )

    def test_persist_frais_lines_and_total(self):
        VersementClientFrais.objects.create(versement=self.versement_client, amount=120, label='Petit-dej')
        VersementClientFrais.objects.create(versement=self.versement_client, amount=30, label='Transport')
        self.assertEqual(self.versement_client.total_frais, 150)

    def test_total_frais_falls_back_to_legacy_field_when_no_lines(self):
        self.versement_client.frais = 75
        self.versement_client.save()
        self.assertEqual(self.versement_client.total_frais, 75)

    def test_total_frais_ignores_legacy_field_once_lines_exist(self):
        self.versement_client.frais = 999
        self.versement_client.save()
        VersementClientFrais.objects.create(versement=self.versement_client, amount=50, label='Transport')
        self.assertEqual(self.versement_client.total_frais, 50)