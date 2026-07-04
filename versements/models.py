from django.db import models
from django.conf import settings


class Versement(models.Model):
    """
    Clôture journalière d'un distributeur.
    Versement = (Souba + Nguone_veille - Retournes) x Prix
                + Reliquat_anterieur - Frais
    """
    journee         = models.ForeignKey('sessions_pain.Journee',
                          on_delete=models.CASCADE, related_name='versements')
    distributeur    = models.ForeignKey(settings.AUTH_USER_MODEL,
                          on_delete=models.PROTECT, related_name='versements')
    valide_par      = models.ForeignKey(settings.AUTH_USER_MODEL,
                          on_delete=models.SET_NULL, null=True, blank=True,
                          related_name='versements_valides')

    # Données de calcul
    pains_souba         = models.IntegerField(default=0)
    pains_nguone_veille = models.IntegerField(default=0)
    pains_retournes     = models.PositiveIntegerField(default=0)
    pains_vendus        = models.PositiveIntegerField(default=0)  # calculé
    prix_unitaire       = models.PositiveIntegerField(default=130)
    reliquat_anterieur  = models.IntegerField(default=0)

    # Frais à déduire (charge patron)
    frais_petit_dej  = models.PositiveIntegerField(default=0)
    frais_commission = models.PositiveIntegerField(default=0)
    frais_transport  = models.PositiveIntegerField(default=0)
    frais_autres     = models.PositiveIntegerField(default=0)

    # Résultat
    montant_attendu  = models.IntegerField(default=0)   # calculé
    montant_verse    = models.IntegerField(default=0)   # saisi par patron
    nouveau_reliquat = models.IntegerField(default=0)   # calculé

    est_cloture      = models.BooleanField(default=False)
    date_cloture     = models.DateTimeField(null=True, blank=True)
    cree_le          = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Versement'
        unique_together = ('journee', 'distributeur')
        ordering = ['-journee__date']

    def __str__(self):
        return (f"{self.distributeur.nom} — {self.journee.date} — "
                f"Attendu: {self.montant_attendu} F / Versé: {self.montant_verse} F")

    def calculer(self):
        """Applique la formule complète et met à jour les champs calculés."""
        self.pains_vendus = max(0,
            self.pains_souba + self.pains_nguone_veille - self.pains_retournes
        )
        # total frais : si des lignes de frais existent, les utiliser,
        # sinon retomber sur les champs historiques (compatibilité)
        total_frais = 0
        try:
            qs = self.frais_lines.all()
            if qs.exists():
                total_frais = sum([f.amount for f in qs])
            else:
                total_frais = (
                    self.frais_petit_dej +
                    self.frais_commission +
                    self.frais_transport +
                    self.frais_autres
                )
        except Exception:
            total_frais = (
                self.frais_petit_dej +
                self.frais_commission +
                self.frais_transport +
                self.frais_autres
            )
        self.montant_attendu = (
            self.pains_vendus * self.prix_unitaire +
            self.reliquat_anterieur -
            total_frais
        )
        self.nouveau_reliquat = self.montant_attendu - self.montant_verse

    @property
    def total_frais(self):
        try:
            qs = self.frais_lines.all()
            if qs.exists():
                return sum([f.amount for f in qs])
        except Exception:
            pass
        return (self.frais_petit_dej + self.frais_commission +
                self.frais_transport + self.frais_autres)

    @property
    def est_solde(self):
        """Indique si le versement est soldé (nouveau_reliquat == 0)."""
        return self.nouveau_reliquat == 0

    @property
    def a_reliquat(self):
        """Indique s'il reste un reliquat positif à recevoir."""
        return self.nouveau_reliquat > 0


class VersementFrais(models.Model):
    """Ligne de frais attachée à un Versement (distributeur).

    Permet de stocker plusieurs libellés/valeurs par versement.
    """
    versement = models.ForeignKey(Versement, on_delete=models.CASCADE, related_name='frais_lines')
    amount = models.PositiveIntegerField(default=0)
    label = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Ligne de frais'
        verbose_name_plural = 'Lignes de frais'

    def __str__(self):
        return f"{self.label}: {self.amount} F"



class HistoriqueVersement(models.Model):
    """
    Trace une correction apportée à un Versement APRÈS qu'il ait déjà été
    clôturé une première fois (déverrouillage via ?edit=1 puis nouvelle
    sauvegarde). Sans ça, l'ancienne valeur était simplement écrasée et
    perdue — impossible de savoir après coup ce qui a été changé, par qui,
    et quand.
    """
    versement            = models.ForeignKey(Versement, on_delete=models.CASCADE,
                               related_name='historique')
    modifie_par          = models.ForeignKey(settings.AUTH_USER_MODEL,
                               on_delete=models.SET_NULL, null=True,
                               related_name='corrections_versement')
    modifie_le           = models.DateTimeField(auto_now_add=True)

    ancien_montant_verse = models.IntegerField()
    nouveau_montant_verse = models.IntegerField()
    ancien_reliquat       = models.IntegerField()
    nouveau_reliquat      = models.IntegerField()

    class Meta:
        verbose_name = 'Correction de versement'
        verbose_name_plural = 'Corrections de versement'
        ordering = ['-modifie_le']

    def __str__(self):
        return (f"Correction — {self.versement.distributeur.nom} "
                f"({self.versement.journee.date}) le "
                f"{self.modifie_le.strftime('%d/%m/%Y %H:%M')} "
                f"par {self.modifie_par.nom if self.modifie_par else '?'}")

    @property
    def ecart_montant_verse(self):
        return self.nouveau_montant_verse - self.ancien_montant_verse


class FichePaie(models.Model):
    """
    Fiche de paie mensuelle d'un distributeur.

    Seuls les champs NON recalculables sont stockés ici :
    - la période (mois/année)
    - le reliquat reporté manuellement après versement de la paie
    - le statut de versement et qui l'a fait

    Tout le reste (salaire brut, jours présents, pains du mois, reliquat du mois)
    est calculé dynamiquement via calculer_fiche_paie() dans versements/services.py,
    pour rester toujours synchronisé avec les Versements et Presences réels.
    """
    distributeur     = models.ForeignKey(
                           settings.AUTH_USER_MODEL,
                           on_delete=models.CASCADE,
                           related_name='fiches_paie',
                           limit_choices_to={'role': 'distributeur'},
                       )
    mois             = models.PositiveSmallIntegerField(help_text='1=janvier … 12=décembre')
    annee            = models.PositiveSmallIntegerField()

    # Snapshot du salaire journalier au moment du calcul
    # (au cas où le patron le modifie après coup)
    salaire_journalier_snapshot = models.PositiveIntegerField(
                                      default=0,
                                      help_text='Salaire journalier figé au moment du versement',
                                  )

    # Seul champ saisi manuellement : reliquat non déduit à conserver pour le mois suivant
    reliquat_reporte = models.IntegerField(
                           default=0,
                           help_text='Reliquat non déduit conservé pour le mois prochain',
                       )

    # Versement de la paie
    est_verse        = models.BooleanField(default=False)
    date_versement   = models.DateTimeField(null=True, blank=True)
    verse_par        = models.ForeignKey(
                           settings.AUTH_USER_MODEL,
                           on_delete=models.SET_NULL,
                           null=True, blank=True,
                           related_name='paies_versees',
                       )
    cree_le          = models.DateTimeField(auto_now_add=True)
    modifie_le       = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name         = 'Fiche de paie'
        verbose_name_plural  = 'Fiches de paie'
        unique_together      = ('distributeur', 'mois', 'annee')
        ordering             = ['-annee', '-mois', 'distributeur__nom']

    def __str__(self):
        return (f"Paie {self.distributeur.nom} — "
                f"{self.mois:02d}/{self.annee} — "
                f"{'Versée' if self.est_verse else 'En attente'}")

