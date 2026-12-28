# Deployment with Ansible

*[Version française](../fr/DEPLOYMENT.md)*

## What it does

The playbooks in `deploy/ansible/` install the same version of edge-smith on several machines,
keep them up to date, and bring their results back to one place:

| Playbook | Effect |
|---|---|
| `provision.yml` | git, Python, Poetry, the repository at a fixed version, `edge-smith init`, verified engines, firewall rules (Windows), audit |
| `update.yml` | same version everywhere, then audit |
| `collect.yml` | fetch each machine's own result files, then rebuild `results/REPORT.md` |

## Control node

Ansible runs from Linux, macOS or WSL, and manages Linux, macOS and Windows machines. On a
Windows computer, run it from WSL:

```bash
pipx install --include-deps ansible-core
cd deploy/ansible
ansible-galaxy collection install -r requirements.yml
```

The last command needs Ansible Galaxy. When that site is down, install the `ansible` package
from PyPI instead: it already contains both collections, and CI checks the playbooks with it.

```bash
pipx uninstall ansible-core
pipx install --include-deps "ansible>=12.3,<13"
```

Without the first line, pipx keeps the commands of the `ansible-core` already installed.

## Inventory and secrets

```bash
cp inventory/hosts.example.yml inventory/hosts.yml
ansible-vault create group_vars/lab_windows/vault.yml
```

`inventory/hosts.yml` names your machines and is never versioned. Passwords go in an
ansible-vault file, referenced as `{{ vault_windows_password }}`; prefer SSH keys whenever
possible. Set `edge_smith_repo_url` and `edge_smith_version` in `group_vars/all.yml`: a tag keeps
every machine on exactly the same code.

## Provision

```bash
ansible-playbook playbooks/provision.yml --ask-vault-pass
```

Model downloads are skipped by default (several GB per model): set
`edge_smith_download_models: true` to include them.

## Update

```bash
ansible-playbook playbooks/update.yml -e edge_smith_version=v0.2.0
```

## Collect results from every machine

```bash
ansible-playbook playbooks/collect.yml
```

Each machine prints the files it measured itself (`edge-smith results mine`); only those are
fetched into the control node's `results/`, so a stale copy of another machine's file never
overwrites a fresher one. The report is then rebuilt. Review it, then run
`edge-smith results archive` on the control node to copy the results to the archive
([ARCHIVE.md](ARCHIVE.md)).

## Windows specifics

- Windows machines are reached over OpenSSH (recommended) or WinRM over HTTPS.
- Git and Python come from winget; Poetry from pipx.
- The firewall step needs administrator rights (`become` with `runas`).

## Limits

The playbooks are checked by `ansible-playbook --syntax-check` in CI, but they have not yet
run against real machines: a backlog issue tracks the first run on WSL and Windows.
