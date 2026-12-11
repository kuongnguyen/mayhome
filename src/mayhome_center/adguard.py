"""Bounded read-only probes for the observed MAYHOME AdGuard installation."""
import base64
from datetime import datetime
import json
import math
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from .domain import utcnow

ADDRESS = '192.168.1.11'
BASE = 'http://' + ADDRESS + ':3000/control/'
LIMIT = 262144
FAILURES = (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(endpoint):
    if endpoint not in ('status', 'stats', 'tls/status'):
        raise ValueError('endpoint not allowed')
    headers = {'Accept':'application/json'}
    user, password = os.environ.get('MHC_ADGUARD_USERNAME'), os.environ.get('MHC_ADGUARD_PASSWORD')
    if user and password:
        headers['Authorization'] = 'Basic ' + base64.b64encode((user + ':' + password).encode()).decode()
    request = urllib.request.Request(BASE + endpoint, headers=headers, method='GET')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=2) as response:
            raw = bytearray()
            deadline = time.monotonic() + 2
            while True:
                if time.monotonic() > deadline:
                    raise ValueError('response timeout')
                block = response.read1(min(8192, LIMIT + 1 - len(raw)))
                if not block:
                    break
                raw.extend(block)
                if len(raw) > LIMIT:
                    raise ValueError('response bound')
            if len(raw) > LIMIT:
                raise ValueError('response bound')
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError('response shape')
            return result
    except urllib.error.HTTPError as error:
        # Never publish response bodies, URLs, headers, or exception text.
        raise ValueError('AUTH_REQUIRED' if error.code in (401,403) else 'HTTP_UNAVAILABLE') from None


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int,float)) or not 0 <= value <= 1e15 or not math.isfinite(value):
        raise ValueError('invalid metric')
    return value


def count(value):
    value = number(value)
    if not isinstance(value, int):
        raise ValueError('invalid count')
    return value


def statistics(raw):
    queries, blocked = count(raw['num_dns_queries']), count(raw['num_blocked_filtering'])
    if blocked > queries:
        raise ValueError('inconsistent counts')
    result = {'status':'HEALTHY', 'code':'ADGUARD_STATS_AVAILABLE', 'queries':queries,
              'blocked':blocked, 'blocking_rate':round(blocked / queries * 100,2) if queries else None,
              'average_processing_ms':None, 'history':[], 'time_units':None,
              'upstream':{'status':'UNKNOWN','code':'UPSTREAM_STATS_UNAVAILABLE','items':[]}}
    if raw.get('avg_processing_time') is not None:
        result['average_processing_ms'] = round(number(raw['avg_processing_time']) * 1000,3)
    units = raw.get('time_units')
    q, b = raw.get('dns_queries'), raw.get('blocked_filtering')
    if units in ('hours','days') and isinstance(q,list) and isinstance(b,list) and len(q)==len(b) and len(q)<=744:
        history = [{'queries':count(x),'blocked':count(y)} for x,y in zip(q,b)]
        if any(row['blocked'] > row['queries'] for row in history):
            raise ValueError('inconsistent history')
        result.update(history=history,time_units=units)
    responses, times = raw.get('top_upstreams_responses'), raw.get('top_upstreams_avg_time')
    if isinstance(responses,list) and isinstance(times,list) and len(responses)<=100 and len(times)<=100:
        # Opaque labels avoid disclosing credentials embedded in upstream URLs.
        averages = {key:number(value) for row in times if isinstance(row,dict) for key,value in row.items()}
        items = []
        for row in responses:
            if not isinstance(row,dict) or len(row)!=1:
                raise ValueError('upstream shape')
            key, value = next(iter(row.items()))
            items.append({'label':'Upstream ' + str(len(items)+1),'responses':count(value),
                          'average_ms':round(averages[key]*1000,3) if key in averages else None})
        result['upstream'] = {'status':'UNKNOWN','code':'UPSTREAM_HISTORICAL_ONLY','items':items}
    return result


def dns_probe(run):
    raw = run(['/usr/bin/dig','@'+ADDRESS,'example.com','A','+time=2','+tries=1',
               '+noall','+comments','+answer','+stats'], timeout=3, max_bytes=8192)
    code = re.search(r'status: ([A-Z]+),',raw)
    answers = re.search(r'ANSWER: ([0-9]+)',raw)
    latency = re.search(r'Query time: ([0-9]+) msec',raw)
    if not code or not answers:
        raise ValueError('invalid DNS response')
    healthy = code[1]=='NOERROR' and int(answers[1])>0 and bool(re.search(r'^example\.com\.\s+\d+\s+IN\s+A\s+(?!0\.0\.0\.0)[0-9.]+$',raw,re.M))
    return {'status':'HEALTHY' if healthy else 'CRITICAL',
            'code':'DNS_RESOLVED' if healthy else 'DNS_RESOLUTION_FAILED',
            'latency_ms':int(latency[1]) if healthy and latency else None,
            'query':'example.com A', 'server':ADDRESS}


def guard_probe(run):
    service = run(['/usr/bin/systemctl','show','adguard-startup-guard.service',
                   '--property=LoadState,ActiveState,SubState,Result'], timeout=3, max_bytes=4096)
    timer = run(['/usr/bin/systemctl','show','adguard-startup-guard.timer',
                 '--property=LoadState,ActiveState'], timeout=3, max_bytes=4096)
    props = dict(line.split('=',1) for line in service.splitlines() if '=' in line)
    schedule = dict(line.split('=',1) for line in timer.splitlines() if '=' in line)
    loaded = props.get('LoadState')=='loaded' and schedule.get('LoadState')=='loaded'
    active = props.get('ActiveState')
    result = props.get('Result')
    timer_active = schedule.get('ActiveState')=='active'
    status = 'UNKNOWN'
    if loaded and (active=='failed' or result in ('exit-code','timeout','signal','core-dump','resources')):
        status = 'CRITICAL'
    elif loaded and active=='activating':
        status = 'RUNNING'
    elif loaded and active in ('active','inactive') and result=='success' and timer_active:
        status = 'HEALTHY'
    elif loaded and not timer_active:
        status = 'WARNING'
    return {'status':status,'code':'STARTUP_GUARD_SYSTEMD_RESULT',
            'active_state':active if active in ('active','inactive','failed','activating','deactivating') else 'unknown',
            'result':result if result in ('success','exit-code','timeout','signal','core-dump','resources') else 'unknown',
            'timer_active':timer_active if schedule.get('LoadState')=='loaded' else None,
            'scope':'systemd_last_execution_only'}


def certificate(raw):
    enabled = raw.get('enabled')
    if not isinstance(enabled,bool):
        raise ValueError('TLS shape')
    if not enabled:
        return {'status':'UNKNOWN','code':'ADGUARD_TLS_DISABLED','expires_at':None}
    expiry_text = raw.get('not_after')
    if not isinstance(expiry_text,str):
        raise ValueError('TLS expiry unavailable')
    expiry = datetime.fromisoformat(expiry_text.replace('Z','+00:00'))
    if expiry.tzinfo is None:
        raise ValueError('TLS timezone')
    days = (expiry-utcnow()).total_seconds()/86400
    return {'status':'CRITICAL' if days<=0 else 'WARNING' if days<=14 else 'HEALTHY',
            'code':'ADGUARD_CONFIGURED_CERTIFICATE','expires_at':expiry.isoformat(),'days_remaining':int(days)}


def collect(run, enabled=None):
    result = {'status':'UNKNOWN','code':'ADGUARD_NOT_CONFIGURED','observed_at':utcnow().isoformat(),
              'service':{'status':'UNKNOWN','code':'ADGUARD_NOT_CONFIGURED'},
              'dns':{'status':'UNKNOWN','code':'DNS_NOT_PROBED'},
              'stats':{'status':'UNKNOWN','code':'ADGUARD_STATS_UNAVAILABLE'},
              'guard':{'status':'UNKNOWN','code':'STARTUP_GUARD_UNAVAILABLE'},
              'certificate':{'status':'UNKNOWN','code':'ADGUARD_TLS_UNAVAILABLE'}}
    if enabled is None:
        enabled = os.environ.get('MHC_ADGUARD_MONITOR')=='1'
    if not enabled:
        return result
    def probe(operation, code):
        try:
            return operation()
        except FAILURES as error:
            return {'status':'UNKNOWN','code':'ADGUARD_AUTH_REQUIRED' if isinstance(error,ValueError) and error.args==('AUTH_REQUIRED',) else code}
    def service():
        raw = fetch('status')
        if not isinstance(raw.get('running'),bool) or not isinstance(raw.get('protection_enabled'),bool):
            raise ValueError('status shape')
        return {'status':'HEALTHY' if raw['running'] else 'CRITICAL','code':'ADGUARD_API_STATUS',
                'running':raw['running'],'protection_enabled':raw['protection_enabled']}
    result['service'] = probe(service,'ADGUARD_SERVICE_UNAVAILABLE')
    result['dns'] = probe(lambda:dns_probe(run),'DNS_PROBE_UNAVAILABLE')
    result['guard'] = probe(lambda:guard_probe(run),'STARTUP_GUARD_UNAVAILABLE')
    # Auth failures are not retried against other API endpoints each cycle.
    if result['service']['code']!='ADGUARD_AUTH_REQUIRED':
        result['stats'] = probe(lambda:statistics(fetch('stats')),'ADGUARD_STATS_UNAVAILABLE')
        result['certificate'] = probe(lambda:certificate(fetch('tls/status')),'ADGUARD_TLS_UNAVAILABLE')
    else:
        result['stats']['code'] = result['certificate']['code'] = 'ADGUARD_AUTH_REQUIRED'
    states = [result[key]['status'] for key in ('service','dns','stats','guard')]
    result.update(status='CRITICAL' if 'CRITICAL' in states else 'WARNING' if 'WARNING' in states else 'HEALTHY' if all(s=='HEALTHY' for s in states) else 'UNKNOWN',code='ADGUARD_READ_ONLY_MONITOR')
    return result


def present(raw, freshness):
    result = raw if isinstance(raw,dict) else {}
    result = {**result}
    for key in ('service','dns','stats','guard','certificate'):
        if not isinstance(result.get(key),dict):
            result[key] = {'status':'UNKNOWN','code':'ADGUARD_TELEMETRY_UNAVAILABLE'}
    if not isinstance(result['stats'].get('upstream',{}),dict):
        result['stats'] = {**result['stats'],'upstream':{}}
    if freshness!='fresh':
        result['status'] = 'STALE' if freshness=='stale' else 'UNKNOWN'
        for key in ('service','dns','stats','guard','certificate'):
            result[key] = {**result.get(key,{}),'status':result['status']}
    return result
