# Pièces justificatives : recevoir des fichiers sans danger

> Guide pédagogique. Objectif : comprendre pourquoi l'envoi de fichiers est l'une des
> fonctions les plus risquées d'une application web, et les protections mises en place à
> l'étape 8b : contrôle du **contenu**, stockage **privé**, nom **aléatoire**, **empreinte**
> vérifiée et téléchargement **contrôlé**.

## Sommaire

1. [Pourquoi c'est dangereux](#1-pourquoi-cest-dangereux)
2. [Ne pas croire l'extension](#2-ne-pas-croire-lextension)
3. [Ne jamais utiliser le nom fourni comme chemin](#3-ne-jamais-utiliser-le-nom-fourni-comme-chemin)
4. [Un dossier que le serveur web ne sert pas](#4-un-dossier-que-le-serveur-web-ne-sert-pas)
5. [L'empreinte SHA-256 : prouver que rien n'a changé](#5-lempreinte-sha-256--prouver-que-rien-na-changé)
6. [Un téléchargement qui ne peut rien exécuter](#6-un-téléchargement-qui-ne-peut-rien-exécuter)
7. [Ne pas laisser de fichier orphelin](#7-ne-pas-laisser-de-fichier-orphelin)
8. [Exercices](#8-exercices)
9. [Questions d'entretien](#9-questions-dentretien)

---

## 1. Pourquoi c'est dangereux

Un formulaire texte reçoit quelques caractères. Un envoi de fichier reçoit **n'importe
quels octets**, sous **n'importe quel nom**, de **n'importe quelle taille**. Les attaques
classiques :

| Attaque | Exemple |
|---------|---------|
| Fichier déguisé | une page HTML contenant un script, nommée `rapport.pdf` |
| Traversée de chemin | un fichier nommé `../../config/settings.py` qui écrase du code |
| Exécution | un script déposé dans un dossier que le serveur web exécute |
| Saturation | des fichiers énormes qui remplissent le disque |
| Macro | un document Word contenant un programme VBA |

Chaque protection ci-dessous répond à une ligne de ce tableau.

---

## 2. Ne pas croire l'extension

L'extension (`.pdf`) et le type annoncé par le navigateur sont choisis par **l'envoyeur**.
On lit donc les premiers octets, la « signature » propre à chaque format :

```python
if head.startswith(b"%PDF-"):
    return "PDF"
if head.startswith(b"\x89PNG\r\n\x1a\n"):
    return "PNG"
```

Les documents Word, Excel et OpenDocument sont des **archives ZIP**. On vérifie leur
structure (la présence de `word/document.xml` pour un `.docx`) **sans rien décompresser** :
seule la table des matières de l'archive est lue. On refuse aussi toute archive qui
contient des macros (`vbaProject.bin`).

Enfin, le type détecté doit correspondre à l'extension : un vrai PNG nommé `photo.jpg` est
refusé. C'est une **liste blanche** : on accepte ce qu'on connaît, on refuse tout le reste
(SVG et HTML compris, car ils peuvent contenir du script).

---

## 3. Ne jamais utiliser le nom fourni comme chemin

Le fichier est rangé sous un nom **que nous fabriquons** :

```python
f"preuves/{organization_id}/{uuid.uuid4().hex}"
```

Le nom d'origine (`rapport final.pdf`) n'est conservé qu'en base, pour l'affichage. Il est
nettoyé : on enlève les dossiers (`../`) et les caractères de contrôle, dont ceux qui
inversent le sens d'affichage du texte (une astuce pour faire passer `fdp.exe` pour
`exe.pdf`).

Avant d'ouvrir un fichier, on vérifie que son nom a exactement la forme attendue :

```python
_STORAGE_NAME.fullmatch(name)
```

> **Piège** : en Python, `re.match(r"^...$", texte)` accepte un saut de ligne à la fin de
> `texte`. Le `$` signifie « fin du texte, **ou juste avant un `\n` final** ». `fullmatch`
> n'a pas ce défaut. Un test vérifie ce cas précis.

---

## 4. Un dossier que le serveur web ne sert pas

Django connaît deux dossiers pour les fichiers :

- `static/` (CSS, JavaScript) : public par nature ;
- `MEDIA_ROOT` : souvent servi directement par le serveur web, donc **public** dès qu'on
  devine l'adresse.

Les preuves vont dans un troisième dossier, `PRIVATE_MEDIA_ROOT`, qui n'a **aucune
adresse web**. La seule façon d'en sortir un fichier est la vue de téléchargement, qui
vérifie à chaque fois :

1. que l'utilisateur est membre de l'organisation (sinon 404) ;
2. que son rôle peut télécharger (RSSI, risk manager, auditeur ; sinon 403) ;
3. que la preuve appartient bien à cette campagne (sinon 404).

---

## 5. L'empreinte SHA-256 : prouver que rien n'a changé

Une **fonction de hachage** transforme un fichier en une courte suite de 64 caractères.
Changer un seul octet du fichier change complètement le résultat.

- À l'arrivée, on calcule l'empreinte et on l'enregistre en base.
- À chaque téléchargement, on la **recalcule**. Si elle diffère, le fichier a été modifié
  sur le disque : il n'est **pas transmis**, et l'incident est journalisé.

L'empreinte est affichée dans la page. Quelqu'un qui a téléchargé la preuve peut la
recalculer chez lui pour vérifier qu'il a bien le même fichier :

```powershell
Get-FileHash .\rapport.pdf -Algorithm SHA256
```

---

## 6. Un téléchargement qui ne peut rien exécuter

La réponse de téléchargement porte quatre en-têtes :

| En-tête | Effet |
|---------|-------|
| `Content-Disposition: attachment` | le navigateur enregistre le fichier au lieu de l'afficher |
| `X-Content-Type-Options: nosniff` | le navigateur ne « devine » pas un autre type que celui annoncé |
| `Content-Security-Policy: default-src 'none'; sandbox` | même affiché, le contenu ne peut lancer aucun script |
| `Cache-Control: private, no-store` | aucune copie dans un cache partagé |

Ce sont plusieurs barrières indépendantes : c'est la **défense en profondeur**.

---

## 7. Ne pas laisser de fichier orphelin

Le fichier est écrit sur le disque, puis la ligne est créée en base. Si la base échoue
entre les deux, le fichier resterait sans propriétaire. Le service l'efface donc dans ce
cas :

```python
try:
    with transaction.atomic():
        stored_name = storage.save(...)
        AuditEvidence.objects.create(...)
except BaseException:
    if stored_name is not None:
        storage.delete(stored_name)
    raise
```

Un test simule une panne (avec `monkeypatch`) et vérifie que le dossier reste vide.

---

## 8. Exercices

1. Créez un fichier texte contenant `<html><script>alert(1)</script></html>`, nommez-le
   `test.pdf`, et essayez de le joindre à une campagne. Quel message obtenez-vous ?
2. Après avoir joint une preuve, ouvrez le dossier `private_media/` : quel est le nom du
   fichier ? Pourquoi n'a-t-il pas d'extension ?
3. Modifiez un octet de ce fichier, puis essayez de le télécharger. Que se passe-t-il ?
   Où trouver la trace de l'incident ?
4. Dans `test_evidence.py`, trouvez le test qui couvre le piège du `$` (§3).

---

## 9. Questions d'entretien

- **Pourquoi l'extension ne suffit-elle pas ?** Elle est choisie par l'envoyeur ; seul le
  contenu dit ce qu'est vraiment le fichier.
- **Pourquoi ne pas servir les preuves comme les images du site ?** Un fichier servi
  directement par le serveur web échappe au contrôle d'accès : quiconque connaît
  l'adresse le télécharge.
- **À quoi sert l'empreinte ?** À prouver l'intégrité : le fichier remis est identique à
  celui déposé. C'est essentiel pour une preuve d'audit.
- **Quelle protection manque encore ?** Une limite de taille au niveau du serveur web.
  Django reçoit d'abord le fichier entier avant de vérifier sa taille (risque résiduel
  RR12, à traiter au déploiement).
