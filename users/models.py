from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class UtilisateurManager(BaseUserManager):
    def create_user(self, telephone, password=None, **extra_fields):
        if not telephone:
            raise ValueError('Le numéro de téléphone est obligatoire')
        user = self.model(telephone=telephone, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, telephone, password=None, **extra_fields):
        extra_fields.setdefault('role', 'patron')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        return self.create_user(telephone, password, **extra_fields)


class Utilisateur(AbstractBaseUser, PermissionsMixin):
    # Rôles de connexion : patron, gestionnaire, boutique (V2, en pause)
    # 'distributeur' = fiche gérée (Assane, Gouro...), AUCUNE connexion possible
    ROLES = [
        ('patron',       'Patron'),
        ('gestionnaire', 'Gestionnaire'),
        ('distributeur', 'Distributeur (fiche gérée, sans connexion)'),
        ('boutique',     'Boutique (V2 — en pause)'),
    ]
    telephone      = models.CharField(max_length=20, unique=True)
    nom            = models.CharField(max_length=100)
    role           = models.CharField(max_length=20, choices=ROLES, default='distributeur')

    # Champs spécifiques aux distributeurs
    prix_unitaire      = models.PositiveIntegerField(default=130,
                             help_text='Prix en FCFA par pain vendu')
    commission         = models.PositiveIntegerField(default=0,
                             help_text='Commission fixe journalière en FCFA')
    salaire_journalier = models.PositiveIntegerField(default=0,
                             help_text='Salaire journalier en FCFA (base de calcul de la paie mensuelle)')
    reliquat           = models.IntegerField(default=0,
                             help_text='Reliquat cumulé en FCFA (peut être négatif)')

    # Champs Django obligatoires
    is_active      = models.BooleanField(default=True)
    is_staff       = models.BooleanField(default=False)
    date_creation  = models.DateTimeField(auto_now_add=True)

    objects = UtilisateurManager()

    USERNAME_FIELD  = 'telephone'
    REQUIRED_FIELDS = ['nom', 'role']

    class Meta:
        verbose_name = 'Utilisateur'
        verbose_name_plural = 'Utilisateurs'
        ordering = ['nom']

    def __str__(self):
        return f"{self.nom} ({self.get_role_display()})"

    # --- Propriétés utiles ---
    @property
    def est_patron(self):
        return self.role == 'patron'

    @property
    def est_gestionnaire(self):
        return self.role == 'gestionnaire'

    @property
    def est_distributeur(self):
        return self.role == 'distributeur'

    @property
    def est_boutique(self):
        return self.role == 'boutique'

    @property
    def peut_se_connecter(self):
        """Seuls patron, gestionnaire et boutique peuvent se connecter."""
        return self.role in ('patron', 'gestionnaire', 'boutique')

    @property
    def peut_valider(self):
        """Patron et gestionnaire peuvent valider les saisies."""
        return self.role in ('patron', 'gestionnaire')
