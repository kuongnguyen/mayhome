"""Release artifacts and read-only deployment plans for the existing MHC layout.

SHA-256 detects byte changes, not authenticity. No service operations in this module.
"""
import argparse
import ast
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tarfile
import tomllib
from .release import MetadataError, build_metadata, load_metadata, validate_metadata
from .version import application_version

MANIFEST = 'ARTIFACT-MANIFEST.json'
METADATA = 'src/mayhome_center/release.json'
REQUIRED = {'pyproject.toml','requirements.lock',METADATA,
    'src/mayhome_center/__init__.py','src/mayhome_center/app.py',
    'src/mayhome_center/version.py','src/mayhome_center/release.py',
    'src/mayhome_center/collector.py','src/mayhome_center/templates/dashboard.html',
    'src/mayhome_center/templates/login.html','src/mayhome_center/static/app.css',
    'src/mayhome_center/static/app.js'}
SERVICES = ['mayhome-center.service','mayhome-center-collector.timer','mayhome-center-collector.service']


class DeploymentError(RuntimeError):
    pass


def fail(code):
    raise DeploymentError(code)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2)+'\n').encode()


def safe_path(value):
    if not isinstance(value,str) or '\\' in value or '\x00' in value:
        fail('ARTIFACT_PATH_INVALID')
    path=PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(p in ('..','.') for p in value.split('/')) or path.as_posix()!=value:
        fail('ARTIFACT_PATH_INVALID')
    return path


def selected(name):
    path=safe_path(name)
    if name in ('pyproject.toml','requirements.lock'):
        return True
    return (path.parts[:2]==('src','mayhome_center') and path.suffix in {'.py','.html','.css','.js'}
        and not any(p.startswith('.') or p=='__pycache__' or p.endswith('.egg-info') for p in path.parts))


def no_symlink(path):
    path=Path(path)
    for item in (path,*path.parents):
        if item.is_symlink():
            fail('SYMLINK_PATH_REJECTED')


def external_output(source,output):
    source=Path(source).resolve()
    raw=Path(output)
    if not raw.is_absolute() or '..' in raw.parts:
        fail('OUTPUT_PATH_INVALID')
    no_symlink(raw)
    output=raw.resolve()
    if source==output or source in output.parents or output in source.parents:
        fail('SOURCE_OUTPUT_OVERLAP')
    # Builds are development operations only: never create production paths.
    allowed=Path('/tmp')
    if allowed not in output.parents:
        fail('BUILD_OUTPUT_MUST_BE_UNDER_TMP')
    return output


def build_artifact(source,output,built_at=None):
    source=Path(source).resolve()
    output=external_output(source,output)
    metadata=build_metadata(source,built_at)
    try:
        archive=subprocess.run(['git','archive','--format=tar',metadata['source_revision']],
            cwd=source,check=True,capture_output=True).stdout
    except (OSError,subprocess.SubprocessError):
        fail('SOURCE_ARCHIVE_FAILED')
    contents={}
    with tarfile.open(fileobj=io.BytesIO(archive),mode='r:') as bundle:
        for member in bundle.getmembers():
            name=member.name.rstrip('/')
            if not name or not selected(name):
                continue
            if member.isdir():
                continue
            if not member.isfile():
                fail('SOURCE_SYMLINK_OR_SPECIAL_FILE')
            contents[name]=bundle.extractfile(member).read()
    contents[METADATA]=encoded(metadata)
    if not REQUIRED <= set(contents):
        fail('ARTIFACT_INCOMPLETE')
    manifest={'schema_version':1,'release':metadata,
              'files':{name:digest(body) for name,body in sorted(contents.items())}}
    # Validate inputs before creating even a temporary output directory.
    validate_dependencies(contents['pyproject.toml'],contents['requirements.lock'])
    output.mkdir(mode=0o755)
    for name,body in contents.items():
        path=output/name;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(body);path.chmod(0o644)
        for parent in path.relative_to(output).parents:
            (output/parent).chmod(0o755)
    (output/MANIFEST).write_bytes(encoded(manifest))
    (output/MANIFEST).chmod(0o644)
    verify_artifact(output)
    return metadata


def json_file(path):
    try:
        no_symlink(path)
        if path.stat().st_size>2_000_000:
            fail('JSON_TOO_LARGE')
        def unique(pairs):
            result={}
            for key,value in pairs:
                if key in result:fail('DUPLICATE_JSON_KEY')
                result[key]=value
            return result
        return json.loads(path.read_text(encoding='utf-8'),object_pairs_hook=unique)
    except (OSError,UnicodeError,json.JSONDecodeError):
        fail('MANIFEST_UNREADABLE')


def validate_dependencies(project_body,lock_body):
    import re
    try:
        project=tomllib.loads(project_body.decode())
        if project['project']['requires-python']!='>=3.12':
            fail('PYTHON_COMPATIBILITY_UNKNOWN')
        if project['tool']['setuptools']['dynamic']['version']['attr']!='mayhome_center.version.__version__' or 'version' in project['project']:
            fail('VERSION_AUTHORITY_MISMATCH')
        pins={}
        for line in lock_body.decode().splitlines():
            if not line.strip() or line.startswith('#'):continue
            if not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line):
                fail('LOCK_INVALID')
            name,value=line.split('==');name=name.lower().replace('_','-').replace('.','-')
            if name in pins:fail('LOCK_DUPLICATE')
            pins[name]=value
        for requirement in project['project']['dependencies']:
            name,value=requirement.split('==')
            if pins.get(name.lower().replace('_','-').replace('.','-'))!=value:
                fail('DEPENDENCY_LOCK_MISMATCH')
    except (ValueError,KeyError,TypeError,UnicodeError):
        fail('DEPENDENCY_MANIFEST_INVALID')


def verify_artifact(root,prepared=False):
    root=Path(root)
    no_symlink(root)
    if not root.is_dir():fail('ARTIFACT_MISSING')
    if root.stat().st_mode&0o022:fail('ARTIFACT_PERMISSIONS_UNSAFE')
    manifest=json_file(root/MANIFEST)
    if not isinstance(manifest,dict) or set(manifest)!={'schema_version','release','files'} or type(manifest['schema_version']) is not int or manifest['schema_version']!=1:
        fail('ARTIFACT_SCHEMA_INVALID')
    # Artifacts include rollback releases; their own version.py is checked below.
    try:metadata=validate_metadata(manifest['release'], require_current_version=False)
    except MetadataError:fail('ARTIFACT_IDENTITY_INVALID')
    if metadata['source_revision'] is None:fail('ARTIFACT_SOURCE_UNKNOWN')
    files=manifest['files']
    if not isinstance(files,dict) or not REQUIRED<=set(files):fail('ARTIFACT_INCOMPLETE')
    import re
    for name,checksum in files.items():
        safe_path(name)
        if (name!=METADATA and not selected(name)) or not isinstance(checksum,str) or not re.fullmatch('[0-9a-f]{64}',checksum):
            fail('ARTIFACT_INVENTORY_INVALID')
    actual=set()
    for directory,dirs,names in os.walk(root,followlinks=False):
        relative=Path(directory).relative_to(root)
        for name in list(dirs):
            path=Path(directory)/name
            if path.is_symlink():fail('ARTIFACT_SYMLINK')
            if path.stat().st_mode&0o022:fail('ARTIFACT_PERMISSIONS_UNSAFE')
            # Prepared environments are separately validated; not source artifacts.
            if prepared and (path==root/'.venv' or path==root/'build' or (path.parent==root/'src' and name.endswith('.egg-info'))):
                dirs.remove(name)
            elif name=='__pycache__' and prepared:
                dirs.remove(name)
        for name in names:
            path=Path(directory)/name
            if path.is_symlink() or not path.is_file():fail('ARTIFACT_SPECIAL_FILE')
            if path.stat().st_mode&0o022:fail('ARTIFACT_PERMISSIONS_UNSAFE')
            item=(relative/name).as_posix()
            if item==MANIFEST or (prepared and item in {'READY.json','ACTIVATION.json'}):continue
            actual.add(item)
    if actual!=set(files):fail('ARTIFACT_INVENTORY_MISMATCH')
    for name,checksum in files.items():
        if digest((root/name).read_bytes())!=checksum:fail('ARTIFACT_CHECKSUM_MISMATCH')
    try:
        if load_metadata(root/METADATA,required=True,require_current_version=False)!=metadata:fail('ARTIFACT_METADATA_MISMATCH')
        tree=ast.parse((root/'src/mayhome_center/version.py').read_text())
        versions=[ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
            and any(isinstance(t,ast.Name) and t.id=='__version__' for t in n.targets)]
        if versions!=[metadata['version']]:fail('ARTIFACT_VERSION_MISMATCH')
    except (MetadataError,SyntaxError,ValueError):fail('ARTIFACT_VERSION_INVALID')
    validate_dependencies((root/'pyproject.toml').read_bytes(),(root/'requirements.lock').read_bytes())
    return metadata


def prepared_record(root):
    metadata=verify_artifact(root,prepared=True)
    record=json_file(Path(root)/'READY.json')
    if not isinstance(record,dict) or record.get('sha')!=metadata['source_revision'] or record.get('manifest_sha256')!=digest((Path(root)/MANIFEST).read_bytes()) or record.get('lock_sha256')!=digest((Path(root)/'requirements.lock').read_bytes()) or record.get('pip_check')!='pass' or record.get('installed_version')!=metadata['version'] or record.get('python_compatible') is not True:
        fail('PREPARATION_EVIDENCE_INVALID')
    python=Path(root)/'.venv/bin/python'
    if not python.is_file() or not os.access(python,os.X_OK):fail('PREPARED_PYTHON_MISSING')
    return metadata


def layout(target,fixture_root=None):
    raw=Path(target)
    if not str(target) or not raw.is_absolute() or '..' in raw.parts:fail('TARGET_PATH_INVALID')
    if fixture_root is None:
        current=Path('/opt/mayhome-center');base=Path('/opt/mayhome-center-releases')
        config=Path('/etc/mayhome-center.env')
        persistent=[Path('/var/lib/mayhome-center'),Path('/var/lib/mayhome-center-auth')]
    else:
        fixture=Path(fixture_root)
        if not fixture.is_absolute() or '..' in fixture.parts:fail('FIXTURE_PATH_INVALID')
        no_symlink(fixture)
        fixture=fixture.resolve(strict=True)
        if Path('/tmp') not in fixture.parents or fixture.stat().st_uid!=os.getuid():fail('FIXTURE_PATH_INVALID')
        current=fixture/'mayhome-center';base=fixture/'releases'
        config=fixture/'config/mayhome-center.env'
        persistent=[fixture/'data',fixture/'auth']
    if raw!=current:fail('TARGET_NOT_APPROVED')
    no_symlink(current.parent);no_symlink(base)
    previous=current.resolve(strict=True)
    if current.is_symlink():
        if previous.parent!=base and not (previous.parent==current.parent and previous.name.startswith('mayhome-center-preserved-')):
            fail('CURRENT_LINK_OUTSIDE_RELEASES')
        no_symlink(previous)
    else:
        no_symlink(current)
    return current,base,previous,config,persistent


def previous_identity(root):
    path=Path(root)/METADATA
    if not path.exists():
        if path.is_symlink():fail('ROLLBACK_METADATA_SYMLINK')
        return {'version':None,'source_revision':None,'source_provenance':'legacy-unverified'}
    if (Path(root)/MANIFEST).exists():
        return prepared_record(root)
    return load_metadata(path,required=True,require_current_version=False)


def ownership_allowed(path, info, persistent_paths, service_uid):
    """Root protects deployment paths; the MHC service may own its data roots."""
    if info.st_mode & 0o022:
        return False
    if Path(path) in persistent_paths:
        return info.st_uid in (0, service_uid)
    return info.st_uid == 0


def preflight(artifact,target,fixture_root=None,prepared=False):
    """A plan never means deployment authorization, including when checks pass."""
    report={'phase':'preflight','dry_run':True,'checks_passed':False,
        'deployment_allowed':False,'rollback_ready':False,'blockers':[],
        'release':None,'services_affected':SERVICES,
        'health_checks':['healthz','authenticated readyz and release identity','collector freshness','previous unit states'],
        'preserve':['host configuration and secrets','current persistent databases','previous release','unit files and drop-ins','all external backup and infrastructure paths']}
    try:
        metadata=prepared_record(artifact) if prepared else verify_artifact(artifact)
        report['release']=metadata
        current,base,previous,config,persistent=layout(target,fixture_root)
        source=Path(artifact).resolve(strict=True)
        if fixture_root is None and prepared and source.parent!=base:
            fail('PREPARED_LOCATION_UNAPPROVED')
        if prepared and source.parent==base:
            if source.name!=metadata['source_revision']:fail('STAGED_RELEASE_NAME_MISMATCH')
            boundaries=(current.resolve(),config,*persistent)
        else:
            boundaries=(current.resolve(),base,config,*persistent)
        for other in boundaries:
            if source==other or source in other.parents or other in source.parents:
                fail('SOURCE_DESTINATION_OVERLAP')
        if not previous.is_dir() or not (previous/'src/mayhome_center/app.py').is_file() or not (previous/'.venv/bin/python').is_file():
            fail('ROLLBACK_RELEASE_INCOMPLETE')
        prior_identity=previous_identity(previous)
        for path in (config,*persistent):
            no_symlink(path)
            info=path.stat()
            if info.st_mode&0o022:fail('PRESERVATION_PERMISSIONS_UNSAFE')
            if path==config and (not stat.S_ISREG(info.st_mode) or info.st_mode&0o077):
                fail('CONFIGURATION_PERMISSIONS_UNSAFE')
            if path!=config and not stat.S_ISDIR(info.st_mode):fail('PERSISTENT_PATH_INVALID')
        for path in (base,previous):
            if path.stat().st_mode&0o022:fail('TARGET_PERMISSIONS_UNSAFE')
        if fixture_root is None:
            import pwd
            service_uid=pwd.getpwnam('mayhome-center').pw_uid
            persistent_paths=set(persistent)
            for path in (source,base,previous,config,*persistent):
                for node in (path,*path.parents):
                    info=node.stat()
                    if not ownership_allowed(node,info,persistent_paths,service_uid):
                        fail('PRODUCTION_OWNERSHIP_UNSAFE')
            # Prepared code and its environment must remain unwritable by the web user.
            for tree in (source,previous):
                for directory,dirs,names in os.walk(tree,followlinks=False):
                    for name in [*dirs,*names]:
                        path=Path(directory)/name
                        for node in (path.resolve(strict=True),*path.resolve(strict=True).parents):
                            info=node.stat()
                            if info.st_uid!=0 or info.st_mode&0o022:fail('PRODUCTION_CODE_OWNERSHIP_UNSAFE')
        required=sum((Path(artifact)/name).stat().st_size for name in json_file(Path(artifact)/MANIFEST)['files'])*3+64*1024*1024
        if shutil.disk_usage(base).free<required:fail('INSUFFICIENT_STORAGE')
        report.update(rollback_ready=True,previous_release=prior_identity,
            version_transition=[prior_identity['version'] if prior_identity['source_revision'] else 'unknown',metadata['version']],
            files_to_install=sorted(json_file(Path(artifact)/MANIFEST)['files']),
            intended_source=str(Path(artifact).absolute()),intended_destination=str(current),
            prepared_environment_verified=prepared)
        # Dependency installation/check and fresh host safety evidence remain mandatory
        # before activation. Raw artifacts can pass artifact checks, not readiness.
        if not prepared:fail('DEPENDENCIES_NOT_PREPARED')
        report['checks_passed']=True
    except (OSError,MetadataError,DeploymentError) as error:
        report['blockers'].append(str(error) if isinstance(error,(MetadataError,DeploymentError)) else 'FILESYSTEM_PREREQUISITE_UNAVAILABLE')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['build','verify','preflight','plan'])
    parser.add_argument('--source',type=Path)
    parser.add_argument('--artifact',type=Path,required=True)
    parser.add_argument('--target',type=Path)
    parser.add_argument('--fixture-root',type=Path)
    parser.add_argument('--prepared',action='store_true')
    parser.add_argument('--built-at')
    args=parser.parse_args()
    try:
        if args.action=='build':
            if args.source is None:fail('SOURCE_REQUIRED')
            result={'phase':'build','release':build_artifact(args.source,args.artifact,args.built_at)}
        elif args.action=='verify':
            result={'phase':'verify','release':verify_artifact(args.artifact,args.prepared),'integrity':'pass','authenticity':'not-established'}
        else:
            if args.target is None:fail('EXPLICIT_TARGET_REQUIRED')
            result=preflight(args.artifact,args.target,args.fixture_root,args.prepared)
            if args.action=='plan':result['phase']='plan'
        print(json.dumps(result,sort_keys=True,indent=2))
        return 0 if result.get('checks_passed',True) else 2
    except (OSError,MetadataError,DeploymentError) as error:
        code=str(error) if isinstance(error,(MetadataError,DeploymentError)) else 'FILESYSTEM_OPERATION_FAILED'
        print(json.dumps({'phase':args.action,'status':'BLOCKED','code':code}))
        return 2


if __name__=='__main__':raise SystemExit(main())
