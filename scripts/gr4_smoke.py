"""Isolated loopback Gunicorn smoke of a verified GR4 source artifact; no services."""
import argparse
from datetime import datetime, timezone
import http.cookiejar
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from mayhome_center.deployment import verify_artifact


def smoke(artifact):
    if os.geteuid()==0:raise RuntimeError('Smoke must run unprivileged')
    artifact=Path(artifact).resolve(strict=True)
    identity=verify_artifact(artifact)
    with tempfile.TemporaryDirectory(prefix='mhc-gr4-smoke-') as directory:
        root=Path(directory)
        (root/'status.json').write_text(json.dumps({'schema_version':1,
            'generated_at':datetime.now(timezone.utc).isoformat(),
            'data':{'snapshots':[],'backup':{},'post_boot':{}},'errors':[]}))
        token=secrets.token_urlsafe(32)
        env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONPATH':str(artifact/'src'),
            'PYTHONDONTWRITEBYTECODE':'1','MHC_DEV_ROOT':str(root),
            'MHC_AUTH_TOKEN':token,'MHC_SESSION_KEY':secrets.token_hex(32)}
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen()
            port=listener.getsockname()[1]
            command=[str(ROOT/'.venv/bin/gunicorn'),'--bind',f'fd://{listener.fileno()}',
                '--workers','1','--threads','2','--forwarded-allow-ips=',
                '--error-logfile',str(root/'gunicorn.log'),'mayhome_center.dev:create_app()']
            process=subprocess.Popen(command,cwd=root,env=env,pass_fds=(listener.fileno(),),
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),
                    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
                origin=f'http://127.0.0.1:{port}'
                def request(path,data=None,headers=None):
                    try:
                        with opener.open(urllib.request.Request(origin+path,data=data,headers=headers or {}),timeout=3) as response:
                            return response.status,response.read().decode(),response.headers
                    except urllib.error.HTTPError as error:
                        return error.code,error.read().decode(),error.headers
                for attempt in range(50):
                    if process.poll() is not None:raise RuntimeError('Temporary Gunicorn failed startup')
                    try:
                        if request('/healthz')[0]==200:break
                    except (OSError,TimeoutError):pass
                    time.sleep(.1)
                else:raise RuntimeError('Temporary Gunicorn startup timed out')
                assert json.loads(request('/healthz')[1])=={'alive':True}
                assert request('/readyz',headers={'Cf-Access-Jwt-Assertion':'forged','X-Forwarded-User':'owner'})[0]==401
                status,page,_=request('/login');assert status==200
                csrf=re.search(r'name="csrf" value="([^"]+)"',page).group(1)
                assert request('/login',urllib.parse.urlencode({'token':token}).encode())[0]==401
                assert request('/login',urllib.parse.urlencode({'csrf':csrf,'token':token}).encode())[0]==200
                for path in ('/','/about','/backups','/logs','/admin','/adguard'):
                    status,page,headers=request(path);assert status==200
                    assert headers['Cache-Control']=='no-store'
                    if path=='/about':assert 'MHC '+identity['version'] in page
                status,body,_=request('/readyz');ready=json.loads(body)
                assert status==200 and ready['ready'] and ready['release']['source_revision']==identity['source_revision']
                assert ready['release']['version']==identity['version']
                assert request('/api/v1/host/post-boot')[0]==200
                assert request('/api/v1/adguard')[0]==200
                assert json.loads(request('/api/v1/capabilities')[1])['data']['run_backup'] is False
                csrf=re.search(r'data-csrf="([^"]+)"',request('/admin')[1]).group(1)
                assert request('/auth/logout',b'{}',{'Origin':'https://mayhome.cuong.win',
                    'X-CSRF-Token':csrf,'Content-Type':'application/json'})[0]==200
                assert request('/readyz')[0]==401
            finally:
                process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
            log=(root/'gunicorn.log').read_text()
            assert 'Traceback' not in log and 'ERROR' not in log
        assert verify_artifact(artifact)==identity
        return {'result':'PASS','uid':os.geteuid(),'binding':'127.0.0.1 ephemeral port',
                'release':identity,'checks':['startup','health','login CSRF','authenticated pages',
                'release identity','synthetic connector data','spoofed headers denied','logout','temporary process cleanup']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact',required=True,type=Path)
    args=parser.parse_args()
    print(json.dumps(smoke(args.artifact),sort_keys=True,indent=2))
