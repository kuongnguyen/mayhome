# GR4 release preparation guide

Run development commands from /opt/mayhome-center-dev with its existing .venv.
No command below publishes source. Build from a clean committed checkout only.

```sh
PYTHONPATH=src .venv/bin/python -c 'from mayhome_center.version import application_version; print(application_version())'
PYTHONPATH=src .venv/bin/python -m mayhome_center.release --source /opt/mayhome-center-dev --output /tmp/mhc-release-identity.json
PYTHONPATH=src .venv/bin/python -m mayhome_center.deployment build --source /opt/mayhome-center-dev --artifact /tmp/mhc-0.5.1-artifact
PYTHONPATH=src .venv/bin/python -m mayhome_center.deployment verify --artifact /tmp/mhc-0.5.1-artifact
.venv/bin/python scripts/gr4_smoke.py --artifact /tmp/mhc-0.5.1-artifact
```

Outputs must not exist. Timestamp defaults to null; optionally supply --built-at
2026-12-10T12:00:00Z when that explicit UTC build input is justified. No timestamp
is guessed. Build outputs are restricted to new paths under /tmp outside checkout.
Artifact bytes come from git archive of the verified clean HEAD, not uncommitted
source copies. No venv, tests, docs, host config, backups, or local data are packaged.
release.json is included in package data when building an installed wheel.
ARTIFACT-MANIFEST.json hashes all intended files including release.json, excluding
itself; no circular hash. This is integrity, not trusted signing/authenticity.
Review zip is a distinct source-review bundle, not an installable deployment artifact.

## Read-only preflight and plan

```sh
PYTHONPATH=src .venv/bin/python -m mayhome_center.deployment preflight --artifact /tmp/mhc-0.5.1-artifact --target /opt/mayhome-center
PYTHONPATH=src .venv/bin/python -m mayhome_center.deployment plan --artifact /tmp/mhc-0.5.1-artifact --target /opt/mayhome-center
```

Raw artifacts never claim dependency readiness; missing host conditions produce
blockers and exit 2. Neither operation installs, activates, changes ownership, runs
migrations, mutates config/data, or calls services. --prepared verifies the protected
READY.json evidence from prepare: manifest/lock digests, installed version, Python
compatibility, pip check and venv executable. Production prepared candidates must be
under /opt/mayhome-center-releases/<full SHA>. Fixture-only --fixture-root must be
an owned, non-symlink directory below /tmp with the same layout; it is never a
production approval switch. All plans return deployment_allowed:false.

Isolated preflight, rollback and installation-failure verification:

```sh
env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python -m pytest -q tests/test_deployment.py tests/test_upgrade.py
```

Unit fixtures explicitly fabricate dependency-ready records and mock service calls;
these records are not evidence of a production environment. Real prepare executes
venv installation, pip check and isolated installed-package checks before READY.
The full suite needs permission to create a loopback socket for one existing test.

## Future GR5 execution — NOT AUTHORIZED FOR EXECUTION DURING GR4

Existing commands remain packaging/upgrade.py prepare, activate and rollback, with
--reviewed; activation/rollback additionally require --sha FULL_REVIEWED_SHA.
They require root on mayhome and a configured source Python environment containing
the declared application dependencies. Invoke using the reviewed checkout's .venv
Python (the helper now imports release tooling). Do not run the first-install script
against an existing installation.

Future sequence: confirm exact target, reviewed SHA and explicit deployment
approval; complete independent read-only host safety audit in ops-runbook.md
including maintenance/guard/backup/markers/mounts/tunnel. Establish configuration
compatibility and current release rollback health before preparation. Preserve
/etc/mayhome-center.env, /var/lib/mayhome-center, /var/lib/mayhome-center-auth,
unit files/drop-ins and every external backup/infrastructure path. No schema/data
migrations are included in GR4. Paths must exist and pass permission/ownership
checks; missing/ambiguous safety information is a blocker, never auto-repaired.

prepare stages committed files into a new SHA release, builds its venv, validates
installed version/metadata/SQLite/Python and pip check, then writes protected READY.
It never stops current services. An installation failure leaves a partial release
for inspection and no READY; no automatic deletion or reuse. Fresh preflight and
integrity checks precede activation. backup_idle must confirm loaded/inactive/success.
Only the three fixed MHC units may be affected. Preserve the entire legacy directory
if needed, record previous identity/unit states, atomically replace the current
symlink on the same filesystem, then restore prior active web/timer states.

Automatic health checks cover fixed loopback health (no proxies/redirects), web/timer
state, fresh collector output and installed identity where known. Failure restores
the previous symlink and original unit states and verifies previous runtime health.
Reactivation cannot overwrite ACTIVATION.json. Rollback validates previous identity
and configuration compatibility remains an operator prerequisite. Legacy identity
without metadata is explicitly legacy-unverified with unknown version/revision.
Rollback never restores old databases over current data and never deletes backups.
Manual authenticated readiness/UI/connector checks remain mandatory for GR5.
A failure during rollback itself returns failure and requires operator intervention;
no success is reported. No claim of crash-safe multi-operation transaction or
cryptographic authenticity is made. New prepare evidence is required for new
candidates; old READY-only candidates cannot bypass hardened activation.
