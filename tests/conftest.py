"""Release fixtures contain source copies and fake dependency readiness, never services."""
import json
from pathlib import Path
import shutil
import pytest
from mayhome_center.deployment import digest, encoded, MANIFEST, METADATA
from mayhome_center.release import unavailable_metadata

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def candidate_factory():
    def make(destination,sha='a'*40,prepared=True):
        destination.mkdir()
        shutil.copytree(ROOT/'src',destination/'src',ignore=shutil.ignore_patterns('__pycache__','*.egg-info'))
        for name in ('pyproject.toml','requirements.lock'):shutil.copyfile(ROOT/name,destination/name)
        metadata={**unavailable_metadata(),'source_revision':sha,'source_provenance':'git-verified-build',
            'source_state':'clean','build_id':'development-'+sha}
        (destination/METADATA).write_bytes(encoded(metadata))
        files={path.relative_to(destination).as_posix():digest(path.read_bytes()) for path in destination.rglob('*') if path.is_file()}
        (destination/MANIFEST).write_bytes(encoded({'schema_version':1,'release':metadata,'files':files}))
        if prepared:
            executable=destination/'.venv/bin/python';executable.parent.mkdir(parents=True);executable.write_text('fixture executable only');executable.chmod(0o755)
            (destination/'READY.json').write_text(json.dumps({'sha':sha,'manifest_sha256':digest((destination/MANIFEST).read_bytes()),
                'lock_sha256':digest((destination/'requirements.lock').read_bytes()),'pip_check':'pass',
                'installed_version':metadata['version'],'python_compatible':True}))
        # Match the builder's normalized 0755/0644 artifact ownership contract.
        for path in [destination,*destination.rglob('*')]:
            path.chmod(0o755 if path.is_dir() or path.name=='python' else 0o644)
        return destination
    return make
