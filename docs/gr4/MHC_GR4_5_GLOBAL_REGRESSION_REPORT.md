# GR4.5 global regression

Tested implementation revision: 48937ad3d09f6edd908077600363d9dd6ae364e6.
Baseline: ddbcd6ec517e41b295f239b9154505c006119b0c, 237 tests.

## Automated regression and coverage preservation

Command: `env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python -m pytest -q -p no:cacheprovider --junitxml /tmp/mhc-gr4-acceptance-zb9190j9/final-tests.xml`.
Approved execution outside socket-restricted sandbox; unprivileged uid 1000.
307 collected; 307 passed; zero failures, errors, skips, warnings. Console: 4.55s;
JUnit suite: 4.540s. G0 baseline: 237 passed in 3.11s. GA: 247 passed in 3.33s.
GB: 268 passed in 3.58s. GC final: 307 passed in 4.47s.
Additions: A 10, B 21, C 39 = 70. Independently collected archived baseline test IDs
versus candidate: 237 retained, zero missing, 70 added. AST comparison confirms all
original assertions in the only modified baseline suite (test_upgrade.py) unchanged.
Other baseline tests unchanged. Fuller fixture setup supports the hardened format;
separate integrated fixture tests exercise new preflight/health rollback paths.

## Release identity and artifacts

Runtime, wheel metadata and release identity version 0.5.1. A clean checkout built
30 intended files from committed Git bytes. Manifest SHA-256:
f5aa6549ba02aabb9abb58d6338abfc1dd9a238fb6c822cea18870c6e0dcf1c0.
Source revision exactly the tested commit; provenance git-verified-build, clean,
channel development, build_id development-<full SHA>, timestamp null (unknown).
No publication/tag/deployment identity claimed. Checksums establish integrity only.
Metadata generator CLI produced identical identity. Artifact verification passed;
a deliberately modified temporary artifact failed CLI verification with exit 2 and
ARTIFACT_CHECKSUM_MISMATCH. No actual release corruption was performed.

An isolated source copy without .git built mayhome_center-0.5.1-py3-none-any.whl
using the existing setuptools. Wheel metadata and embedded release.json matched.
Installed with --no-index --no-deps into a temporary site directory. Python -I with
PATH empty imported that installed package, validated required metadata/version and
created an explicitly isolated app with successful health check. No network/Git
runtime requirement; no new dependencies installed into the project environment.

## Authentication, backup and deployment

All baseline owner/Passkey challenge/real registration-login/replay/revocation,
logout, CSRF, session, host validation, spoofing and API mutation-rejection tests pass.
Auth middleware and security headers have no behavioral edits. Production relying
party and trusted proxy/service boundaries unchanged. No UI/CSS/template edits.

Backup fixtures retain checkpoint structure, streamed checksum/gzip verification,
read-only retention projection, stale-data behavior and execution/deletion rejection.
Independent verifier remains version 0.1.0. Backup business-logic modules unchanged;
collector changes only import/version propagation. No production hash/backup/prune,
retention change, migration or backup schedule/service operation was performed.

Actual CLI preflight and plan against an owned /tmp fixture both exited 0 with
checks_passed:true, rollback_ready:true and deployment_allowed:false. Complete
fixture snapshot (file bytes, link targets, modes) unchanged. Synthetic config/data
preserved. Mocked installation, service start/stop, health-failure restoration and
explicit rollback tests pass. Invalid paths, symlinks, source overlap, corruption,
missing readiness/config/data/rollback/storage conditions are rejected.
Fixture dependency readiness is synthetic; it is not live production evidence.

## Development runtime smoke

Command: `env -i PATH=/usr/bin:/bin LANG=C.UTF-8 .venv/bin/python scripts/gr4_smoke.py --artifact /tmp/mhc-gr4-acceptance-zb9190j9/artifact`.
PASS, uid 1000, prebound ephemeral 127.0.0.1 socket, one Gunicorn worker/two threads.
All data paths in a new temporary directory; synthetic credentials, no inherited
production settings, no live connector probes. Verified health, login page,
CSRF rejection, login, dashboard/about/backups/logs/admin, cache protection,
authenticated readiness/version/full SHA, synthetic connector endpoint, false backup
execution capability, spoofed header rejection, logout and rejected logged-out
readiness. No runtime ERROR/Traceback. Stopped/waited only for the temporary child;
artifact verification passed again afterward with unchanged metadata.

## Repository audit and limitations

Full baseline diff reviewed: release tooling/version/docs/tests only, no credentials,
local configuration, backup contents, caches, build outputs or dependency upgrades.
Existing service templates, TLS/infrastructure/config files and UI assets unchanged.
git diff baseline --check and git fsck --full exit 0. main and origin/main tracking
reference remain the baseline. No Git remote write, tag, merge, PR or deployment.
Final documentation-only commit and final clean HEAD are recorded in terminal
acceptance output; no implementation code changes after this tested revision.

No release-blocking warnings or outstanding mandatory GR4 checks. Live production
service health, real backup integrity, actual schedules, operational permissions,
maintenance/guard/tunnel evidence, resource profile and production rollout/rollback
have not been exercised or independently compared; these are GR5 prerequisites,
not claimed by development acceptance. No browser/device Passkey ceremony or new
responsive screenshots were run; existing automated Passkey coverage passed and
UI assets were unchanged. Temporary raw XML/artifacts remain outside the repository;
sanitized evidence summary is committed in evidence/validation.json.

G45: PASS for development RC acceptance, with final documentation and clean-tree
verification completed by the final local commit/audit. No GR4.6 or GR5 authorization.
