import io
import json
import urllib.error
from datetime import timedelta
import pytest
from mayhome_center import adguard, collector, create_app
from mayhome_center.domain import utcnow


def stats(**changes):
    return dict(num_dns_queries=100,num_blocked_filtering=25,avg_processing_time=.012,
                time_units='hours',dns_queries=[0,100],blocked_filtering=[0,25],
                top_upstreams_responses=[{'https://user:SECRET@dns.test':80}],
                top_upstreams_avg_time=[{'https://user:SECRET@dns.test':.01}],**changes)


def test_stats_history_and_upstream_privacy():
    data=adguard.statistics(stats())
    assert data['blocking_rate']==25
    assert data['average_processing_ms']==12
    assert data['history']==[{'queries':0,'blocked':0},{'queries':100,'blocked':25}]
    assert data['upstream']['items']==[{'label':'Upstream 1','responses':80,'average_ms':10}]
    assert data['upstream']['status']=='UNKNOWN'
    assert 'SECRET' not in json.dumps(data)
    raw=stats();raw.update(num_dns_queries=0,num_blocked_filtering=0)
    assert adguard.statistics(raw)['blocking_rate'] is None


@pytest.mark.parametrize('changes',[
    {'num_dns_queries':True},{'num_blocked_filtering':101},{'num_dns_queries':-1},
    {'num_dns_queries':1.5},{'avg_processing_time':float('nan')},
    {'blocked_filtering':[0,101]},{'top_upstreams_responses':['SECRET']},
])
def test_invalid_statistics(changes):
    raw=stats();raw.update(changes)
    with pytest.raises(ValueError):adguard.statistics(raw)


def test_http_fixed_get_bounded_no_redirect_or_proxy(monkeypatch):
    calls=[]
    class Response(io.BytesIO):
        pass
    class Opener:
        def open(self,request,timeout):
            calls.append((request,timeout))
            return Response(b'{"running":true,"SECRET":"private"}')
    def opener(*handlers):
        assert any(isinstance(h,adguard.NoRedirect) for h in handlers)
        assert next(h for h in handlers if isinstance(h,adguard.urllib.request.ProxyHandler)).proxies=={}
        return Opener()
    monkeypatch.setattr(adguard.urllib.request,'build_opener',opener)
    monkeypatch.setenv('MHC_ADGUARD_USERNAME','owner');monkeypatch.setenv('MHC_ADGUARD_PASSWORD','SECRET')
    assert adguard.fetch('status')['running'] is True
    request,timeout=calls[0]
    assert request.full_url=='http://192.168.1.11:3000/control/status'
    assert request.method=='GET' and timeout==2
    assert 'SECRET' not in request.full_url
    assert adguard.NoRedirect().redirect_request(None,None,302,'',{},'http://evil') is None
    with pytest.raises(ValueError):adguard.fetch('protection')
    monkeypatch.setattr(Opener,'open',lambda *a,**k:Response(b'x'*(adguard.LIMIT+1)))
    with pytest.raises(ValueError):adguard.fetch('stats')


@pytest.mark.parametrize('code',[401,403,302,500])
def test_http_errors_redacted(monkeypatch,code):
    class Opener:
        def open(self,*a,**k):
            raise urllib.error.HTTPError('SECRET',code,'SECRET',{},None)
    monkeypatch.setattr(adguard.urllib.request,'build_opener',lambda *a:Opener())
    with pytest.raises(ValueError) as error:adguard.fetch('status')
    assert 'SECRET' not in str(error.value)
    assert str(error.value)==('AUTH_REQUIRED' if code in (401,403) else 'HTTP_UNAVAILABLE')


def run(argv,**limits):
    assert limits['timeout']==3
    assert not any('docker' in arg for arg in argv)
    if argv[0].endswith('dig'):
        assert '@192.168.1.11' in argv
        return ';; status: NOERROR, id: 1\n;; ANSWER: 1\nexample.com. 60 IN A 93.184.215.14\n;; Query time: 8 msec'
    return 'LoadState=loaded\nActiveState=active\nResult=success'


def test_independent_probes_auth_failure(monkeypatch):
    calls=[]
    def fetch(endpoint):
        calls.append(endpoint)
        raise ValueError('AUTH_REQUIRED')
    monkeypatch.setattr(adguard,'fetch',fetch)
    result=adguard.collect(run,True)
    assert calls==['status']
    assert result['dns']['status']=='HEALTHY' and result['dns']['latency_ms']==8
    assert result['guard']['status']=='HEALTHY'
    assert result['stats']['code']=='ADGUARD_AUTH_REQUIRED'
    assert result['status']=='UNKNOWN'


def test_complete_collection_and_partial_failures(monkeypatch):
    def fetch(endpoint):
        return {'status':{'running':True,'protection_enabled':False},'stats':stats(),
                'tls/status':{'enabled':True,'not_after':(utcnow()+timedelta(days=30)).isoformat(),'private_key':'SECRET'}}[endpoint]
    monkeypatch.setattr(adguard,'fetch',fetch)
    result=adguard.collect(run,True)
    assert result['status']=='HEALTHY'
    assert result['service']['protection_enabled'] is False
    assert result['certificate']['status']=='HEALTHY'
    assert 'SECRET' not in json.dumps(result)
    def broken(endpoint):
        if endpoint=='stats':return {'num_dns_queries':'SECRET'}
        return fetch(endpoint)
    monkeypatch.setattr(adguard,'fetch',broken)
    result=adguard.collect(run,True)
    assert result['status']=='UNKNOWN'
    assert result['dns']['status']==result['service']['status']=='HEALTHY'


@pytest.mark.parametrize('text,expected',[
    (';; status: SERVFAIL, id: 1\n;; ANSWER: 0','CRITICAL'),
    (';; status: NXDOMAIN, id: 1\n;; ANSWER: 0','CRITICAL'),
    (';; status: NOERROR, id: 1\n;; ANSWER: 1\nexample.com. 60 IN A 0.0.0.0','CRITICAL'),
])
def test_dns_failure_not_healthy(text,expected):
    assert adguard.dns_probe(lambda *a,**k:text)['status']==expected


def test_guard_failure_not_hidden_by_running_timer():
    def failed(argv,**limits):
        return 'LoadState=loaded\nActiveState=failed\nResult=exit-code' if '.service' in ' '.join(argv) else 'LoadState=loaded\nActiveState=active'
    assert adguard.guard_probe(failed)['status']=='CRITICAL'


def test_disabled_and_all_unavailable(monkeypatch):
    def forbidden(*a,**k):raise AssertionError('disabled probe')
    monkeypatch.setattr(adguard,'fetch',forbidden)
    assert adguard.collect(forbidden,False)['code']=='ADGUARD_NOT_CONFIGURED'
    def unavailable(*a,**k):raise OSError('SECRET')
    monkeypatch.setattr(adguard,'fetch',unavailable)
    assert adguard.collect(unavailable,True)['status']=='UNKNOWN'
    monkeypatch.setenv('MHC_ADGUARD_MONITOR','1')
    monkeypatch.setattr(collector,'run',unavailable)
    data=collector.collect()
    assert data['data']['adguard']['status']=='UNKNOWN'
    assert 'backup' in data['data'] and 'hardware' in data['data'] and 'post_boot' in data['data']
    assert 'SECRET' not in json.dumps(data)


def test_authenticated_page_api_stale_and_legacy(tmp_path,monkeypatch):
    path=tmp_path/'status.json'
    monkeypatch.setattr(adguard,'fetch',lambda endpoint:stats() if endpoint=='stats' else {'running':True,'protection_enabled':True} if endpoint=='status' else {'enabled':False})
    payload={'schema_version':1,'generated_at':utcnow().isoformat(),'errors':[],
             'data':{'adguard':adguard.collect(run,True)}}
    path.write_text(json.dumps(payload))
    client=create_app({'TESTING':True,'SECRET_KEY':'test','AUTH_TOKEN':'test','STATUS_PATH':str(path)}).test_client()
    assert client.get('/api/v1/adguard').status_code==401
    assert client.post('/api/v1/adguard').status_code==405
    with client.session_transaction() as session:session['authenticated']=True
    assert client.get('/adguard').status_code==200
    assert 'Startup Guard' in client.get('/adguard').text
    assert client.get('/api/v1/adguard').json['data']['dns']['status']=='HEALTHY'
    payload['generated_at']=(utcnow()-timedelta(seconds=100)).isoformat();path.write_text(json.dumps(payload))
    result=client.get('/api/v1/adguard').json
    assert result['data']['dns']['status']=='STALE'
    assert result['data']['dns']['latency_ms']==8  # Historical value, explicitly stale.
    assert 'STALE' in client.get('/adguard').text
    payload['data']={};path.write_text(json.dumps(payload))
    assert client.get('/adguard').status_code==200
    payload['data']={'adguard':[]};path.write_text(json.dumps(payload))
    assert client.get('/adguard').status_code==200
    path.unlink()
    assert client.get('/adguard').status_code==200
    assert client.get('/api/v1/adguard').status_code==503


@pytest.mark.parametrize('expiry',[None,123,[],{},'invalid','2026-01-01T00:00:00'])
def test_invalid_certificate_is_independently_unavailable(monkeypatch,expiry):
    monkeypatch.setattr(adguard,'fetch',lambda endpoint: {'running':True,'protection_enabled':True} if endpoint=='status' else stats() if endpoint=='stats' else {'enabled':True,'not_after':expiry})
    data=adguard.collect(run,True)
    assert data['certificate']['status']=='UNKNOWN'
    assert data['certificate']['code']=='ADGUARD_TLS_UNAVAILABLE'
    assert data['dns']['status']==data['stats']['status']=='HEALTHY'


def test_expired_certificate_and_oversize_number():
    assert adguard.certificate({'enabled':True,'not_after':'2020-01-01T00:00:00Z'})['status']=='CRITICAL'
    with pytest.raises(ValueError):adguard.number(10**400)
