import ast
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
import pytest
from mayhome_center import create_app, collector
from mayhome_center import version

ROOT = Path(__file__).resolve().parents[1]


def test_authority_and_packaging():
    assert version.application_version() == '0.7.0'
    project = tomllib.loads((ROOT/'pyproject.toml').read_text())
    assert 'version' not in project['project']
    assert project['tool']['setuptools']['dynamic']['version']['attr'] == 'mayhome_center.version.__version__'


@pytest.mark.parametrize('value', ['0.5', '01.5.1', '0.5.1-01', '', None, '0.5.1\n'])
def test_malformed_version_rejected(value):
    with pytest.raises(ValueError, match='Invalid application semantic version'):
        version.validate_version(value)


def test_runtime_consumers_and_ui(tmp_path, monkeypatch):
    path = tmp_path/'status.json'
    path.write_text(json.dumps({'schema_version':1,'generated_at':'2000-01-01T00:00:00+00:00','data':{},'errors':[]}))
    app=create_app({'SECRET_KEY':'test','AUTH_TOKEN':'test','PASSKEY_ENABLED':False,
        'STATUS_PATH':str(path),'HISTORY_PATH':str(tmp_path/'history'),'AUTH_DB':str(tmp_path/'auth')})
    client=app.test_client()
    assert client.get('/healthz').json == {'alive':True}
    assert client.get('/readyz').status_code == 401
    with client.session_transaction() as session:session['authenticated']=True
    assert f'MHC {version.application_version()}' in client.get('/about').text
    monkeypatch.setattr(collector,'run',lambda *a,**k: (_ for _ in ()).throw(FileNotFoundError()))
    assert collector.collect()['collector_version'] == version.application_version()


def test_no_git_and_explicit_invalid_source(tmp_path, monkeypatch):
    shutil.copyfile(ROOT/'src/mayhome_center/version.py',tmp_path/'version.py')
    result=subprocess.run([sys.executable,'-I','-c',
        "import runpy; m=runpy.run_path('version.py'); print(m['application_version']())"],
        cwd=tmp_path,check=True,capture_output=True,text=True)
    assert result.stdout.strip() == version.application_version()
    monkeypatch.setattr(version,'__version__','SECRET_INVALID')
    with pytest.raises(ValueError) as error:version.application_version()
    assert 'SECRET' not in str(error.value)
    (tmp_path/'version.py').unlink()
    with pytest.raises(FileNotFoundError): (tmp_path/'version.py').read_text()


def test_review_label_uses_authority():
    tree=ast.parse((ROOT/'scripts/build_review_bundle.py').read_text())
    assert any(isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='application_version' for node in ast.walk(tree))
    assert '0.5.0' not in (ROOT/'scripts/build_review_bundle.py').read_text()
