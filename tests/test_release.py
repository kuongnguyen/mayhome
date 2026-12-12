import json
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from mayhome_center import create_app
from mayhome_center.version import application_version
from mayhome_center.release import (MetadataError, build_metadata, load_metadata,
    public_identity, unavailable_metadata, validate_metadata)

ROOT=Path(__file__).resolve().parents[1]
SHA='a'*40


@pytest.fixture
def metadata():
    return {**unavailable_metadata(), 'source_revision':SHA,
        'source_provenance':'git-verified-build','source_state':'clean',
        'build_id':'development-'+SHA,'built_at':'2026-12-10T12:00:00Z'}


def test_valid_identity_and_short_revision(metadata, tmp_path):
    path=tmp_path/'release.json';path.write_text(json.dumps(metadata))
    assert load_metadata(path,required=True) == metadata
    assert metadata['version']==application_version()
    assert public_identity(metadata)['source_revision']==SHA
    assert public_identity(metadata)['short_revision']==SHA[:12]


@pytest.mark.parametrize('field,value',[
    ('schema_version',2),('schema_version',True),('version','0.5.0'),
    ('source_revision','abc123'),('source_state','dirty'),('channel','published'),
    ('built_at','2026-12-10T12:00:00+07:00'),('built_at','2026-02-30T00:00:00Z'),
    ('built_at','secret'),('build_id','v0.5.1'),('source_provenance','guessed')])
def test_invalid_metadata_rejected(metadata,field,value):
    metadata[field]=value
    with pytest.raises(MetadataError) as error:validate_metadata(metadata)
    assert 'secret' not in str(error.value)


def test_optional_timestamp_and_unknown_identity(metadata,tmp_path):
    metadata['built_at']=None
    assert validate_metadata(metadata)['built_at'] is None
    assert load_metadata(tmp_path/'missing')==unavailable_metadata()
    with pytest.raises(MetadataError,match='MISSING'):load_metadata(tmp_path/'missing',required=True)
    metadata.pop('application')
    with pytest.raises(MetadataError):validate_metadata(metadata)


@pytest.mark.parametrize('body',['{','[]','{"schema_version":1,"schema_version":1}', 'x'*16385])
def test_corrupted_metadata(tmp_path,body):
    path=tmp_path/'release.json';path.write_text(body)
    with pytest.raises(MetadataError):load_metadata(path)


def test_packaged_no_git_immutable_runtime(metadata,tmp_path,monkeypatch):
    package=tmp_path/'mayhome_center';package.mkdir()
    for name in ('version.py','release.py'):shutil.copyfile(ROOT/'src/mayhome_center'/name,package/name)
    (package/'__init__.py').write_text('')
    path=package/'release.json';path.write_text(json.dumps(metadata));before=path.read_bytes()
    result=subprocess.run([sys.executable,'-c',
        "from mayhome_center.release import load_metadata; print(load_metadata()['source_revision'])"],
        cwd=tmp_path,env={'PATH':''},capture_output=True,text=True,check=True)
    assert result.stdout.strip()==SHA and path.read_bytes()==before
    monkeypatch.setenv('MHC_AUTH_TOKEN','DO_NOT_DISCLOSE')
    app=create_app({'SECRET_KEY':'test','AUTH_TOKEN':'test','PASSKEY_ENABLED':False,
        'RELEASE_METADATA_PATH':path,'RELEASE_METADATA_REQUIRED':True,
        'STATUS_PATH':str(tmp_path/'status'),'HISTORY_PATH':str(tmp_path/'history'),'AUTH_DB':str(tmp_path/'auth')})
    client=app.test_client()
    assert client.get('/healthz').json=={'alive':True}
    assert client.get('/readyz',headers={'X-Forwarded-User':'owner'}).status_code==401
    with client.session_transaction() as session:session['authenticated']=True
    path.write_text('corrupt after startup')
    response=client.get('/readyz')
    assert response.status_code==503 and response.json['freshness']=='unavailable'
    assert response.json['release']['source_revision']==SHA
    assert 'DO_NOT_DISCLOSE' not in response.text and str(tmp_path) not in response.text
    assert path.read_text()=='corrupt after startup'
    with pytest.raises(MetadataError):create_app({'RELEASE_METADATA_PATH':path,'AUTH_TOKEN':'','PASSKEY_ENABLED':False})


def git(source,*args):
    return subprocess.run(['git',*args],cwd=source,check=True,capture_output=True,text=True).stdout.strip()


@pytest.fixture
def checkout(tmp_path):
    source=tmp_path/'source';source.mkdir();git(source,'init')
    directory=source/'src/mayhome_center';directory.mkdir(parents=True)
    shutil.copyfile(ROOT/'src/mayhome_center/version.py',directory/'version.py')
    git(source,'add','.');git(source,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','fixture')
    return source


def test_generation_clean_deterministic_and_dirty_rejected(checkout):
    identity=build_metadata(checkout)
    assert identity==build_metadata(checkout)
    assert identity['source_revision']==git(checkout,'rev-parse','HEAD')
    assert identity['built_at'] is None and identity['channel']=='development'
    (checkout/'untracked').write_text('secret')
    with pytest.raises(MetadataError,match='SOURCE_NOT_CLEAN'):build_metadata(checkout)


def test_generation_modified_or_wrong_source_rejected(checkout):
    (checkout/'src/mayhome_center/version.py').write_text('__version__="9.9.9"')
    with pytest.raises(MetadataError):build_metadata(checkout)
    git(checkout,'add','.');git(checkout,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','different')
    with pytest.raises(MetadataError,match='SOURCE_VERSION_MISMATCH'):build_metadata(checkout)


def test_metadata_symlink_rejected(metadata,tmp_path):
    original=tmp_path/'original';original.write_text(json.dumps(metadata))
    path=tmp_path/'release.json';path.symlink_to(original)
    with pytest.raises(MetadataError):load_metadata(path)
