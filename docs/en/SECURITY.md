# Security and privacy

*[Version française](../fr/SECURITY.md)*

Goal: run models and AI tools on your machine **without opening a door**, to the network, to
the rest of the system, or to your identity. Basic rule, taken from the
[llama.cpp security policy](https://github.com/ggml-org/llama.cpp/security): a model is
untrusted content, and so is everything it produces.

## Threats and controls

| Threat | Control | Where |
|---|---|---|
| Tampered llama.cpp binary | each archive is checked against the SHA-256 digest GitHub publishes; installation is refused without a digest unless `--allow-unverified`; staging directory swapped in only after every check | `engines/installer.py` |
| Malicious archive (zip slip) | members with absolute paths, `..`, escaping links or device files are refused | `engines/archive.py` |
| Booby-trapped model file | only `.gguf` (no executable code, unlike pickle formats); trusted Hugging Face publishers only; other files are deleted | `config/security.toml`, `models/downloader.py` |
| Upstream change under the same name (engine release, model repository) | the llama.cpp build is pinned by `tag` and each enabled model by `revision`; the audit reports anything still floating | `config/`, `security/audit.py` |
| Model modified after download | SHA-256, size, source commit and day recorded on first download in `config/models.lock.json` (versioned), checked before every benchmark and by `security audit --deep` | `models/lockfile.py` |
| Server reachable from the network | `llama-server` always bound to 127.0.0.1; Windows Firewall rules block every engine binary in and out; the audit reports any watched port listening elsewhere | `engines/server.py`, `security/audit.py` |
| Another local program using your server | random API key in an owner-only file, passed with `--api-key-file`, never on the command line | `app.py` (`init`) |
| Local program modified or leaking secrets | started without a shell, with a minimal environment (no tokens or keys) and time limits; its files are fingerprinted on first use and refused when they change, until `programs trust` | `programs/` |
| Executed generated code (v0.2.0) | EvalPlus in a container with no network, read-only root, non-root user, CPU and memory limits | planned ([#19](https://github.com/willproof-labs/edge-smith/issues/19)) |
| Container escape or takeover | no container gets the Docker socket; the Docker TCP API (2375) is reported as a failure; evaluators on an internal network | `security/audit.py`, Ansible `docker` role |
| Compromised or vulnerable Python package | `poetry.lock` pins versions and hashes; `pip-audit` and Dependabot in CI | `.github/` |
| Secrets in the repository | gitleaks in CI over the whole history; Ruff security rules (`S`) | `.github/workflows/ci.yml` |
| Identifying information in the repository | machine alias, redaction, `private/` directory, commit guard | next section |

## Privacy: what is published, what stays private

The repository is meant to be shared; the machine is not. Principle: **publish only what is
needed to interpret the measurements**.

| Information | Where it goes | Why |
|---|---|---|
| Machine name, user name, home and repository paths | **never published**: replaced by the alias and by `<host>`, `<user>`, `<home>`, `<repo>` | they identify the machine and the person |
| Exact computer model, serial number, RAM part numbers, driver versions | `private/hardware-full.json` (never versioned) | useless to compare measurements, useful to track someone |
| CPU and GPU models, VRAM, RAM size and speed | `results/hardware/<alias>.json` (local, copied to your archive with `results archive`), unless `config/privacy.toml` says `publish_hardware = "none"` | needed to compare machines |
| Environment dumps written by third-party tools | masked by key (`redact_json_keys`) and by term | these tools write the whole environment into their reports |
| Dates | the day only, never the time | the time adds nothing to a comparison |

### Four locks

1. **At the source**: everything written to `results/` goes through the redactor, and a
   record that would still contain a sensitive term is refused.
2. **At commit time**: the pre-commit hook runs `edge-smith guard --staged` on the staged
   content and refuses the commit if a sensitive term appears. The list of terms is built
   locally each time (host, user, paths, computer model, serial and part numbers, and your own
   additions in `private/denylist.txt`: name, e-mail, city...), so it is never published.
   Messages show the file, the line and a label such as `<host>`, never the secret itself.
3. **At audit time**: `edge-smith security audit` checks the hook, re-reads every versioned file,
   checks result file names and your git identity.
4. **At archiving**: results never enter this repository (`results/` is ignored);
   `edge-smith results archive` checks every result file again before copying it to the
   archive, and copies nothing if one leaks.

### Git identity

Commit author name and e-mail are published with the history, outside the files. Use
GitHub's no-reply address (Settings > Emails > "Keep my email addresses private"):

```powershell
git config user.name "<login>"
git config user.email "<id>+<login>@users.noreply.github.com"
```

Keep the repository **private** on GitHub until you have decided what you want to show: that
stays reversible, publishing does not.

## The audit

| Check | Fails when |
|---|---|
| network exposure | a watched port listens outside 127.0.0.1, or the Docker API listens on 2375 |
| engine firewall | Windows: fewer than two rules per engine binary |
| engine integrity | an engine was installed without digests (warning) |
| model formats | a non-GGUF file sits in `models/` |
| model lock | a model file has no fingerprint (warning) |
| pinned versions | the llama.cpp build is `latest`, or an enabled model has no revision (warning) |
| model fingerprints (`--deep`) | a model file differs from its fingerprint |
| API key | `private/api.key` is readable by other users |
| commit guard | the pre-commit hook is missing |
| tracked files | a versioned file contains a sensitive term |
| published hardware | a result file name contains a sensitive term |
| git identity | commits use a personal e-mail (warning) |
| dependency lock | `poetry.lock` is missing (warning) |

## Routine

```powershell
poetry run edge-smith security harden-firewall
git add config/models.lock.json
poetry run edge-smith security audit
poetry run edge-smith security audit --deep
```

Block the engines after each installation (administrator terminal on Windows), commit the
lock file after each model download, and run the audit weekly and after any change.

## If private information was committed

1. Do not push. If it is already pushed, consider the information public.
2. Remove it from the files, then rewrite the local history (`git commit --amend` for the
   last commit, `git rebase` for older ones) before pushing.
3. Add the term to `private/denylist.txt` so that the guard catches it next time.

## Accepted residual risks

- **Trust on first use.** The lock detects any later change, not a file that was already
  malicious at the source; hence the short list of trusted publishers.
- **Local traffic is not filtered by the firewall.** That is why local servers require the
  API key.
- **Models are confidently wrong.** Generated code is not verified code: tests and review
  remain the safety net.

## Reporting a vulnerability

Report it privately through GitHub's "Report a vulnerability" button of the repository,
never in a public issue.
