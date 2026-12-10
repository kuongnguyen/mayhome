# MHC 0.5.1 — GR4 implementation RC1 acceptance

Result: PASS for the development candidate. Publication and production deployment
remain unauthorized. No operational production acceptance is claimed.

## Repository and commit references

Development directory: /opt/mayhome-center-dev.
Baseline main: ddbcd6ec517e41b295f239b9154505c006119b0c.
Implementation branch: feature/gr4-release-management.

| Package | Local commit |
|---|---|
| A | e291ab6bf98c3ddfdedb0ad539992c2e65f8395d |
| B | c0acb3babb772c1fcec934a520986b269bcfa0ff |
| C / exact tested implementation | 48937ad3d09f6edd908077600363d9dd6ae364e6 |

Final documentation-inclusive HEAD is provided separately in terminal output, not
invented inside its own commit. Four local commits relative to baseline after that
final documentation commit. Local main remains at baseline; no remote write.
Git author kuongnguyen <cuongnh@outlook.com>. Original eight Package A files were
preserved at the resumed checkpoint and successfully committed before Package B.

## Gates and regression

| Gate | Result | Evidence |
|---|---|---|
| G0 | PASS | Correct isolated checkout/baseline; 237 tests; authorized branch |
| GA | PASS | Single 0.5.1 authority; 247 tests; verified local commit |
| GB | PASS | Validated provenance; 268 tests; verified local commit |
| GC | PASS | Artifact/preflight/plan/rollback fixtures; 307 tests; verified local commit |
| G45 | PASS | 307 tests, retained baseline, runtime/wheel/CLI smoke, final repository audit |

Final: 307 collected/passed, zero failed/errors/skipped/warnings, 4.55s. All 237
baseline IDs retained; 70 additional tests. Package A 10, Package B 21, Package C 39.
Original security and upgrade assertions preserved. Exact tested code is Package C.
Final commit changes documentation only. Full detail in the global regression report.

## Release engineering

Single version authority: src/mayhome_center/version.py. setuptools dynamic version,
Flask UI context, collector and review label derive from it. Runtime version 0.5.1.
Metadata schema 1 records application/version, full revision, provenance, optional
explicit UTC time, development build ID/channel and source state. Missing unbuilt
identity is unknown, invalid present identity fails, packaged runtime needs no Git.
Detailed identity is added only to existing authenticated /readyz. Healthz unchanged.
A small semantic-version build-label parser correction was found/tested in C.

Artifact identity: 48937ad3d09f6edd908077600363d9dd6ae364e6; 30 intended files,
SHA-256 exact inventory, manifest hash
f5aa6549ba02aabb9abb58d6338abfc1dd9a238fb6c822cea18870c6e0dcf1c0.
Metadata timestamp unknown/null; candidate channel development. No signature or
published-release/deployment provenance implied. Git-free wheel build/install and
unprivileged loopback runtime passed. Preflight and dry-run CLI fixtures passed
without any target/config/data/mode changes. Failure/rollback tested with mocked
service operations and preserved current persistent data, never real backups.
See RELEASE_PREPARATION_GUIDE.md for actual commands and future execution contract.

## Protected infrastructure preservation

| System | Session evidence | Independent live-state comparison |
|---|---|---|
| Production application | No installation/activation/file changes performed | Not performed |
| Production services | No service commands executed | Not performed |
| Production configuration | No writes; no secrets loaded | Not performed |
| Persistent production data | No database writes/migrations | Not performed |
| Backup Engine RC1.3 | Read-only relationship retained; fixtures pass | Not performed |
| Backup scripts | No protected script changes/execution | Not performed |
| Backup schedules | No timer or schedule operations | Not performed |
| Backup snapshots | No real snapshot read/hash/write/prune | Not performed |
| Nextcloud | No application/database operations | Not performed |
| Docker | No live container/network operations | Not performed |
| Cloudflare Tunnel | No live route/config/service operations | Not performed |
| AdGuard Home | No operations | Not performed |
| Systemd timers | Repository templates unchanged; no host changes | Not performed |
| Mount points | No mount or permission changes | Not performed |
| TLS certificates | No reads/writes or replacement | Not performed |

Production checkout boundary was independently observed read-only. Preservation
above describes this session's operations, not a fabricated before/after audit of
all host systems. Source security/service templates and protected integration
business logic were compared against baseline and retained.

## Documentation inventory

All paths relative to /opt/mayhome-center-dev:

- docs/gr4/MHC_GR4_0_PREFLIGHT_REPORT.md
- docs/gr4/MHC_GR4_PACKAGE_A_VERSION_MANAGEMENT.md
- docs/gr4/MHC_GR4_PACKAGE_B_RELEASE_IDENTITY.md
- docs/gr4/MHC_GR4_PACKAGE_C_DEPLOYMENT_HARDENING.md
- docs/gr4/MHC_GR4_5_GLOBAL_REGRESSION_REPORT.md
- docs/gr4/MHC_0_5_1_GR4_RC1_ACCEPTANCE_REPORT.md
- docs/gr4/RELEASE_PREPARATION_GUIDE.md
- docs/gr4/evidence/validation.json

## Risks, unperformed checks and next decision

No unresolved mandatory GR4 verification, blockers or release-blocking warnings.
Sandbox socket restrictions required approved unprivileged test execution outside
the sandbox. Git metadata writes required escalation. Intermediate test-development
failures and fixes are disclosed in package reports. No assertion was weakened.

GR5 must establish fresh live host safety/maintenance/guard/mount/backup/schedule,
configuration compatibility, root/code ownership, disk and dependency readiness,
authenticated runtime checks and production rollback health. Legacy releases without
metadata retain unknown identity. Raw artifacts are never dependency-ready; old
READY-only candidates cannot use hardened activation. Cryptographic signing is not
implemented. No crash-safe multi-step transaction is claimed; rollback failure
requires operator intervention. No live production backup or rollout was attempted.

Ready for owner review before GR4.6. Do not push, create a PR, merge, tag, publish,
configure infrastructure or deploy without separate explicit owner authorization.

MHC 0.5.1 — GR4 IMPLEMENTATION RC1: PASS
