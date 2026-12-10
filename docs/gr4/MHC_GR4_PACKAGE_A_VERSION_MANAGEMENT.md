# Package A: centralized version management

Authority: src/mayhome_center/version.py __version__=0.5.1. Semantic version
validation fails explicitly without echoing the invalid value. setuptools dynamic
metadata reads the same attribute; no manually synchronized package version.
Flask initialization and template context, collector_version and review bundle
label derive from application_version(). Healthz remains exactly {alive:true};
authentication and API compatibility preserved. No styling/template layout change.
Historical documentation, dependency versions and independent verifier unchanged.

Added tests/test_version.py: 10 cases covering authority, semantic validity,
packaging configuration, UI/collector consistency, health/auth compatibility,
Git-free execution, invalid-source sanitization and review label propagation.
Full suite: 247 collected, 247 passed, 0 failed/skipped/warnings, 3.33s.
Sandbox-only attempt: 246 passed, socket fixture denied; approved rerun passed.
Isolated temporary source wheel built using existing setuptools, no network:
mayhome_center-0.5.1.dist-info/METADATA confirms Version: 0.5.1 without Git.
No new dependency. git diff --check passed. Changes confined to release concerns.
Production and Backup Engine not modified by session operations.

GA: PASS. Local commit: the commit containing this report, titled
feat(release): centralize application version management; exact SHA recorded in
subsequent reports to avoid a self-referential commit hash.

Verified local Package A commit: e291ab6bf98c3ddfdedb0ad539992c2e65f8395d. GA PASS after commit verification.
