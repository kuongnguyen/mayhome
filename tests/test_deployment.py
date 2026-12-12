import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from mayhome_center import deployment as d
from mayhome_center import dev
from mayhome_center.release import MetadataError
from mayhome_center.version import application_version

ROOT=Path(__file__).resolve().parents[1]
SHA='a'*40


@pytest.fixture
def plan_tree(tmp_path,candidate_factory):
    base=tmp_path/'releases';base.mkdir()
    old=candidate_factory(base/('b'*40))
    candidate=candidate_factory(base/SHA)
    current=tmp_path/'mayhome-center';current.symlink_to(old)
    config=tmp_path/'config';config.mkdir();secret=config/'mayhome-center.env';secret.write_text('TOKEN=SECRET_SENTINEL');secret.chmod(0o600)
    for name in ('data','auth'):
        path=tmp_path/name;path.mkdir(mode=0o700);(path/'current.db').write_text('CURRENT_DATA')
    return tmp_path,candidate,current,old,secret


def report(tree,**kwargs):
    root,candidate,current,*_=tree
    return d.preflight(candidate,str(current),root,prepared=True,**kwargs)


def snapshot(root):
    return {p.relative_to(root).as_posix():(p.lstat().st_mode, p.readlink().as_posix() if p.is_symlink() else p.read_bytes() if p.is_file() else None)
            for p in root.rglob('*')}


def test_valid_preflight_and_readonly_plan(plan_tree,monkeypatch):
    before=snapshot(plan_tree[0])
    monkeypatch.setattr(subprocess,'run',lambda *a,**k:pytest.fail('No process or service operations allowed'))
    result=report(plan_tree)
    assert result['checks_passed'] and result['rollback_ready']
    assert result['dry_run'] and not result['deployment_allowed']
    assert result['version_transition']==[application_version()]*2
    assert snapshot(plan_tree[0])==before
    assert 'SECRET_SENTINEL' not in json.dumps(result)


@pytest.mark.parametrize('name', ['src/mayhome_center/app.py','requirements.lock',d.MANIFEST])
def test_missing_artifact_file_rejected(plan_tree,name):
    (plan_tree[1]/name).unlink()
    assert not report(plan_tree)['checks_passed']


@pytest.mark.parametrize('mutation',['modified','unexpected','metadata','schema','version','symlink','traversal'])
def test_artifact_integrity_failures(plan_tree,mutation):
    root=plan_tree[1]
    if mutation=='modified':(root/'src/mayhome_center/app.py').write_text('modified')
    if mutation=='unexpected':(root/'local.env').write_text('SECRET_SENTINEL')
    if mutation=='metadata':(root/d.METADATA).write_text('{bad')
    if mutation in ('schema','version','traversal'):
        manifest=json.loads((root/d.MANIFEST).read_text())
        if mutation=='schema':manifest['release']['schema_version']=2
        if mutation=='version':manifest['release']['version']='0.5.0'
        if mutation=='traversal':manifest['files']['../outside']='a'*64
        (root/d.MANIFEST).write_text(json.dumps(manifest))
    if mutation=='symlink':
        file=root/'src/mayhome_center/app.py';file.unlink();file.symlink_to(plan_tree[4])
    result=report(plan_tree)
    assert not result['checks_passed'] and result['blockers']
    assert 'SECRET_SENTINEL' not in json.dumps(result)


@pytest.mark.parametrize('target',['','/','/etc','/var/lib/mayhome-center','/mnt/nextcloud_backup','relative','/tmp/../etc','/opt/mayhome-center'])
def test_protected_and_unapproved_target_rejected(plan_tree,target):
    result=d.preflight(plan_tree[1],target,plan_tree[0],prepared=True)
    assert not result['checks_passed']


def test_unsafe_symlink_and_overlap(plan_tree):
    root,candidate,current,old,secret=plan_tree
    current.unlink();current.symlink_to(root/'data')
    assert not report(plan_tree)['checks_passed']
    current.unlink();current.symlink_to(candidate)
    result=report(plan_tree)
    assert not result['checks_passed'] and result['blockers']==['SOURCE_DESTINATION_OVERLAP']


@pytest.mark.parametrize('missing',['previous','configuration','persistent','ready','python','pip','storage'])
def test_missing_required_safety_information(plan_tree,missing,monkeypatch):
    root,candidate,current,old,secret=plan_tree
    if missing=='previous':(old/'src/mayhome_center/app.py').unlink()
    if missing=='configuration':secret.unlink()
    if missing=='persistent':shutil.rmtree(root/'data')
    if missing=='ready':(candidate/'READY.json').unlink()
    if missing=='python':(candidate/'.venv/bin/python').unlink()
    if missing=='pip':
        ready=json.loads((candidate/'READY.json').read_text());ready['pip_check']='unknown';(candidate/'READY.json').write_text(json.dumps(ready))
    if missing=='storage':monkeypatch.setattr(d.shutil,'disk_usage',lambda *a:type('Space',(),{'free':0})())
    assert not report(plan_tree)['checks_passed']


def test_unsafe_permissions_and_unprepared_dependency_block(plan_tree):
    secret=plan_tree[4];secret.chmod(0o644)
    assert not report(plan_tree)['checks_passed']
    secret.chmod(0o600)
    # Raw artifact verification passes, but unprepared dependency readiness never does.
    for name in ('READY.json',): (plan_tree[1]/name).unlink()
    shutil.rmtree(plan_tree[1]/'.venv')
    raw=plan_tree[0]/'raw-artifact';shutil.move(plan_tree[1],raw)
    result=d.preflight(raw,str(plan_tree[2]),plan_tree[0])
    assert result['blockers']==['DEPENDENCIES_NOT_PREPARED']


def test_cli_failure_exit_and_no_leaks(plan_tree):
    root,candidate,current,*_=plan_tree
    before=snapshot(root)
    result=subprocess.run([sys.executable,'-m','mayhome_center.deployment','plan',
        '--artifact',str(candidate),'--target','/etc','--fixture-root',str(root),'--prepared'],
        env={'PATH':'/usr/bin:/bin','PYTHONPATH':str(ROOT/'src')},capture_output=True,text=True)
    assert result.returncode==2
    assert json.loads(result.stdout)['checks_passed'] is False
    assert 'SECRET_SENTINEL' not in result.stdout+result.stderr
    assert snapshot(root)==before


def test_build_from_committed_bytes_and_exact_inventory(tmp_path,candidate_factory):
    source=candidate_factory(tmp_path/'source',prepared=False)
    (source/d.MANIFEST).unlink();(source/d.METADATA).unlink()
    def git(*args):
        return subprocess.run(['git',*args],cwd=source,check=True,capture_output=True,text=True).stdout.strip()
    git('init');git('add','.');git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','fixture')
    output=tmp_path/'artifact'
    identity=d.build_artifact(source,output)
    assert identity['source_revision']==git('rev-parse','HEAD')
    assert d.verify_artifact(output)==identity
    second=tmp_path/'artifact-again';d.build_artifact(source,second)
    assert snapshot(output)==snapshot(second)
    assert not (output/'.git').exists() and not (output/'.venv').exists()
    (source/'untracked').write_text('secret')
    with pytest.raises(MetadataError):d.build_artifact(source,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('path',['/','/opt/mayhome-center','relative'])
def test_build_output_protected(tmp_path,path):
    with pytest.raises(d.DeploymentError):d.external_output(tmp_path/'source',path)


def test_existing_upgrade_health_failure_restores_previous(plan_tree,monkeypatch):
    root,candidate,current,old,secret=plan_tree
    spec=importlib.util.spec_from_file_location('gr4_upgrade',ROOT/'packaging/upgrade.py')
    upgrade=importlib.util.module_from_spec(spec);spec.loader.exec_module(upgrade)
    monkeypatch.setattr(upgrade,'BASE',root/'releases');monkeypatch.setattr(upgrade,'CURRENT',current)
    monkeypatch.setattr(upgrade,'trusted',lambda p:None)
    monkeypatch.setattr(upgrade,'backup_idle',lambda:None)
    monkeypatch.setattr(upgrade,'service_active',lambda unit:True)
    monkeypatch.setattr(upgrade,'release_preflight',lambda dest:d.preflight(dest,str(current),root,prepared=True))
    calls=[]
    monkeypatch.setattr(upgrade,'checked',lambda argv,**kwargs:calls.append(argv))
    health=[]
    def verify(destination,states):
        health.append(destination)
        if destination==candidate:raise RuntimeError('fixture health failure')
    monkeypatch.setattr(upgrade,'verify_runtime',verify)
    with pytest.raises(RuntimeError,match='fixture health failure'):upgrade.activate(SHA)
    assert current.resolve()==old and health==[candidate,old]
    assert secret.read_text()=='TOKEN=SECRET_SENTINEL'
    assert (root/'data/current.db').read_text()=='CURRENT_DATA'
    assert all(call[0]=='systemctl' and all(unit.startswith('mayhome-center') for unit in call[2:]) for call in calls)
    monkeypatch.setattr(upgrade,'verify_runtime',lambda *a:None)
    (candidate/'ACTIVATION.json').unlink()  # Fixture-only retry with preserved rollback evidence tested separately.
    upgrade.activate(SHA);upgrade.rollback(SHA)
    assert current.resolve()==old and (root/'auth/current.db').read_text()=='CURRENT_DATA'


def test_isolated_development_factory(tmp_path,monkeypatch):
    monkeypatch.setenv('MHC_DEV_ROOT',str(tmp_path));monkeypatch.setenv('MHC_AUTH_TOKEN','fixture')
    monkeypatch.setenv('MHC_SESSION_KEY','fixture');monkeypatch.setenv('MHC_PASSKEY_ENABLED','1')
    app=dev.create_app()
    assert not app.config['PASSKEY_ENABLED']
    for name in ('STATUS_PATH','HISTORY_PATH','AUTH_DB'):assert str(tmp_path) in app.config[name]
    assert app.config['TRUSTED_HOSTS']==['localhost','127.0.0.1']
    source=(ROOT/'scripts/dev_server.py').read_text()
    assert '127.0.0.1:{args.port}' in source and 'os.environ.copy()' not in source


@pytest.mark.parametrize('value',['0.5.1+build-with-hyphens','0.5.1-alpha-1+build-2','0.5.1-0'])
def test_semver_build_hyphens_are_not_prerelease(value):
    from mayhome_center.version import validate_version
    assert validate_version(value)==value


def test_world_writable_source_rejected(plan_tree):
    (plan_tree[1]/'src/mayhome_center/app.py').chmod(0o666)
    assert report(plan_tree)['blockers']==['ARTIFACT_PERMISSIONS_UNSAFE']


def test_persistent_roots_allow_service_owner_but_protect_ancestors(tmp_path):
    import os
    import stat
    persistent=tmp_path/'auth'
    persistent.mkdir(mode=0o700)
    info=persistent.stat()
    assert d.ownership_allowed(persistent,info,{persistent},os.getuid())
    root_owned=type('Stat',(),{'st_mode':info.st_mode,'st_uid':0})()
    assert d.ownership_allowed(persistent,root_owned,{persistent},os.getuid())
    assert not d.ownership_allowed(persistent,info,{persistent},os.getuid()+1)
    # Parent ownership remains a separate root-only contract.
    assert not d.ownership_allowed(persistent.parent,persistent.parent.stat(),{persistent},os.getuid())
    world_writable=type('Stat',(),{'st_mode':info.st_mode|stat.S_IWGRP,'st_uid':info.st_uid})()
    assert not d.ownership_allowed(persistent,world_writable,{persistent},os.getuid())



def test_previous_release_can_have_different_version(plan_tree):
    root,candidate,current,old,secret=plan_tree
    version_path=old/'src/mayhome_center/version.py'
    version_path.write_text(version_path.read_text().replace(f'"{application_version()}"','"0.5.1"'))
    metadata=json.loads((old/d.METADATA).read_text());metadata['version']='0.5.1'
    (old/d.METADATA).write_bytes(d.encoded(metadata))
    manifest=json.loads((old/d.MANIFEST).read_text());manifest['release']=metadata
    for name in ('src/mayhome_center/version.py',d.METADATA):
        manifest['files'][name]=d.digest((old/name).read_bytes())
    (old/d.MANIFEST).write_bytes(d.encoded(manifest))
    ready=json.loads((old/'READY.json').read_text());ready.update(installed_version='0.5.1',manifest_sha256=d.digest((old/d.MANIFEST).read_bytes()))
    (old/'READY.json').write_text(json.dumps(ready))
    result=report(plan_tree)
    assert result['checks_passed'] and result['rollback_ready']
    assert result['version_transition']==['0.5.1',application_version()]
    # Runtime continues to reject identity from a different application version.
    from mayhome_center.release import load_metadata
    with pytest.raises(MetadataError,match='VERSION_MISMATCH'):
        load_metadata(old/d.METADATA,required=True)
    # A disagreement between an artifact's own source and metadata still fails.
    version_path.write_text(version_path.read_text().replace('"0.5.1"','"0.5.0"'))
    manifest['files']['src/mayhome_center/version.py']=d.digest(version_path.read_bytes())
    (old/d.MANIFEST).write_bytes(d.encoded(manifest))
    with pytest.raises(d.DeploymentError,match='VERSION_MISMATCH'):
        d.verify_artifact(old,prepared=True)
