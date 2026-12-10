# Package B: release identity

Package A commit e291ab6bf98c3ddfdedb0ad539992c2e65f8395d verified with
kuongnguyen <cuongnh@outlook.com>; all eight checkpoint files preserved. GA PASS.

Schema 1 lives in mayhome_center.release. Exact fields: application (MAYHOME CENTER),
version (Package A authority), source_revision (full lowercase 40-character SHA or
null), source_provenance (git-verified-build or unavailable), built_at (explicit UTC
YYYY-MM-DDTHH:MM:SSZ or null), build_id (development-<SHA> or null), source_state
(clean or unknown), channel (development), schema_version (integer 1).
short_revision is derived from the first 12 SHA characters for authorized display.
No published-release claim, Git tag, deployment timestamp or installed instance ID
is invented. Packaged build identity describes its source, not proof of deployment.

Build-time generator verifies exact checkout root, clean tracked/untracked state,
HEAD and committed version; refuses dirty/incorrect sources. Timestamp is explicit,
otherwise unknown. Equivalent inputs produce identical JSON. CLI writes only a new
file outside the checkout; refuses overwrite and in-checkout output. Artifact
integration and byte-level source verification follow in Package C.

Runtime reads package-local release.json once on startup; no Git, network or writes.
Missing optional metadata yields explicit unavailable/unknown identity. Required
missing metadata and any present invalid metadata fail startup. Strict validation
rejects extra/missing keys, duplicate JSON keys, symlinks, oversized/invalid JSON,
unsupported schema, invalid UTC timestamps, revision and version mismatch. Failure
messages contain fixed codes, never raw content, configuration or filesystem paths.
Existing authenticated /readyz adds release; ready/freshness/status unchanged.
Unauthenticated /healthz remains exactly {alive:true}; routes/auth/UI styling unchanged.
setuptools includes generated package-local release.json when present.

Tests/test_release.py adds 21 cases: B01–B15, including Git-free packaged reads,
immutable runtime behavior, clean/dirty/incorrect source, metadata corruption,
authentication compatibility, timestamp/provenance and secret filtering.
A first targeted test failed because its setup inherited its own test token without
a session key; corrected only test configuration, preserving the security guard.
Complete regression: 268 collected, 268 passed, 0 failed/skipped/warnings, 3.58s.
git diff --check passed. No production or Backup Engine mutation performed.

GB: PASS validation; local commit is the commit containing this report,
feat(release): add structured release identity and metadata. Exact SHA follows in
Package C report. Advance only after successful commit verification.

Verified local Package B commit: c0acb3babb772c1fcec934a520986b269bcfa0ff. GB PASS after commit verification.
