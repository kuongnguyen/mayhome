# Package C: deployment hardening

GB commit c0acb3babb772c1fcec934a520986b269bcfa0ff verified; clean checkpoint.
Existing architecture retained: packaging/upgrade.py prepare/activate/rollback,
versioned releases and atomic current symlink. No parallel execution mechanism.

## Inventory and preservation

Application-owned replaceable: src Python/templates/static, pyproject.toml,
requirements.lock. Generated artifacts: release.json and ARTIFACT-MANIFEST.json;
prepared release adds a new venv and READY.json, then ACTIVATION.json. These are not
tracked source outputs. Host-specific secrets/config: /etc/mayhome-center.env,
service unit files/drop-ins, preserved unchanged. Persistent data: hardware/history
under /var/lib/mayhome-center and auth under /var/lib/mayhome-center-auth, preserved
without rollback to old data. Protected external integrations: backup storage,
Nextcloud, Docker, DNS/tunnels, timers, mounts, TLS and other host infrastructure.
Web user/group mayhome-center, root collector; systemd privilege templates unchanged.

## Implementation

mayhome_center.deployment builds an exact source artifact from clean committed Git
bytes. SHA-256 inventory checks completeness, unexpected/missing files, corruption,
metadata/version/lock consistency and unsafe paths/symlinks. No signing claim.
Read-only preflight/plan validates explicit approved target, resolved paths,
configuration/data permissions, previous release/identity, free space, dependency
preparation evidence and protected boundaries. Missing required conditions fail.
A raw artifact is not dependency-ready. Source artifact excludes venv; prepared
runtime environments are separately validated with protected preparation evidence.
No process/service operations occur in preflight. Exit 2 means blocked; diagnostics
use fixed codes and never echo config values or raw filesystem exceptions.

Existing upgrade helper now stages verified artifacts and produces READY only after
successful dependency installation/pip check/installed identity/Python/SQLite smoke.
Activation validates prepared artifact and preflight before any service stop, keeps
rollback identity and original states, and verifies runtime health. A health/start
failure restores previous release and verifies rollback runtime. Explicit rollback
validates identity and preserves current data. No actual execution against production.
Existing baseline upgrade tests use fuller source fixtures and mocked readiness;
all original behavioral assertions are retained. Additional tests exercise integrated
preflight and health failure rollback. No baseline test was removed or suppressed.

scripts/dev_server.py uses an environment allowlist and existing temporary lifetime;
mayhome_center.dev explicitly routes status/history/auth to temporary paths, disables
Passkeys in development, and permits only loopback hosts. Production factory defaults
and relying-party configuration are unchanged. scripts/gr4_smoke.py verifies a
packaged candidate in unprivileged temporary Gunicorn on an inherited loopback
socket, using synthetic auth/status and shutting down only its child process.

## Verification and execution contract

See RELEASE_PREPARATION_GUIDE.md for implemented commands, future GR5 execution
sequence, ownership rules, preserved paths and rollback failure boundaries.
C01–C20 covered by 35 new deployment cases plus enhanced existing upgrade fixtures.
Targeted deployment/upgrade/packaging: 60 passed, 1.12s. Complete suite: 303 collected,
303 passed, zero failed/skipped/warnings, 4.78s before final documentation/tool QA.
During development two new-test setup expectations were corrected: RuntimeError
compatibility retained for hardened preparation errors; raw artifact fixture moved
outside its staged destination to reach dependency-readiness validation. No safety
assertion weakened. Final full-suite results recorded below after final C review.

Production preservation: no service/config/data/backup operations performed; no
independent live infrastructure comparison claimed. GR5 execution remains forbidden.
GC validation and final local commit reference follow after full verification.

Final C review added a minimal semantic-version parser correction for hyphens in
build labels (three additive regression cases) and a writable-source rejection
case. Artifact directories/files are normalized to 0755/0644 regardless of umask;
prepared code/env ownership is checked for the production plan. Initial fixture
copies retained group-write modes and correctly failed the stricter validator;
fixture generation now matches the builder's normalized mode contract. Assertions
were retained. Review bundles read committed bytes and include accurate source
identity instead of copying an unverified worktree while labeling it with HEAD.

Final C results: 39 new deployment cases; 64 targeted deployment/upgrade/packaging
cases passed in 1.19s. Complete regression: 307 collected, 307 passed, zero
failed/skipped/warnings, 4.47s. git diff --check PASS. No unrelated dependencies,
UI assets, Backup Engine or infrastructure files changed.
GC: PASS validation. Local commit is this report's containing commit,
feat(release): harden deployment preflight and rollback contracts; exact SHA recorded
in GR4.5 and final report after successful commit verification.

Verified local Package C commit: 48937ad3d09f6edd908077600363d9dd6ae364e6. GC PASS after commit verification.
