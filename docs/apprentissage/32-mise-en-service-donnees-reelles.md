# Utiliser l'application avec des données réelles (en local)

> Guide pratique. La base réelle est séparée de la démonstration : la « Clinique des
> Tilleuls » (fictive) reste dans `db.sqlite3`, vos données vont ailleurs.

## 1. Où sont les données

| Élément | Emplacement | Contenu |
|---------|-------------|---------|
| Base de données | `D:\GRC-HUB-donnees\grc.sqlite3` | Organisations, comptes, études, mesures, évaluations, audits, journal d'audit |
| Pièces justificatives | `D:\GRC-HUB-donnees\preuves\` | Fichiers déposés dans les audits (noms aléatoires) |
| Clés secrètes | `D:\Projet\.env` | `SECRET_KEY`, `MFA_ENCRYPTION_KEY`, `AUDIT_LOG_HMAC_KEY` |

Le dossier `D:\GRC-HUB-donnees` est **hors du projet** : il ne peut pas partir sur
GitHub par erreur, et il survit à une réinstallation du code.

Le fichier `.env` indique la base utilisée (lignes `DATABASE_URL` et
`PRIVATE_MEDIA_ROOT`). Pour revenir à la démonstration, suivez les commentaires de ce
fichier, puis redémarrez le serveur.

## 2. Premiers pas

### Méthode simple (double-clic)

| Fichier | Rôle |
|---------|------|
| Raccourci **GRC-HUB** du Bureau (`Demarrer-GRC-HUB.bat`) | Démarre le serveur et ouvre le navigateur. Fermer la fenêtre noire arrête le serveur. Un second double-clic ouvre seulement le navigateur. |
| `scripts\creer-compte.bat` | Crée un compte (e-mail, nom, administrateur O/N, puis mot de passe tapé à l'abri des regards). |

Ensuite, suivez les étapes c, d et e ci-dessous.

### Méthode manuelle (PowerShell)

Dans PowerShell, depuis `D:\Projet` :

```powershell
.\.venv\Scripts\Activate.ps1
```

**a. Votre compte d'administrateur de la plateforme.** Le mot de passe est demandé au
clavier (il ne s'affiche pas pendant la saisie) :

```powershell
python manage.py create_account --email vous@votre-organisme.fr --full-name "Prénom Nom" --staff
```

**b. Lancer l'application :**

```powershell
python manage.py runserver
```

**c. Créer votre organisation :** ouvrez <http://127.0.0.1:8000/admin-plateforme/>,
connectez-vous, ajoutez une **Organisation**, puis dans le tableau « Adhésions »
rattachez votre compte avec le rôle **RSSI**.

**d. Activer la double authentification** à la première connexion (obligatoire pour le
RSSI et l'auditeur) : une application comme Google Authenticator, Microsoft
Authenticator ou Aegis suffit. Conservez les codes de récupération en lieu sûr.

**e. Créer les comptes de l'équipe** (même commande, sans `--staff`), puis, en tant que
RSSI, menu **Administration → Membres** : ajouter chaque personne avec son rôle.

## 3. Sauvegarder (à faire régulièrement)

Une sauvegarde = **le dossier de données ET le fichier `.env`**, ensemble :

- sans `MFA_ENCRYPTION_KEY`, les doubles authentifications ne fonctionnent plus ;
- sans `AUDIT_LOG_HMAC_KEY`, le journal d'audit ne peut plus être vérifié.

Arrêtez d'abord le serveur (`Ctrl C`), puis :

```powershell
$jour = Get-Date -Format "yyyy-MM-dd"; Copy-Item -Recurse "D:\GRC-HUB-donnees" "E:\Sauvegardes\GRC-HUB-$jour"; Copy-Item "D:\Projet\.env" "E:\Sauvegardes\GRC-HUB-$jour\.env"
```

(`E:\Sauvegardes` : un disque externe ou un dossier synchronisé **chiffré**. La
sauvegarde contient des données sensibles et les clés : elle doit être protégée
comme l'original.)

## 4. Contrôles utiles

```powershell
python manage.py verify_audit_log
```

Vérifie que le journal d'audit n'a pas été modifié. Notez le « dernier maillon » affiché
**hors de l'application** (un document papier ou un autre support) : il permet de
détecter une suppression des derniers événements.

```powershell
python manage.py capture_indicators
```

Fige le relevé mensuel des indicateurs (une fois par mois ; le RSSI peut aussi le faire
depuis la page « Indicateurs »). Ce sont ces relevés qui dessinent les courbes de
tendance du tableau de bord.

## 5. Précautions

- **Ne lancez pas `load_demo`** sur la base réelle : elle y ajouterait l'organisation
  fictive (cloisonnée, mais inutile). Pour la démonstration, rebasculez d'abord le
  `.env`.
- **Usage local uniquement** : le mode développement (`DEBUG=True`) et `runserver` ne
  conviennent pas à un accès depuis le réseau. `runserver` n'écoute que sur
  `127.0.0.1` : gardez-le ainsi. Un accès par d'autres postes demande un vrai
  déploiement (HTTPS, réglages de production, sauvegardes automatiques).
- **E-mails** : en local, ils s'affichent dans le terminal du serveur (par exemple le
  lien « mot de passe oublié »), ils ne sont pas envoyés.
- **Pièces justificatives** : ne déposez que ce qui est nécessaire à l'audit (données
  personnelles minimisées, RGPD).
