# Déploiement avec Ansible

*[English version](../en/DEPLOYMENT.md)*

## Ce que ça fait

Les playbooks de `deploy/ansible/` installent la même version d'edge-smith sur plusieurs
machines, les tiennent à jour et rapatrient leurs résultats au même endroit :

| Playbook | Effet |
|---|---|
| `provision.yml` | git, Python, Poetry, le dépôt à une version fixée, `edge-smith init`, moteurs vérifiés, règles de pare-feu (Windows), audit |
| `update.yml` | même version partout, puis audit |
| `collect.yml` | récupère les fichiers de résultats propres à chaque machine, puis reconstruit `results/REPORT.md` |

## Nœud de contrôle

Ansible tourne depuis Linux, macOS ou WSL, et gère des machines Linux, macOS et Windows. Sur
un ordinateur Windows, lancez-le depuis WSL :

```bash
pipx install --include-deps ansible-core
cd deploy/ansible
ansible-galaxy collection install -r requirements.yml
```

La dernière commande a besoin d'Ansible Galaxy. Quand ce site est en panne, installez plutôt le
paquet `ansible` de PyPI : il contient déjà les deux collections, et la CI vérifie les
playbooks avec lui.

```bash
pipx uninstall ansible-core
pipx install --include-deps "ansible>=12.3,<13"
```

Sans la première ligne, pipx garde les commandes de l'`ansible-core` déjà installé.

## Inventaire et secrets

```bash
cp inventory/hosts.example.yml inventory/hosts.yml
ansible-vault create group_vars/lab_windows/vault.yml
```

`inventory/hosts.yml` nomme vos machines et n'est jamais versionné. Les mots de passe vont dans
un fichier ansible-vault, référencé par `{{ vault_windows_password }}` ; préférez les clés SSH
quand c'est possible. Renseignez `edge_smith_repo_url` et `edge_smith_version` dans
`group_vars/all.yml` : un tag garde toutes les machines exactement sur le même code.

## Installation

```bash
ansible-playbook playbooks/provision.yml --ask-vault-pass
```

Les téléchargements de modèles sont ignorés par défaut (plusieurs Go par modèle) : mettez
`edge_smith_download_models: true` pour les inclure.

## Mise à jour

```bash
ansible-playbook playbooks/update.yml -e edge_smith_version=v0.2.0
```

## Collecter les résultats de toutes les machines

```bash
ansible-playbook playbooks/collect.yml
```

Chaque machine affiche les fichiers qu'elle a mesurés elle-même (`edge-smith results mine`) ;
seuls ceux-là sont rapatriés dans le `results/` du nœud de contrôle : une copie périmée du
fichier d'une autre machine n'écrase donc jamais une version plus récente. Le rapport est
ensuite reconstruit. Relisez-le, puis lancez `edge-smith results archive` sur le nœud de
contrôle pour copier les résultats dans l'archive ([ARCHIVE.md](ARCHIVE.md)).

## Particularités de Windows

- Les machines Windows sont jointes par OpenSSH (recommandé) ou WinRM en HTTPS.
- Git et Python viennent de winget ; Poetry de pipx.
- L'étape du pare-feu demande les droits administrateur (`become` avec `runas`).

## Limites

Les playbooks sont vérifiés par `ansible-playbook --syntax-check` en CI, mais n'ont pas encore
tourné sur de vraies machines : une issue du backlog suit le premier essai sur WSL et Windows.
