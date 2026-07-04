from django.db import models
from django.conf import settings


class Client(models.Model):
    """Client d'un distributeur — reçoit des pains et verse quotidiennement."""
    nom                 = models.CharField(max_length=100)
    distributeur        = models.ForeignKey(
                              settings.AUTH_USER_MODEL,
                              on_delete=models.PROTECT,
                              related_name='clients',
                              limit_choices_to={'role': 'distributeur'}
                          )
    prix_unitaire       = models.PositiveIntegerField(
                              help_text='Prix en FCFA par pain (hérité du distributeur par défaut)'
                          )
    reliquat            = models.IntegerField(
                              default=0,
                              help_text='Reliquat cumulé en FCFA'
                          )
    is_active           = models.BooleanField(default=True)
    date_creation       = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'Client'
        verbose_name_plural = 'Clients'
        ordering            = ['distributeur__nom', 'nom']

    def __str__(self):
        return f"{self.nom} (client de {self.distributeur.nom})"


class RetraitClient(models.Model):
    """Retrait de pains d'un client dans une session (souba ou nguone)."""
    TYPES = [
        ('normal', 'Retrait normal'),
        ('retour', 'Retour / invendu'),
    ]
    client       = models.ForeignKey(Client, on_delete=models.CASCADE,
                       related_name='retraits')
    session      = models.ForeignKey('sessions_pain.Session',
                       on_delete=models.CASCADE,
                       related_name='retraits_clients')
    quantite     = models.PositiveIntegerField()
    type_retrait = models.CharField(max_length=10, choices=TYPES, default='normal')
    saisi_par    = models.ForeignKey(settings.AUTH_USER_MODEL,
                       on_delete=models.SET_NULL, null=True,
                       related_name='retraits_clients_saisis')
    est_valide   = models.BooleanField(default=False)
    heure        = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Retrait client'
        ordering     = ['heure']

    def __str__(self):
        return f"{self.client.nom} — {self.quantite} pains ({self.get_type_retrait_display()})"

    def save(self, *args, **kwargs):
        # Auto-validation si saisi par patron ou gestionnaire
        if self.saisi_par and self.saisi_par.peut_valider:
            self.est_valide = True
        super().save(*args, **kwargs)


class VersementClient(models.Model):
    """Clôture journalière d'un client — une clôture = une journée.

    Formule : (souba + nguone_veille - retournes) × prix + reliquat - frais
    Même principe que versements.Versement côté distributeurs.
    """
    client              = models.ForeignKey(Client, on_delete=models.PROTECT,
                              related_name='versements')
    journee             = models.ForeignKey('sessions_pain.Journee',
                              on_delete=models.PROTECT,
                              related_name='versements_clients')

    pains_souba         = models.PositiveIntegerField(default=0)
    pains_nguone_veille = models.PositiveIntegerField(default=0)
    pains_retournes     = models.PositiveIntegerField(default=0)
    pains_vendus        = models.PositiveIntegerField(default=0)

    prix_unitaire       = models.PositiveIntegerField(default=0)
    reliquat_precedent  = models.IntegerField(default=0)

    montant_attendu     = models.IntegerField(default=0)
    montant_verse       = models.IntegerField(default=0)
    nouveau_reliquat    = models.IntegerField(default=0)

    # Frais à déduire (charge patron) — détail dans VersementClientFrais.
    # Ce champ garde le TOTAL en cache pour affichage/agrégats rapides.
    frais               = models.PositiveIntegerField(default=0)

    saisi_par           = models.ForeignKey(settings.AUTH_USER_MODEL,
                              on_delete=models.SET_NULL, null=True,
                              related_name='versements_clients_saisis')

    # Verrouillage / clôture
    est_cloture         = models.BooleanField(default=False)
    valide_par          = models.ForeignKey(settings.AUTH_USER_MODEL,
                              on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='versements_clients_valides')
    date_cloture        = models.DateTimeField(null=True, blank=True)

    date_creation       = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Versement client'
        ordering     = ['-journee__date']
        unique_together = ('journee', 'client')

    def __str__(self):
        return f"{self.client.nom} — {self.journee.date} — {self.montant_verse} F"

    @property
    def total_frais(self):
        """Somme des lignes de frais si présentes, sinon le champ legacy 'frais'."""
        try:
            qs = getattr(self, 'frais_lines', None)
            if qs is not None and qs.all().exists():
                return sum(f.amount for f in qs.all())
        except Exception:
            pass
        return self.frais

    def calculer(self):
        """Recalcule pains_vendus, montant_attendu et nouveau_reliquat."""
        total_parti = self.pains_souba + self.pains_nguone_veille
        self.pains_vendus = max(0, total_parti - self.pains_retournes)
        self.montant_attendu = (
            (self.pains_vendus * self.prix_unitaire)
            + self.reliquat_precedent
            - self.frais
        )
        self.nouveau_reliquat = self.montant_attendu - self.montant_verse


class VersementClientFrais(models.Model):
    """Ligne de frais attachée à un VersementClient."""
    versement  = models.ForeignKey(VersementClient, on_delete=models.CASCADE, related_name='frais_lines')
    amount     = models.PositiveIntegerField(default=0)
    label      = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name        = 'Ligne de frais client'
        verbose_name_plural = 'Lignes de frais client'

    def __str__(self):
        return f"{self.label}: {self.amount} F"


class HistoriqueVersementClient(models.Model):
    """
    Trace une correction apportée à un VersementClient APRÈS qu'il ait déjà
    été clôturé une première fois (déverrouillage puis nouvelle sauvegarde).
    """
    versement             = models.ForeignKey(VersementClient, on_delete=models.CASCADE,
                                related_name='historique_corrections')
    modifie_par           = models.ForeignKey(settings.AUTH_USER_MODEL,
                                on_delete=models.SET_NULL, null=True,
                                related_name='corrections_versement_client')
    modifie_le            = models.DateTimeField(auto_now_add=True)

    ancien_montant_verse  = models.IntegerField()
    nouveau_montant_verse = models.IntegerField()
    ancien_reliquat       = models.IntegerField()
    nouveau_reliquat      = models.IntegerField()

    class Meta:
        verbose_name        = 'Correction de versement client'
        verbose_name_plural = 'Corrections de versement client'
        ordering             = ['-modifie_le']

    def __str__(self):
        return (f"Correction — {self.versement.client.nom} "
                f"({self.versement.journee.date}) le "
                f"{self.modifie_le.strftime('%d/%m/%Y %H:%M')} "
                f"par {self.modifie_par.nom if self.modifie_par else '?'}")

    @property
    def ecart_montant_verse(self):
        return self.nouveau_montant_verse - self.ancien_montant_verse