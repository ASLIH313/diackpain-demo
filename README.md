# DiackPain

Système de gestion de boulangerie — distribution de pain, sessions (Karou
Souba / Karou Nguone), versements, reliquats et clôtures journalières —
pour les distributeurs et pour leurs clients.

## Stack

- Python 3.12 / Django 5.0
- PostgreSQL
- Gunicorn + Whitenoise (déploiement)
- PWA (manifest + service worker)

## Fonctionnalités clés

### Dashboard
- **Résumé du jour** : pains sortis, vendus, retournés, reliquats
- **Cartes distributeurs** : affichage du prix/pain, commission fixe et salaire journalier en badges
- **Historique** : vue mensuelle avec revenu et reliquats

### Résumé mensuel
- **Section revenu** : structurée en 3 rangées
  - Pains sortis | Pains retournés
  - Total attendu | Encaissé (avec séparateur)
  - Reliquats non soldés (pleine largeur)
- Agrégation automatique des pains retournés depuis les versements quotidiens

### Gestion des versements (distributeurs)
- Calcul automatique du montant attendu (prix × pains vendus + reliquat − frais)
- Report des reliquats jour après jour
- Enregistrement des pains retournés par distributeur
- Transferts entre distributeurs (déduits chez la source, reçus chez la destination)
- Fiches de paie mensuelles

### Module Clients

Chaque distributeur peut avoir ses propres clients (revendeurs finaux),
gérés avec la même logique de clôture journalière que les distributeurs,
mais au niveau du client :

- **Sessions clients** : retraits de type `normal` uniquement (pas de
  transfert), recherche de client, modification/suppression d'un retrait
  déjà saisi, bande récapitulative du total déjà enregistré par client
- **Clôture journalière** : une clôture = une journée, formule identique à
  celle des distributeurs — `(souba + nguone_veille − retournés) × prix +
  reliquat − frais`
- **Verrouillage / déverrouillage** d'une clôture déjà validée, avec
  historique des corrections apportées après coup
- **Historique clients** : résumé mensuel (pains vendus, pains pris,
  CA, reliquats) + liste filtrable/triable des versements
- **Gestion clients** : liste plate avec recherche, filtre actif/inactif,
  filtre par distributeur et pagination

> **Note d'architecture** : les pages de clôture (`cloture_detail` côté
> distributeurs, `cloture_client_detail` côté clients) sont **strictement
> en lecture seule au GET**. Le versement affiché à l'écran est calculé en
> mémoire à chaque chargement, mais n'est jamais écrit en base tant qu'il
> n'y a pas eu de POST explicite sur `sauvegarder_versement` /
> `sauvegarder_versement_client`. Cette route utilise `get_or_create` et
> crée elle-même la `Journee` et le `Versement`/`VersementClient` manquants
> si besoin — aucun appel préalable au GET n'est requis.

## Installation (développement local)

```bash
python -m venv venv
source venv/bin/activate          # Windows : venv\Scripts\activate
pip install -r requirements.txt
```

Créer un fichier `.env` à la racine du projet (jamais commité, voir
`.gitignore`) avec :

```
SECRET_KEY=une-cle-secrete-generee-aleatoirement
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
DB_NAME=diackpain
DB_USER=...
DB_PASSWORD=...
DB_HOST=localhost
DB_PORT=5432
```

Puis :

```bash
python manage.py migrate
python manage.py createsuperuser   # rôle 'patron' recommandé
python manage.py runserver
```

## Tests

```bash
python manage.py test
```

- `versements/tests.py` couvre la formule de calcul du versement côté
  distributeurs ainsi que le pipeline complet (transferts, report
  Nguone-veille → Souba, report de reliquat, verrouillage/déverrouillage
  d'une clôture).
- `clients/tests.py` couvre l'équivalent côté clients : services de calcul
  des pains pris, formule `VersementClient.calculer()`, vues de clôture,
  historique et actions sur les retraits (ajout, validation, suppression,
  modification).
- `clients/test_frais.py` couvre spécifiquement le détail des lignes de
  frais (`VersementClientFrais`) et le repli sur le champ `frais` legacy
  quand aucune ligne détaillée n'existe.

## Rôles

| Rôle           | Connexion | Peut valider/clôturer |
|----------------|-----------|------------------------|
| patron         | oui       | oui                    |
| gestionnaire   | oui       | oui                    |
| boutique       | oui (V2, en pause) | non           |
| distributeur   | non — fiche gérée, sans accès direct | non |

Les clients (revendeurs finaux) n'ont pas de compte : ils sont gérés en
tant que fiches rattachées à un distributeur, au même titre que les
distributeurs sont gérés par le patron/gestionnaire.


## Avant un déploiement en production

- Changer `SECRET_KEY` et `DB_PASSWORD` pour des valeurs générées aléatoirement
- Mettre `DEBUG=False`
- `gunicorn` et `dj-database-url` sont déjà dans `requirements.txt`
- Variables d'environnement supplémentaires à prévoir en prod :
  - `DATABASE_URL` (alternative unique aux `DB_NAME`/`DB_USER`/... séparées,
    utilisée via `dj-database-url`)
  - `SECURE_SSL_REDIRECT=True`
  - `SECURE_HSTS_SECONDS`, `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD`
  - `CSRF_TRUSTED_ORIGINS` (domaines autorisés, ex : `https://votre-domaine.com`)

## Déploiement (infrastructure actuelle)

- **Conteneurisation** : Docker Compose (service `web` = Django/Gunicorn, `db` = PostgreSQL)
- **Reverse proxy** : Nginx (`nginx.conf`) avec redirection HTTP → HTTPS et
  certificats Let's Encrypt (domaine `votre-domaine.com`)
- **CI/CD** : GitHub Actions (`.github/workflows/deploy.yml`)
  - sur chaque push/PR vers `dev` ou `main` : `manage.py check`, migrations,
    `collectstatic`, puis `manage.py test` (contre un service Postgres éphémère)
  - au merge sur `main` : déploiement automatique sur le serveur de production
    (`git pull`, rebuild du conteneur `web`, migration en prod)
- **Sauvegardes** : `backup.sh` — dump `pg_dump` du conteneur `db`, compression,
  upload vers S3 (bucket `diackpain-backups-2026`), rétention locale de 7 jours
  (à planifier en cron sur le serveur)

## Applications Django

| App             | Rôle |
|------------------|------|
| `users`          | Authentification, rôles (patron/gestionnaire/boutique/distributeur) |
| `sessions_pain`  | Sessions Karou Souba/Nguone, retraits distributeurs, transferts |
| `versements`     | Clôtures journalières, reliquats, fiches de paie (distributeurs) |
| `clients`        | Clients des distributeurs — même logique de clôture, au niveau client |
| `boutique`       | Module V2, en pause |