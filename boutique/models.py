from django.db import models
from django.conf import settings


class Produit(models.Model):
    """Catalogue des produits vendus en boutique (hors pain)."""
    CATEGORIES = [
        ('boisson',     'Boisson'),
        ('viennoiserie','Viennoiserie'),
        ('patisserie',  'Pâtisserie'),
        ('autre',       'Autre'),
    ]
    nom          = models.CharField(max_length=100)
    categorie    = models.CharField(max_length=20, choices=CATEGORIES, default='autre')
    prix_unitaire = models.PositiveIntegerField(help_text='Prix en FCFA')
    est_actif    = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Produit'
        ordering = ['categorie', 'nom']

    def __str__(self):
        return f"{self.nom} — {self.prix_unitaire} F"


class VenteBoutique(models.Model):
    """
    Vente journalière en boutique.
    Inclut les pains (traités comme distributeur) + autres produits.
    """
    journee      = models.ForeignKey('sessions_pain.Journee',
                       on_delete=models.CASCADE, related_name='ventes_boutique')
    produit      = models.ForeignKey(Produit, on_delete=models.PROTECT,
                       null=True, blank=True)
    saisi_par    = models.ForeignKey(settings.AUTH_USER_MODEL,
                       on_delete=models.SET_NULL, null=True)
    est_pain     = models.BooleanField(default=False,
                       help_text='True si c\'est une vente de pain (géré comme distributeur)')
    quantite     = models.PositiveIntegerField(default=1)
    prix_unitaire = models.PositiveIntegerField()
    montant      = models.PositiveIntegerField()  # quantite * prix_unitaire
    note         = models.TextField(blank=True, default='')
    heure        = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Vente boutique'
        ordering = ['-heure']

    def __str__(self):
        label = 'Pain' if self.est_pain else (self.produit.nom if self.produit else 'Vente')
        return f"Boutique — {label} x{self.quantite} = {self.montant} F"

    def save(self, *args, **kwargs):
        self.montant = self.quantite * self.prix_unitaire
        super().save(*args, **kwargs)
