"""Validated non-sensitive build identity. Runtime never invokes Git or writes files."""
from datetime import datetime
import json
from pathlib import Path
import re
from .version import application_version, validate_version

FIELDS = {'schema_version', 'application', 'version', 'source_revision',
          'source_provenance', 'built_at', 'build_id', 'source_state', 'channel'}
SHA = re.compile(r'[0-9a-f]{40}')
DEFAULT_METADATA = Path(__file__).with_name('release.json')


class MetadataError(ValueError):
    pass


def validate_metadata(value, require_current_version=True):
    def reject():
        raise MetadataError('RELEASE_METADATA_INVALID')
    if not isinstance(value, dict) or set(value) != FIELDS:
        reject()
    if type(value['schema_version']) is not int or value['schema_version'] != 1:
        reject()
    if value['application'] != 'MAYHOME CENTER' or value['channel'] != 'development':
        reject()
    try:
        validate_version(value['version'])
    except ValueError:
        reject()
    if require_current_version and value['version'] != application_version():
        raise MetadataError('RELEASE_VERSION_MISMATCH')
    stamp = value['built_at']
    if stamp is not None:
        if not isinstance(stamp, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', stamp):
            reject()
        try:
            datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ')
        except ValueError:
            reject()
    revision = value['source_revision']
    if revision is None:
        if (value['source_provenance'], value['source_state'], value['build_id'], stamp) != ('unavailable', 'unknown', None, None):
            reject()
    elif (not isinstance(revision, str) or not SHA.fullmatch(revision)
          or value['source_provenance'] != 'git-verified-build'
          or value['source_state'] != 'clean'
          or value['build_id'] != 'development-' + revision):
        reject()
    return dict(value)


def unavailable_metadata():
    return {'schema_version':1, 'application':'MAYHOME CENTER',
            'version':application_version(), 'source_revision':None,
            'source_provenance':'unavailable', 'built_at':None, 'build_id':None,
            'source_state':'unknown', 'channel':'development'}


def load_metadata(path=DEFAULT_METADATA, required=False, require_current_version=True):
    path = Path(path)
    try:
        if path.is_symlink() or path.stat().st_size > 16384:
            raise MetadataError('RELEASE_METADATA_INVALID')
        # Reject duplicate keys rather than silently accepting contradictory identity.
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise MetadataError('RELEASE_METADATA_INVALID')
                result[key] = value
            return result
        return validate_metadata(json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique),
                                 require_current_version=require_current_version)
    except FileNotFoundError:
        if required:
            raise MetadataError('RELEASE_METADATA_MISSING') from None
        return unavailable_metadata()
    except (OSError, UnicodeError, ValueError) as error:
        if isinstance(error, MetadataError):
            raise
        raise MetadataError('RELEASE_METADATA_INVALID') from None


def public_identity(metadata):
    result = validate_metadata(metadata)
    result['short_revision'] = result['source_revision'][:12] if result['source_revision'] else None
    return result


def build_metadata(source, built_at=None):
    """Build-time only: insist on a clean, exact checkout; no inferred publication."""
    import subprocess
    source = Path(source).resolve()
    def git(*args):
        try:
            return subprocess.run(['git', *args], cwd=source, check=True,
                                  capture_output=True, text=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            raise MetadataError('SOURCE_IDENTITY_UNAVAILABLE') from None
    if Path(git('rev-parse', '--show-toplevel')).resolve() != source:
        raise MetadataError('SOURCE_ROOT_MISMATCH')
    if git('status', '--porcelain=v1', '--untracked-files=all'):
        raise MetadataError('SOURCE_NOT_CLEAN')
    revision = git('rev-parse', '--verify', 'HEAD^{commit}')
    # Disallow using this generator to assign its version to a different source.
    import ast
    try:
        tree = ast.parse(git('show', 'HEAD:src/mayhome_center/version.py'))
        versions = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == '__version__' for t in n.targets)]
        if versions != [application_version()]:
            raise ValueError()
    except (ValueError, SyntaxError):
        raise MetadataError('SOURCE_VERSION_MISMATCH') from None
    return validate_metadata({**unavailable_metadata(), 'source_revision':revision,
        'source_provenance':'git-verified-build', 'source_state':'clean',
        'build_id':'development-'+revision, 'built_at':built_at})


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Generate development build identity outside the source checkout.')
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--built-at', help='Explicit UTC YYYY-MM-DDTHH:MM:SSZ; omitted means unknown')
    args = parser.parse_args()
    try:
        source = args.source.resolve()
        output = args.output.resolve()
        if output == source or source in output.parents or args.output.is_symlink():
            raise MetadataError('OUTPUT_MUST_BE_OUTSIDE_SOURCE')
        metadata = build_metadata(source, args.built_at)
        with output.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(metadata, sort_keys=True, indent=2)+'\n')
        print(json.dumps(public_identity(metadata), sort_keys=True))
        return 0
    except (OSError, MetadataError):
        print('RELEASE_METADATA_GENERATION_BLOCKED')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
