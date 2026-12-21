
# 📊 StatLab — Application d'analyse statistique avec Django

**Projet réalisé par : Matmour Yassmine et Haddouche Aya**

## 📌 Présentation du projet

StatLab est une application web développée avec Django permettant aux utilisateurs de réaliser des analyses statistiques à partir de données saisies manuellement ou importées depuis différents formats de fichiers.

Chaque utilisateur dispose d'un espace personnel sécurisé pour gérer ses jeux de données, effectuer des analyses statistiques, visualiser les résultats et consulter son historique.

L'application propose également un module dédié aux lois de probabilité ainsi qu'un tableau de bord d'administration personnalisé.

---

## 🛠️ Technologies utilisées

- Python
- Django
- Pandas
- NumPy
- Matplotlib
- Seaborn
- SQLite
- HTML / CSS / JavaScript
- Bootstrap (si utilisé)

---

# 📸 Présentation des interfaces de l'application

## 1. Authentification et gestion des comptes

### 🔐 Page de connexion

Cette interface permet aux utilisateurs de se connecter à leur espace personnel.

![Page de connexion](images/connc.png)

### 📝 Page d'inscription

Permet la création d'un nouveau compte utilisateur avec validation des informations.

![Page d'inscription](images/insc.png)

### 🔑 Réinitialisation du mot de passe

Permet à l'utilisateur de demander la réinitialisation de son mot de passe.

![Mot de passe oublié](images/6.png)

---

## 2. Mes jeux de données

### 📁 Espace personnel – Mes jeux

Cette page affiche les jeux de données appartenant à l'utilisateur connecté.

Fonctionnalités :
- Consulter ses jeux de données.
- Ajouter un nouveau dataset.
- Consulter les informations de chaque dataset.
- Accéder aux analyses.

![Mes jeux](images/Screenshot%202026-12-21%20163101.png)

### 📥 Importation des données

L'utilisateur peut importer des fichiers aux formats :

- CSV
- TSV
- Excel (.xlsx / .xls)
- JSON

![Importation des données](images/1.png)

### 📋 Aperçu des données

Affichage des données importées sous forme de tableau avec les noms des colonnes, les lignes et les informations descriptives.

![Aperçu des données](images/2.png)

---

## 3. Sélection et filtrage des données

### 🔎 Slicing et filtrage

Cette fonctionnalité permet de sélectionner des lignes et des colonnes à l'aide de différentes expressions.

Exemples :

- `0:10` : sélectionner les dix premières lignes.
- `-5:` : sélectionner les cinq dernières lignes.
- `::2` : sélectionner une ligne sur deux.
- `age >= 30` : filtrer les observations selon une condition.

![Slicing et filtrage](images/3.png)

---

## 4. Analyse statistique

### 📊 Statistiques descriptives

StatLab calcule automatiquement plusieurs indicateurs statistiques :

- Moyenne.
- Médiane.
- Mode.
- Variance.
- Écart-type (échantillon et population).
- Minimum et maximum.
- Quartiles.
- Asymétrie (Skewness).
- Kurtosis.


---

## 5. Visualisation des données

### 📈 Graphiques statistiques

L'application permet de représenter graphiquement les données pour faciliter leur interprétation.

Les visualisations disponibles sont :

- Histogramme.
- Courbe.
- Nuage de points.
- Boîte à moustaches (Boxplot).
- Diagramme en barres.
- Graphique des effectifs.
- Heatmap de corrélation.

![Visualisations statistiques](images/Screenshot%202026-12-21%20163202.png)

## 6. Lois de probabilité

### 📐 Page des lois de probabilité

Accessible via l'adresse `/laws/`.

Cette section permet d'étudier différentes distributions de probabilités.

**Lois discrètes :**
- Loi de Bernoulli.
- Loi binomiale.
- Loi uniforme discrète.
- Loi de Poisson.

**Lois continues :**
- Loi uniforme continue.
- Loi normale (Gaussienne).


![Lois de probabilité](images/4.png)

### 📊 Calcul des probabilités

L'utilisateur peut sélectionner une loi, saisir ses paramètres et obtenir :

- Les probabilités.
- L'espérance mathématique.
- La variance.
- La représentation graphique de la distribution.


---

## 7. Historique des analyses

### 🕘 Historique personnel

Chaque utilisateur peut retrouver ses analyses précédentes.

Fonctionnalités :

- Consulter les analyses réalisées.
- Identifier le jeu de données utilisé.
- Consulter le type d'analyse.
- Retrouver les paramètres utilisés.
- Filtrer l'historique par outil.
- Naviguer entre les pages.

![Historique des analyses](images/5.png)

---


---

# ⚙️ Installation et configuration

## 1. Cloner le projet

```bash
git clone https://github.com/jasminematmour-eng/DataStat.git
cd DataStat
```

## 2. Créer un environnement virtuel

```bash
python -m venv .venv
```

Activation sous Windows :

```powershell
.venv\Scripts\activate
```

## 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

## 4. Effectuer les migrations

```bash
python manage.py migrate
```

## 5. Créer un compte administrateur

```bash
python manage.py createsuperuser
```

## 6. Lancer l'application

```bash
python manage.py runserver
```

---

# 🌐 Accès à l'application

| Page | Adresse |
|---|---|
| Accueil | http://127.0.0.1:8000/ |
| Inscription | http://127.0.0.1:8000/accounts/register/ |
| Lois de probabilité | http://127.0.0.1:8000/laws/ |
| Administration | http://127.0.0.1:8000/admin/ |

---

# 🧪 Tests

Pour exécuter les tests du projet :

```bash
python manage.py test
```

Le projet comporte 108 tests couvrant notamment :

- Les calculs statistiques.
- L'importation des fichiers.
- Le slicing et le filtrage.
- Les graphiques.
- L'authentification.
- L'isolation des données entre utilisateurs.
- L'administration.
- Les exportations.
- Le tableau de bord.

---

# 🔒 Sécurité et confidentialité

StatLab intègre plusieurs mécanismes de sécurité :

- Authentification des utilisateurs.
- Protection des pages privées.
- Isolation des jeux de données entre utilisateurs.
- Contrôle d'accès aux datasets.
- Validation des mots de passe.
- Protection contre l'injection de formules lors des exportations CSV.

---

# 📂 Structure du projet

```text
DataStat/
│
├── manage.py
├── requirements.txt
│
├── config/
│   ├── settings.py
│   ├── urls.py
│   └── ...
│
├── analyzer/
│   ├── services.py
│   ├── distributions.py
│   ├── models.py
│   ├── views.py
│   ├── forms.py
│   ├── urls.py
│   ├── admin.py
│   ├── dashboard.py
│   ├── exports.py
│   ├── migrations/
│   ├── management/
│   ├── static/
│   ├── templates/
│   └── test_*.py
│
└── screenshots/
    ├── login.png
    ├── register.png
    ├── password_reset.png
    ├── mes_jeux.png
    ├── importation.png
    ├── apercu_donnees.png
    ├── filtrage.png
    ├── statistiques.png
    ├── visualisations.png
    ├── heatmap.png
    ├── lois_probabilite.png
    ├── calcul_probabilite.png
    ├── simulation.png
    ├── historique.png
    ├── dashboard_admin.png
    ├── admin_users.png
    ├── admin_datasets.png
    └── export.png
```

---

# 👩‍💻 Auteurs

**Projet réalisé par :**

- Matmour Yassmine
- Haddouche Aya

**Projet académique :** StatLab – Analyse statistique avec Django.

---

