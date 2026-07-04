from django.db import models
from django.conf import settings


class Journee(models.Model):
    """Une journée de production — contient deux sessions."""
    STATUTS = [
        ('ouverte',   'Ouverte'),
        ('cloturee',  'Clôturée'),
    ]
    date    = models.DateField(unique=True)
    statut  = models.CharField(max_length=20, choices=STATUTS, default='ouverte')
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Journée'
        ordering = ['-date']

    def __str__(self):
        return f"Journée du {self.date.strftime('%d/%m/%Y')} — {self.get_statut_display()}"


class Session(models.Model):
    """Karou Souba (matin) ou Karou Nguone (soir)."""
    TYPES = [
        ('souba',  'Karou Souba — Matin'),
        ('nguone', 'Karou Nguone — Soir'),
    ]
    journee        = models.ForeignKey(Journee, on_delete=models.CASCADE,
                         related_name='sessions')
    type_session   = models.CharField(max_length=10, choices=TYPES)
    heure_ouverture = models.TimeField(null=True, blank=True)
    heure_fermeture = models.TimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Session'
        unique_together = ('journee', 'type_session')

    def __str__(self):
        return f"{self.get_type_session_display()} — {self.journee.date}"

    @property
    def total_pains_sortis(self):
        """Somme nette de tous les retraits (normal + réception - transfert)."""
        from .services import calculer_total_pains
        return calculer_total_pains(self.retraits.all())


class Presence(models.Model):
    """Statut de présence d'un distributeur pour une journée donnée."""
    STATUTS = [
        ('actif',  'Présent'),
        ('absent', 'Absent'),
        ('retard', 'En retard'),
    ]
    journee       = models.ForeignKey(Journee, on_delete=models.CASCADE,
                        related_name='presences')
    distributeur  = models.ForeignKey(settings.AUTH_USER_MODEL,
                        on_delete=models.CASCADE,
                        related_name='presences',
                        limit_choices_to={'role': 'distributeur'})
    statut        = models.CharField(max_length=10, choices=STATUTS, default='actif')
    heure_arrivee = models.TimeField(null=True, blank=True,
                        help_text="Heure d'arrivée (si en retard)")

    class Meta:
        verbose_name = 'Présence'
        verbose_name_plural = 'Présences'
        unique_together = ('journee', 'distributeur')

    def __str__(self):
        return f"{self.distributeur.nom} — {self.journee.date} — {self.get_statut_display()}"


class Retrait(models.Model):
    """Un retrait de pains par un distributeur dans une session."""
    TYPES = [
        ('normal',    'Retrait normal'),
        ('transfert', 'Transfert vers un autre distributeur'),
        ('reception', 'Réception depuis un autre distributeur'),
    ]

    session         = models.ForeignKey(Session, on_delete=models.CASCADE,
                          related_name='retraits')
    distributeur    = models.ForeignKey(settings.AUTH_USER_MODEL,
                          on_delete=models.PROTECT,
                          related_name='retraits',
                          limit_choices_to={'role': 'distributeur'})
    saisi_par       = models.ForeignKey(settings.AUTH_USER_MODEL,
                          on_delete=models.SET_NULL, null=True,
                          related_name='retraits_saisis')
    valide_par      = models.ForeignKey(settings.AUTH_USER_MODEL,
                          on_delete=models.SET_NULL, null=True, blank=True,
                          related_name='retraits_valides')

    quantite        = models.PositiveIntegerField()
    type_retrait    = models.CharField(max_length=20, choices=TYPES, default='normal')
    note            = models.TextField(blank=True, default='')
    est_valide      = models.BooleanField(default=False)
    heure           = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Retrait'
        ordering = ['heure']

    def __str__(self):
        return (f"{self.distributeur.nom} — {self.quantite} pains "
                f"({self.get_type_retrait_display()}) à {self.heure.strftime('%H:%M')}")

    def save(self, *args, **kwargs):
        # Si saisi par patron ou gestionnaire → validé automatiquement
        if self.saisi_par and self.saisi_par.peut_valider:
            self.est_valide = True
            self.valide_par = self.saisi_par
        super().save(*args, **kwargs)


class Transfert(models.Model):
    """Enregistre le lien entre deux retraits lors d'un transfert."""
    retrait_source       = models.OneToOneField(Retrait, on_delete=models.CASCADE,
                               related_name='transfert_source')
    distributeur_dest    = models.ForeignKey(settings.AUTH_USER_MODEL,
                               on_delete=models.PROTECT,
                               related_name='transferts_recus')
    retrait_destination  = models.OneToOneField(Retrait, on_delete=models.SET_NULL,
                               null=True, blank=True,
                               related_name='transfert_destination')

    class Meta:
        verbose_name = 'Transfert'

    def __str__(self):
        return (f"Transfert de {self.retrait_source.distributeur.nom} "
                f"→ {self.distributeur_dest.nom} "
                f"({self.retrait_source.quantite} pains)")
