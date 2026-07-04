from django.test import TestCase
from django.utils import timezone

from users.models import Utilisateur
from sessions_pain.models import Journee
from .models import Versement, VersementFrais


class VersementFraisModelTests(TestCase):
    def setUp(self):
        self.journee = Journee.objects.create(date=timezone.localdate())
        self.distrib = Utilisateur.objects.create_user(
            telephone='999', password='pw', nom='Distrib Test', role='distributeur'
        )
        self.versement = Versement.objects.create(
            journee=self.journee,
            distributeur=self.distrib,
            pains_souba=50,
            pains_nguone_veille=10,
            prix_unitaire=100,
            reliquat_anterieur=200,
        )

    def test_frais_lines_affect_calcul(self):
        # Sans lignes, total_frais retombe sur champs legacy (0)
        self.versement.calculer()
        self.assertEqual(self.versement.total_frais, 0)
        expected_base = (50 + 10 - 0) * 100 + 200
        self.assertEqual(self.versement.montant_attendu, expected_base)

        # Ajouter des lignes de frais
        VersementFrais.objects.create(versement=self.versement, amount=150, label='Transport')
        VersementFrais.objects.create(versement=self.versement, amount=50, label='Autres')
        # recalculer
        self.versement.calculer()
        self.assertEqual(self.versement.total_frais, 200)
        expected_after = expected_base - 200
        if expected_after < 0:
            expected_after = 0
        self.assertEqual(self.versement.montant_attendu, expected_after)
