from datetime import timedelta
import json

import pytest

from mayhome_center import create_app, infrastructure as infra
from mayhome_center.collector import ProbeError
from mayhome_center.domain import MOUNTS, utcnow


@pytest.fixture
def snapshot():
    now = utcnow().isoformat()
    return {'hardware': {'observed_at': now, 'current': {'cpu_percent': 84, 'memory_percent': 60}},
            'infrastructure': {'mayhome': {'observed_at': now, 'failed_units': [], 'mounts': [],
                                           'root_capacity': infra.capacity(100, 25, 65)}}}


@pytest.fixture
def credential(tmp_path, monkeypatch):
    monkeypatch.setenv('CREDENTIALS_DIRECTORY', str(tmp_path))
    monkeypatch.delenv('MHC_PIHOME_ADDRESS', raising=False)
    path = tmp_path / 'mhc-picc-access'
    path.write_text('CF-Access-Client-Secret: SECRET_SENTINEL\n')
    return path


def test_mount_health_distinguishes_missing_mismatch_and_missing_evidence(monkeypatch):
    first, second = MOUNTS
    root_entry = '100 1 0:1 / / rw - ext4 /dev/root rw\n'
    monkeypatch.setattr(infra, 'read', lambda _: root_entry)
    rows = [{'mountpoint': first, 'status': 'CRITICAL'},
            {'mountpoint': second, 'status': 'CRITICAL', 'observed_uuid': 'wrong', 'rw': True}]
    observed = infra.expected_mounts(rows)
    assert [(row['status'], row['reason']) for row in observed] == [('CRITICAL', 'missing'), ('CRITICAL', 'wrong_device')]
    monkeypatch.setattr(infra, 'read', lambda _: '')
    rows[1]['rw'] = False
    observed = infra.expected_mounts(rows)
    assert [(row['status'], row['reason']) for row in observed] == [('UNAVAILABLE', 'unverified'), ('CRITICAL', 'read_only')]


def test_disk_usage_uses_available_blocks_and_configurable_threshold(snapshot, monkeypatch):
    assert infra.capacity(100, 68, 12)['used_percent'] == 85
    assert infra.capacity(100, 68, 40) is None
    snapshot['infrastructure']['mayhome']['root_capacity'] = infra.capacity(100, 68, 12)
    monkeypatch.setenv('MHC_INFRA_DISK_CRITICAL', '84')
    monkeypatch.setenv('MHC_INFRA_CPU_WARNING', 'nan')
    thresholds = infra.configured_thresholds()
    assert thresholds['cpu'] == (80, 95)
    mayhome = infra.present(snapshot, 'fresh', thresholds)['hosts'][0]
    assert mayhome['metrics']['cpu']['status'] == 'WARNING'
    assert mayhome['filesystems'][0]['status'] == mayhome['status'] == 'CRITICAL'


def test_failed_systemd_active_state_only():
    assert infra.failed_units('oneshot.service loaded inactive dead Completed\n'
                              'old.service loaded active exited Previously failed\n'
                              'crashed.service loaded failed failed Crashed\n'
                              'dropped.mount loaded failed failed Missing') == ['crashed.service', 'dropped.mount']
    assert infra.failed_units('') == []


def test_smartd_nvme_warning_and_independent_sample_age(snapshot):
    now = utcnow().astimezone().replace(tzinfo=None).isoformat(sep=' ')
    ok = infra.smart_record(f'{now};\tcritical-warning;0;\ttemperature;28;')
    failed = infra.smart_record(f'{now};\tcritical-warning;4;\ttemperature;28;')
    with pytest.raises(ValueError):
        infra.smart_record(f'{now};\t197;100;0;')
    snapshot['infrastructure']['mayhome']['smart'] = [ok, failed]
    local = infra.present(snapshot, 'fresh')['hosts'][0]
    assert local['metrics']['smart']['status'] == 'CRITICAL'
    assert local['metrics']['smart']['value']['warnings'] == 1
    assert local['status'] == 'CRITICAL'
    ok['observed_at'] = failed['observed_at'] = (utcnow() - timedelta(hours=2)).isoformat()
    assert infra.present(snapshot, 'fresh')['hosts'][0]['metrics']['smart']['status'] == 'STALE'


def test_pihome_tcp_timeout_is_bounded_and_independent():
    def timeout(address, *, timeout):
        assert address == ('192.168.1.18', 22) and timeout == 1
        raise TimeoutError
    assert infra.pi_connectivity('192.168.1.18', timeout) == 'UNREACHABLE'
    assert infra.pi_connectivity('pihome.invalid', timeout) == 'UNKNOWN'


def test_pihome_pulls_existing_snapshot_and_omits_unsupported_fields(snapshot, credential):
    sample = {'timestamp': utcnow().timestamp(), 'hostname': 'pihome-server', 'cpu_percent': 16,
              'memory_total': 1024, 'memory_available': 512, 'memory_percent': 20, 'swap_total': 100,
              'swap_used': 20, 'load_average': [0, 0, 0], 'temperature_c': 42, 'network_up_bps': -1,
              'root_total': 100, 'root_used': 30, 'root_free': 60, 'throttle': {'current': False, 'historical': True}}

    def run(argv, *, timeout, max_bytes):
        assert argv[-1] == infra.PICC_SNAPSHOT and f'@{credential}' in argv
        assert timeout == 4 and max_bytes < 33000 and '--location' not in argv
        return json.dumps(sample) + '\n200'

    snapshot['infrastructure']['pihome'] = infra.collect_pihome(run, {})
    pihome = infra.present(snapshot, 'fresh')['hosts'][1]
    assert pihome['connectivity'] == 'REACHABLE' and pihome['telemetry'] == 'FRESH'
    assert pihome['metrics']['ram']['value'] == 50
    assert pihome['metrics']['swap']['value']['used_percent'] == 20
    assert pihome['metrics']['throttling']['status'] == 'WARNING'
    for key in ('zram', 'failed_units', 'load', 'network_up'):
        assert pihome['metrics'][key] == {'value': None, 'status': 'UNAVAILABLE'}
    assert pihome['last_success_at'] and pihome['sample_at']
    assert 'SECRET_SENTINEL' not in json.dumps(pihome)


def test_remote_timeout_retains_last_sample_and_does_not_change_mayhome(snapshot, credential):
    def timeout(*args, **kwargs):
        raise ProbeError('timeout')
    sample = {'timestamp': utcnow().timestamp(), 'hostname': 'pihome-server', 'cpu_percent': 10}
    previous = infra.collect_pihome(lambda *a, **kw: json.dumps(sample) + '\n200', {})
    snapshot['infrastructure']['pihome'] = infra.collect_pihome(timeout, previous)
    mayhome, pihome = infra.present(snapshot, 'fresh')['hosts']
    assert mayhome['connectivity'] == 'REACHABLE' and mayhome['metrics']['cpu']['value'] == 84
    assert pihome['reason'] == 'source_unavailable' and pihome['connectivity'] == 'UNKNOWN'
    assert pihome['last_success_at'] == previous['last_success_at']
    assert pihome['telemetry'] == 'STALE' and pihome['metrics']['cpu'] == {'value': None, 'status': 'STALE'}


def test_access_gateway_response_does_not_prove_host_connectivity(credential):
    remote = infra.collect_pihome(lambda *a, **kw: 'Cloudflare Access\n302', {})
    assert remote['reason'] == 'authentication_required' and remote['connectivity'] == 'UNKNOWN'
    assert remote['last_success_at'] is None and remote['snapshot'] is None


def test_metric_timestamp_ages_independently_of_fresh_collector(snapshot):
    snapshot['hardware']['observed_at'] = (utcnow() - timedelta(seconds=91)).isoformat()
    local, remote = infra.present(snapshot, 'fresh')['hosts']
    assert local['connectivity'] == 'REACHABLE' and local['filesystems'][0]['status'] == 'HEALTHY'
    assert local['telemetry'] == 'STALE' and local['metrics']['ram'] == {'value': None, 'status': 'STALE'}
    assert remote['status'] == 'UNAVAILABLE' and remote['connectivity'] == 'UNKNOWN'
    assert infra.present(snapshot, 'stale')['hosts'][0]['connectivity'] == 'STALE'


def test_existing_overview_and_infrastructure_api_require_authentication(tmp_path, snapshot):
    status = tmp_path / 'status.json'
    status.write_text(json.dumps({'schema_version': 1, 'generated_at': utcnow().isoformat(), 'errors': [], 'data': snapshot}))
    client = create_app({'TESTING': True, 'SECRET_KEY': 'test', 'AUTH_TOKEN': 'test',
                         'STATUS_PATH': str(status), 'HISTORY_PATH': str(tmp_path / 'history')}).test_client()
    route = '/api/v1/host/infrastructure'
    assert client.get('/').status_code == 302 and client.get(route).status_code == 401
    with client.session_transaction() as session:
        session['authenticated'] = True
    assert client.post(route).status_code == 405
    assert client.get(route).json['data'] == client.get('/api/v1/overview').json['data']['infrastructure']
    page = client.get('/').text
    assert 'id="infrastructure-MAYHOME"' in page and 'id="infrastructure-PIHOME"' in page
    assert 'Thu thập thành công gần nhất' in page and 'Chưa cấu hình quyền đọc dữ liệu PiCC' in page
    assert 'id="infrastructure"' not in client.get('/backups').text
