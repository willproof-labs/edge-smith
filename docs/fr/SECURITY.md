# Sécurité et confidentialité

*[English version](../en/SECURITY.md)*

Objectif : faire tourner des modèles et des outils d'IA sur votre machine **sans ouvrir de
porte**, ni vers le réseau, ni vers le reste du système, ni vers votre identité. Règle de
base, reprise de la [politique de sécurité de llama.cpp](https://github.com/ggml-org/llama.cpp/security) :
un modèle est un contenu non fiable, et tout ce qu'il produit aussi.

## Menaces et parades

| Menace | Parade | Où |
|---|---|---|
| Binaire llama.cpp altéré | chaque archive est comparée à l'empreinte SHA-256 publiée par GitHub ; installation refusée sans empreinte, sauf `--allow-unverified` ; dossier temporaire mis en place seulement après tous les contrôles | `engines/installer.py` |
| Archive malveillante (zip slip) | les membres avec chemin absolu, `..`, lien sortant ou fichier de périphérique sont refusés | `engines/archive.py` |
| Fichier modèle piégé | seuls les `.gguf` (aucun code exécutable, contrairement aux formats pickle) ; éditeurs Hugging Face de confiance uniquement ; les autres fichiers sont supprimés | `config/security.toml`, `models/downloader.py` |
| Changement en amont sous le même nom (release de moteur, dépôt de modèle) | la build de llama.cpp est figée par `tag` et chaque modèle activé par `revision` ; l'audit signale tout ce qui flotte encore | `config/`, `security/audit.py` |
| Modèle modifié après téléchargement | SHA-256, taille, commit source et jour enregistrés au premier téléchargement dans `config/models.lock.json` (versionné), vérifiés avant chaque benchmark et par `security audit --deep` | `models/lockfile.py` |
| Serveur joignable depuis le réseau | `llama-server` toujours lié à 127.0.0.1 ; règles du pare-feu Windows qui bloquent chaque binaire de moteur en entrée et en sortie ; l'audit signale tout port surveillé qui écoute ailleurs | `engines/server.py`, `security/audit.py` |
| Autre programme local qui utilise votre serveur | clé d'API aléatoire dans un fichier lisible par vous seul, passée par `--api-key-file`, jamais en ligne de commande | `app.py` (`init`) |
| Programme local modifié ou qui récupère des secrets | lancé sans shell, avec un environnement minimal (ni jetons ni clés) et des délais maximaux ; ses fichiers reçoivent une empreinte à la première utilisation et sont refusés s'ils changent, jusqu'à `programs trust` | `programs/` |
| Code généré exécuté (v0.2.0) | EvalPlus dans un conteneur sans réseau, racine en lecture seule, utilisateur non root, CPU et mémoire bornés | prévu ([#19](https://github.com/willproof-labs/edge-smith/issues/19)) |
| Évasion ou prise de contrôle de conteneur | aucun conteneur ne reçoit le socket Docker ; l'API TCP de Docker (2375) est signalée en échec ; évaluateurs sur un réseau interne | `security/audit.py`, rôle Ansible `docker` |
| Paquet Python compromis ou vulnérable | `poetry.lock` fige versions et empreintes ; `pip-audit` et Dependabot en CI | `.github/` |
| Secrets dans le dépôt | gitleaks en CI sur tout l'historique ; règles de sécurité de Ruff (`S`) | `.github/workflows/ci.yml` |
| Informations identifiantes dans le dépôt | alias de machine, nettoyage, dossier `private/`, garde-fou de commit | section suivante |

## Confidentialité : ce qui est publié, ce qui reste privé

Le dépôt est fait pour être partagé ; la machine, non. Principe : **ne publier que ce qui sert
à interpréter les mesures**.

| Information | Où elle va | Pourquoi |
|---|---|---|
| Nom de la machine, nom d'utilisateur, chemins du dossier personnel et du dépôt | **jamais publiés** : remplacés par l'alias et par `<host>`, `<user>`, `<home>`, `<repo>` | ils identifient la machine et la personne |
| Modèle exact de l'ordinateur, numéro de série, références des barrettes, versions des pilotes | `private/hardware-full.json` (jamais versionné) | inutiles pour comparer des mesures, utiles pour pister quelqu'un |
| Modèles de CPU et de GPU, VRAM, quantité et vitesse de RAM | `results/hardware/<alias>.json` (local, copié dans votre archive par `results archive`), sauf si `config/privacy.toml` indique `publish_hardware = "none"` | nécessaires pour comparer des machines |
| Relevés d'environnement écrits par des outils tiers | masqués par clé (`redact_json_keys`) et par terme | ces outils écrivent tout l'environnement dans leurs rapports |
| Dates | le jour seulement, jamais l'heure | l'heure n'apporte rien à une comparaison |

### Quatre verrous

1. **À la source** : tout ce qui est écrit dans `results/` passe par le nettoyeur, et un
   enregistrement qui contiendrait encore un terme sensible est refusé.
2. **Au commit** : le hook pre-commit lance `edge-smith guard --staged` sur le contenu indexé et
   refuse le commit si un terme sensible apparaît. La liste des termes est construite
   localement à chaque fois (machine, utilisateur, chemins, modèle de l'ordinateur, numéros de
   série et de pièces, et vos ajouts dans `private/denylist.txt` : nom, e-mail, ville...) : elle
   n'est donc jamais publiée. Les messages indiquent le fichier, la ligne et une étiquette
   comme `<host>`, jamais le secret lui-même.
3. **À l'audit** : `edge-smith security audit` vérifie le hook, relit tous les fichiers versionnés,
   contrôle les noms des fichiers de résultats et votre identité git.
4. **À l'archivage** : les résultats n'entrent jamais dans ce dépôt (`results/` est
   ignoré) ; `edge-smith results archive` revérifie chaque fichier de résultats avant de le
   copier dans l'archive, et ne copie rien si l'un d'eux contient une information privée.

### Identité git

Le nom et l'e-mail de l'auteur des commits sont publiés avec l'historique, en dehors des
fichiers. Utilisez l'adresse *no-reply* de GitHub (Settings > Emails > « Keep my email
addresses private ») :

```powershell
git config user.name "<login>"
git config user.email "<id>+<login>@users.noreply.github.com"
```

Gardez le dépôt **privé** sur GitHub tant que vous n'avez pas décidé de ce que vous voulez
montrer : cela reste réversible, une publication non.

## L'audit

| Contrôle | Échoue quand |
|---|---|
| network exposure | un port surveillé écoute ailleurs que sur 127.0.0.1, ou l'API Docker écoute sur 2375 |
| engine firewall | Windows : moins de deux règles par binaire de moteur |
| engine integrity | un moteur a été installé sans empreintes (avertissement) |
| model formats | un fichier non GGUF se trouve dans `models/` |
| model lock | un fichier modèle n'a pas d'empreinte (avertissement) |
| pinned versions | le build llama.cpp est `latest`, ou un modèle activé n'a pas de révision (avertissement) |
| model fingerprints (`--deep`) | un fichier modèle diffère de son empreinte |
| API key | `private/api.key` est lisible par d'autres utilisateurs |
| commit guard | le hook pre-commit manque |
| tracked files | un fichier versionné contient un terme sensible |
| published hardware | le nom d'un fichier de résultats contient un terme sensible |
| git identity | les commits utilisent un e-mail personnel (avertissement) |
| dependency lock | `poetry.lock` manque (avertissement) |

## Routine

```powershell
poetry run edge-smith security harden-firewall
git add config/models.lock.json
poetry run edge-smith security audit
poetry run edge-smith security audit --deep
```

Bloquez les moteurs après chaque installation (terminal administrateur sous Windows),
committez le fichier de verrouillage après chaque téléchargement de modèle, et lancez l'audit
chaque semaine et après tout changement.

## Si une information privée a été committée

1. Ne poussez pas. Si c'est déjà poussé, considérez l'information comme publique.
2. Retirez-la des fichiers, puis réécrivez l'historique local (`git commit --amend` pour le
   dernier commit, `git rebase` pour les plus anciens) avant de pousser.
3. Ajoutez le terme à `private/denylist.txt` pour que le garde-fou l'attrape la prochaine fois.

## Risques résiduels assumés

- **Confiance au premier téléchargement.** Le verrou détecte tout changement ultérieur, pas un
  fichier déjà piégé à la source ; d'où la courte liste d'éditeurs de confiance.
- **Le trafic local n'est pas filtré par le pare-feu.** C'est pour cela que les serveurs locaux
  exigent la clé d'API.
- **Les modèles se trompent avec aplomb.** Un code généré n'est pas un code vérifié : les tests
  et la relecture restent le filet de sécurité.

## Signaler une vulnérabilité

Signalez-la en privé avec le bouton « Report a vulnerability » du dépôt sur GitHub, jamais
dans une issue publique.
