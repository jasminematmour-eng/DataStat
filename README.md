# StatLab — analyse statistique avec Django

Application web où chaque utilisateur, avec son propre compte :

1. **saisit des nombres** ou **importe** un fichier (CSV, TSV, Excel `.xlsx`/`.xls`, JSON) ;
2. **sélectionne** lignes et colonnes par *slicing* (`0:10`, `-5:`, `::2`, noms de colonnes) et par filtre (`age >= 30`) ;
3. obtient les **statistiques** : moyenne, médiane, mode, écart-type (échantillon et population), variance, quartiles, asymétrie, kurtosis… ;
4. **visualise** : histogramme, courbe, nuage de points, boîte à moustaches, barres, effectifs, heatmap de corrélation ;
5. retrouve ses **jeux de données** et son **historique** d'analyses, privés.

Pour l'administrateur : un **admin Django personnalisé** et un **tableau de bord** d'usage.

6. étudie les **lois de probabilité** (page « Lois de probabilité », `/laws/`) :
   discrètes (Bernoulli, binomiale, uniforme discrète, Poisson) et continues (uniforme, normale/gaussienne),
   avec probabilités, espérance, variance, graphiques, et simulation d'un échantillon analysable.

Stack : Django, pandas, numpy, matplotlib, seaborn, SQLite.

## Installation et lancement (VS Code)

Dans le terminal, depuis le dossier qui contient `manage.py` :

```bash
pip install -r requirements.txt
python manage.py migrate                  # crée la base de données
python manage.py createsuperuser          # crée VOTRE compte administrateur
python manage.py runserver
```

(Un environnement virtuel est recommandé : `python -m venv .venv` puis `.venv\Scripts\activate`.)

Puis ouvrir :

| Adresse | Contenu |
|---|---|
| <http://127.0.0.1:8000/> | Le site (redirige vers la connexion) |
| <http://127.0.0.1:8000/accounts/register/> | Inscription |
| <http://127.0.0.1:8000/admin/> | Administration + tableau de bord |

### Données de démonstration (facultatif)

```bash
python manage.py seed_demo
```

Crée les comptes `admin`, `demo`, `alice`, `bob`, des jeux de données et 14 jours d'historique,
pour voir le tableau de bord rempli. Le mot de passe est **généré aléatoirement et affiché une seule fois**
dans le terminal (ou choisissez-le avec `--password`).

## Ce qui a été ajouté

### Comptes utilisateurs (`django.contrib.auth`)
- Inscription (nom d'utilisateur, e-mail unique, mot de passe validé), connexion, déconnexion.
- **Mot de passe oublié** : l'e-mail de réinitialisation s'affiche **dans le terminal** où tourne `runserver`
  (backend « console »). Pour de vrais e-mails, configurer SMTP dans `config/settings.py` (`EMAIL_*`).
- Changement de mot de passe pour un utilisateur connecté.

### Données et historique par utilisateur
- Toutes les vues sont protégées par `@login_required`.
- Chaque requête passe par `Dataset.objects.for_user(request.user)` : un utilisateur obtient une **404**
  sur le jeu de données d'un autre (voir `test_workspace.py::IsolationTests`).
- Modèles : `Dataset` (jeu), `Column` (description d'une colonne), `Analysis` (une ligne d'historique : outil + paramètres).
- Page **Historique** (filtrable par outil, paginée) et rappel des 5 dernières analyses.
- Limite de 25 jeux de données par utilisateur (`MAX_DATASETS_PER_USER`).

### Admin Django personnalisé (`analyzer/admin.py`)
- **Jeux de données** : `list_display` (nom, propriétaire, origine, lignes, colonnes, nb d'analyses, date),
  filtres (origine, date, propriétaire), recherche (nom, fichier, utilisateur, e-mail, **noms de colonnes**),
  navigation par date, **inline des colonnes** (type, valeurs manquantes/distinctes), **aperçu en lecture seule**
  des 10 premières lignes (HTML échappé).
- **Actions** :
  - *Exporter la sélection en CSV (liste des jeux)* ;
  - *Exporter les données des jeux sélectionnés* (un CSV, ou un ZIP si plusieurs).
  Les CSV sont prêts pour Excel français (BOM UTF-8, séparateur `;`, virgule décimale) et protégés
  contre l'**injection de formules** (`=`, `+`, `-`, `@` en début de cellule texte).
- **Analyses (historique)** : journal en lecture seule, filtres, recherche, export CSV.
- **Utilisateurs** : admin standard + colonnes « jeux » et « analyses ».

### Tableau de bord d'administration (`analyzer/dashboard.py`)
Affiché en haut de la page d'accueil de l'admin, uniquement pour qui a la permission de voir l'historique.
Tout est calculé par des **requêtes d'agrégation SQL** (`COUNT`, `SUM`, `AVG`, `GROUP BY`, `TruncDate`) :
7 requêtes, quel que soit le volume (vérifié par un test).

- chiffres clés : utilisateurs, jeux de données, analyses, analyses sur 7 jours, utilisateurs actifs ;
- **analyses par jour** sur 14 jours ;
- **outils les plus utilisés** ;
- utilisateurs les plus actifs ; jeux de données par origine.

## Tests

```bash
python manage.py test
```

108 tests : calculs, import, slicing, graphiques, comptes, isolation entre utilisateurs, admin, exports, agrégations.

## Structure

```
statlab/
├── manage.py
├── requirements.txt
├── config/                    # réglages, URLs
└── analyzer/
    ├── services.py            # import, stats, slicing, graphiques (pandas/numpy, sans Django)
    ├── distributions.py       # lois discrètes et continues (sans Django)
    ├── models.py              # Dataset, Column, Analysis
    ├── views.py, forms.py, urls.py
    ├── admin.py, admin_site.py, admin_apps.py, dashboard.py, exports.py
    ├── migrations/
    ├── management/commands/seed_demo.py
    ├── static/analyzer/style.css
    ├── templates/{analyzer,registration,admin}/
    └── test_*.py, tests.py
```

## Où sont stockées les données ?

Base SQLite et fichiers des jeux de données : dossier `var/` à côté de `manage.py`
(ou `~/.statlab` si ce dossier n'est pas inscriptible, ce qui arrive sous Windows dans certains dossiers protégés).
Pour choisir l'emplacement : variable d'environnement `STATLAB_DATA_DIR`.

## Avant une mise en production

- Définir `STATLAB_SECRET_KEY` (valeur secrète), `STATLAB_DEBUG=0` et `STATLAB_ALLOWED_HOSTS=votre-domaine.com`.
- Servir les fichiers statiques (`collectstatic`, WhiteNoise ou nginx) et utiliser un serveur WSGI (gunicorn, waitress).
- Configurer un vrai backend e-mail (SMTP) pour la réinitialisation des mots de passe.
- Ajouter une protection contre les tentatives de connexion répétées (par ex. `django-axes`).
- Planifier la sauvegarde du dossier de données ; remplacer SQLite par PostgreSQL si beaucoup d'utilisateurs simultanés.



<b>Projet realise par : Matmour Yassmine et Haddouche Aya
