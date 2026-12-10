# GR4.0 preflight

Baseline: main, ddbcd6ec517e41b295f239b9154505c006119b0c; version 0.5.0.
Repository /opt/mayhome-center-dev; origin https://github.com/kuongnguyen/mayhome.git.
Clean before writes; main and origin/main both matched baseline (local tracking observation, no network fetch).
Local branches: main, feature/mhc-passkey-ux. Tracking branches: origin/main,
origin/feature/mhc-passkey-ux, origin/review/mhc-dual-connectors.
Authorized feature/gr4-release-management created directly from baseline.

## Architecture and version inventory

Flask application factory, fixed read-only collector, independent verifier; pytest
uses src via pyproject.toml, with tests under tests/. requirements.lock pins dependencies.
Application metadata authority was pyproject.toml 0.5.0; independent runtime copies
were app.py template context and collector.py collector_version. Dashboard derives
its display from context. build_review_bundle.py contained a build label 0.5.0.
README and docs/evidence references describe historical reviews and stay historical.
Verifier VERSION=0.1.0 is an independent tool version. Nextcloud versions and pinned
third-party dependencies are not application versions. JSON/SQLite schema versions
are protocol versions and remain unchanged.

Deployment: packaging/upgrade.py stages sources and a new venv into
/opt/mayhome-center-releases/<SHA>, READY.json records preparation; activation swaps
/opt/mayhome-center with preserved previous release and ACTIVATION.json. Installer
is first-install only. Service templates use root collector and unprivileged web,
loopback 127.0.0.1:5010. preflight.py is read-only host evidence, never authorization.

## Isolation and execution evidence

Checkout resolves to /opt/mayhome-center-dev, independent of production symlink
/opt/mayhome-center -> /opt/mayhome-center-releases/5aade24a6b024580560edcaacea815adcc175cf3.
Unit fixtures write temporary backup/auth/history/release trees. Upgrade calls are
mocked; no production backup producer is called. Optional integrations disabled
by running with an empty environment. Some readers retain production default paths;
these do not write. Passkey writes are explicitly routed to temporary databases.
No production credentials are needed. Development startup performs no service
replacement, but scripts/dev_server.py inherits production reader/auth defaults:
DO NOT USE as-is. Package C will isolate this existing launcher. Runtime smoke will
use explicit temporary paths and loopback only. dev_factory.py uses separate
/var/lib/mayhome-center-dev paths but is not used for this session.

Command: `env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python -m pytest -q -p no:cacheprovider`.
Initial sandbox run: 236 passed, one socket-creation PermissionError (2.46s).
Approved unsandboxed rerun: 237 collected, 237 passed, 0 failed, 0 skipped,
0 warnings, 3.11s. No assertions changed or tests suppressed.
Production files, backup scripts/storage, services and infrastructure were not
mutated by any session operation; independent live-state comparison not performed.

G0: PASS after branch creation. Git writes required escalation because sandbox .git is read-only.
