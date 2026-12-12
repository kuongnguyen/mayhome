"""Collector-only infrastructure probes and snapshot presentation."""
from datetime import datetime, timezone
import ipaddress
from itertools import islice
import json
import os
from pathlib import Path
import re
import socket
import stat
from subprocess import SubprocessError

from .domain import MOUNTS, utcnow
from .hardware import finite, read
from .post_boot import DOCKER_NAME
from .store import FRESH_SECONDS

DEFAULT_THRESHOLDS = {'cpu': (80, 95), 'ram': (80, 95), 'disk': (80, 95), 'temperature': (70, 80)}
PICC_SNAPSHOT = 'https://picc.cuong.win/api/snapshot'
SMART_MAX_AGE = 65 * 60


def configured_thresholds():
    thresholds = DEFAULT_THRESHOLDS.copy()
    for key, defaults in thresholds.items():
        try:
            warning = float(os.getenv(f'MHC_INFRA_{key.upper()}_WARNING', defaults[0]))
            critical = float(os.getenv(f'MHC_INFRA_{key.upper()}_CRITICAL', defaults[1]))
        except ValueError:
            continue
        if 0 < warning < critical <= (150 if key == 'temperature' else 100):
            thresholds[key] = (warning, critical)
    return thresholds


def capacity(total, used, available):
    if not all(finite(value) for value in (total, used, available)):
        return None
    if not (total > 0 and 0 <= used <= total and 0 <= available <= total - used and used + available > 0):
        return None
    return {'total_bytes': total, 'used_bytes': used, 'available_bytes': available,
            'used_percent': round(100 * used / (used + available), 2)}


def root_capacity():
    usage = os.statvfs('/')
    return capacity(usage.f_blocks * usage.f_frsize, (usage.f_blocks - usage.f_bfree) * usage.f_frsize,
                    usage.f_bavail * usage.f_frsize)


def failed_units(text):
    return sorted({fields[0] for line in text.splitlines() if len(fields := line.split(None, 4)) >= 4
                   and fields[2] == 'failed'})


def smart_record(line):
    timestamp, _, fields = line.partition(';')
    warning = re.search(r'(?:^|\t)critical-warning;([0-9]{1,3});', fields)
    if not warning or int(warning[1]) > 255:
        raise ValueError('invalid smartd NVMe sample')
    return {'observed_at': datetime.fromisoformat(timestamp).astimezone(timezone.utc).isoformat(),
            'warning_mask': int(warning[1])}


def smart_samples():
    # Read only the last completed record in the existing smartd NVMe logs.
    samples = []
    for path in islice(Path('/var/lib/smartmontools').glob('attrlog.*.nvme.csv'), 16):
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as stream:
                info = os.fstat(stream.fileno())
                if info.st_uid != 0 or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o022:
                    continue
                stream.seek(max(0, info.st_size - 4096))
                lines = stream.read(4096).split(b'\n')[:-1]
            if lines:
                samples.append(smart_record(lines[-1].decode('ascii')))
        except (OSError, ValueError):
            continue
    return samples


def expected_mounts(storage):
    # Reuse the UUID, read/write and capacity evidence collected for Backup Manager.
    mounts = {row['mountpoint']: row for row in storage}
    try:
        mounted = {fields[4] for line in read('/proc/1/mountinfo').splitlines()
                   if len(fields := line.split()) >= 10}
    except (OSError, ValueError):
        mounted = set()
    results = []
    for path, uuid in MOUNTS.items():
        row = mounts.get(path, {})
        state, reason = 'UNAVAILABLE', 'unverified'
        if row.get('rw') is False:
            state, reason = 'CRITICAL', 'read_only'
        elif row.get('observed_uuid') and row['observed_uuid'] != uuid:
            state, reason = 'CRITICAL', 'wrong_device'
        elif row.get('status') == 'HEALTHY':
            state, reason = 'HEALTHY', 'mounted'
        elif '/' in mounted and path not in mounted:
            state, reason = 'CRITICAL', 'missing'
        results.append({'path': path, 'status': state, 'reason': reason,
                        'capacity': capacity(row.get('total_bytes'), row.get('used_bytes'), row.get('available_bytes'))
                        if state == 'HEALTHY' else None})
    return results


def pi_connectivity(address, connect=socket.create_connection):
    try:
        ip = ipaddress.IPv4Address(address)
    except (TypeError, ValueError):
        return 'UNKNOWN'
    try:
        with connect((str(ip), 22), timeout=1):
            return 'REACHABLE'
    except ConnectionRefusedError:
        return 'REACHABLE'
    except OSError:
        return 'UNREACHABLE'


def picc_snapshot(payload):
    stamp = payload.get('timestamp')
    if (payload.get('hostname') != 'pihome-server' or not finite(stamp)
            or not 0 < stamp <= utcnow().timestamp() + 30):
        raise ValueError('invalid PiCC snapshot')
    current = {}
    for key, low, high in (
        ('cpu_percent', 0, 100), ('memory_total', 1, 2**50), ('memory_available', 0, 2**50),
        ('swap_total', 0, 2**50), ('swap_used', 0, 2**50), ('temperature_c', -20, 150),
        ('uptime_seconds', 0, 2**40), ('network_down_bps', 0, 2**50), ('network_up_bps', 0, 2**50),
    ):
        value = payload.get(key)
        if finite(value) and low <= value <= high:
            current[key] = value
    if (total := current.get('memory_total')) and 0 <= current.get('memory_available', -1) <= total:
        current['memory_used'] = total - current['memory_available']
        current['memory_percent'] = round(100 * current['memory_used'] / total, 2)
    throttle = payload.get('throttle')
    if isinstance(throttle, dict) and all(isinstance(throttle.get(key), bool) for key in ('current', 'historical')):
        current['throttle'] = {key: throttle[key] for key in ('current', 'historical')}
    root = capacity(payload.get('root_total'), payload.get('root_used'), payload.get('root_free'))
    if not current and root is None:
        raise ValueError('empty PiCC snapshot')
    return {'observed_at': datetime.fromtimestamp(stamp, timezone.utc).isoformat(), 'current': current,
            'root_capacity': root}


def collect_pihome(run, previous):
    address = os.environ.get('MHC_PIHOME_ADDRESS')
    credentials = os.environ.get('CREDENTIALS_DIRECTORY')
    credential = Path(credentials) / 'mhc-picc-access' if credentials else None
    result = {'checked_at': utcnow().isoformat(), 'connectivity': pi_connectivity(address) if address else 'UNKNOWN',
              'reason': 'not_configured', 'snapshot': previous.get('snapshot'),
              'last_success_at': previous.get('last_success_at')}
    try:
        if not credential or not credential.is_file():
            return result
        response = run(['/usr/bin/curl', '--disable', '--silent', '--show-error', '--noproxy', '*',
                        '--proto', '=https', '--connect-timeout', '2', '--max-time', '3', '--max-filesize', '32768',
                        '--header', f'@{credential}', '--write-out', '\\n%{http_code}', PICC_SNAPSHOT],
                       timeout=4, max_bytes=32774)
        body, _, code = response.rpartition('\n')
        if code in ('302', '303', '307', '308', '401', '403'):
            result['reason'] = 'authentication_required'
        elif code != '200':
            result['reason'] = 'source_unavailable'
        else:
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError('invalid PiCC response')
            snapshot = picc_snapshot(payload)
            if result['snapshot'] and snapshot['observed_at'] < result['snapshot']['observed_at']:
                raise ValueError('older PiCC snapshot')
            if fresh_timestamp(snapshot['observed_at']):
                result.update(connectivity='REACHABLE', snapshot=snapshot, reason=None,
                              last_success_at=utcnow().isoformat())
            else:
                result.update(snapshot=snapshot, reason='source_stale')
    except (OSError, OverflowError, RuntimeError, ValueError, SubprocessError):
        result['reason'] = 'source_unavailable'
    return result


def collect(data, run, probe, previous):
    local = {'observed_at': utcnow().isoformat(), 'root_capacity': probe('ROOT_CAPACITY_UNAVAILABLE', root_capacity, None),
             'mounts': expected_mounts(data['storage']),
             'smart': probe('SMART_UNAVAILABLE', smart_samples, []),
             'failed_units': probe('FAILED_UNITS_UNAVAILABLE', lambda: failed_units(run(
                 ['/usr/bin/systemctl', 'list-units', '--all', '--state=failed', '--plain', '--no-legend', '--no-pager'],
                 timeout=2, max_bytes=65536)), None)}
    remote = previous.get('pihome')
    return {'mayhome': local, 'pihome': collect_pihome(run, remote if isinstance(remote, dict) else {})}


def fresh_timestamp(stamp, max_age=FRESH_SECONDS):
    try:
        return -30 <= (utcnow() - datetime.fromisoformat(stamp)).total_seconds() <= max_age
    except (TypeError, ValueError):
        return False


def measurement(value, freshness, thresholds=None, status='HEALTHY'):
    if value is None:
        return {'value': None, 'status': 'UNAVAILABLE'}
    if freshness != 'fresh':
        return {'value': None, 'status': 'STALE'}
    if thresholds is not None:
        warning, critical = thresholds
        status = 'CRITICAL' if value >= critical else 'WARNING' if value >= warning else 'HEALTHY'
    return {'value': value, 'status': status}


def smart_health(samples, freshness):
    if not samples:
        return measurement(None, freshness)
    current = [sample for sample in samples if fresh_timestamp(sample['observed_at'], SMART_MAX_AGE)]
    warnings = sum(sample['warning_mask'] != 0 for sample in current)
    result = {'drives': len(current), 'warnings': warnings, 'observed_at': min(
        (sample['observed_at'] for sample in current), default=None)}
    status = 'CRITICAL' if warnings else 'HEALTHY' if len(current) == len(samples) else 'STALE'
    return measurement(result, freshness if status != 'STALE' else 'stale', status=status)


def host_health(freshness, metrics, filesystems, mounts, containers, is_local):
    if freshness != 'fresh':
        return freshness.upper()
    states = {row['status'] for row in (*metrics.values(), *filesystems, *mounts, *containers)}
    for level in ('CRITICAL', 'WARNING'):
        if level in states:
            return level
    core = [metrics[key]['status'] for key in ('cpu', 'ram')] + [filesystems[0]['status']]
    if is_local:
        core += [metrics['failed_units']['status'], *(row['status'] for row in mounts)]
    return 'HEALTHY' if all(state == 'HEALTHY' for state in core) else 'UNAVAILABLE'


def present(data, freshness, thresholds=DEFAULT_THRESHOLDS):
    infrastructure = data.get('infrastructure', {})
    if not isinstance(infrastructure, dict):
        infrastructure = {}
    local, remote = (infrastructure.get(host, {}) for host in ('mayhome', 'pihome'))
    hardware = data.get('hardware', {})
    hosts = []
    for name, source in (('MAYHOME', local), ('PIHOME', remote)):
        is_local = name == 'MAYHOME'
        snapshot = (hardware or {}) if is_local else (source.get('snapshot') or {})
        current = snapshot.get('current', {})
        stamp = snapshot.get('observed_at')
        checked = source.get('observed_at' if is_local else 'checked_at')
        connectivity = ('REACHABLE' if checked or stamp else 'UNKNOWN') if is_local else source.get('connectivity', 'UNKNOWN')
        if connectivity != 'UNKNOWN' and (freshness != 'fresh' or not fresh_timestamp(checked or stamp)):
            connectivity = 'STALE'
        sensor_freshness = 'unavailable' if not stamp else 'stale' if (
            freshness != 'fresh' or not fresh_timestamp(stamp) or (not is_local and source.get('reason'))) else 'fresh'
        local_freshness = 'unavailable' if not checked else 'fresh' if freshness == 'fresh' and fresh_timestamp(checked) else 'stale'
        local_only = local_freshness if is_local else 'unavailable'
        swap_total, swap_used = current.get('swap_total'), current.get('swap_used')
        swap = None
        if finite(swap_total) and finite(swap_used) and 0 <= swap_used <= swap_total:
            swap = {'total_bytes': swap_total, 'used_bytes': swap_used,
                    'used_percent': round(100 * swap_used / swap_total, 2) if swap_total else None}
        metrics = {key: measurement(current.get(field), sensor_freshness, thresholds.get(key))
                   for key, field in (('cpu', 'cpu_percent'), ('ram', 'memory_percent'), ('temperature', 'temperature_c'),
                                      ('load', 'load_average'), ('uptime', 'uptime_seconds'),
                                      ('network_down', 'network_down_bps'), ('network_up', 'network_up_bps'))}
        throttle = current.get('throttle')
        failed = source.get('failed_units') if is_local else None
        metrics.update(swap=measurement(swap, sensor_freshness), zram=measurement(None, sensor_freshness),
                       throttling=measurement(throttle, sensor_freshness, status='CRITICAL' if throttle and throttle['current']
                                              else 'WARNING' if throttle and throttle['historical'] else 'HEALTHY'),
                       failed_units=measurement(failed, local_only, status='WARNING' if failed else 'HEALTHY'),
                       smart=smart_health(source.get('smart', []) if is_local else [], local_only))
        filesystems = []
        mounts = []
        mount_rows = source.get('mounts', []) if is_local else []
        root = (source if is_local else snapshot).get('root_capacity')
        for path, usage in [('/', root), *((row['path'], row['capacity']) for row in mount_rows)]:
            fs_freshness = local_only if is_local else sensor_freshness
            status = measurement(usage['used_percent'] if usage else None, fs_freshness, thresholds['disk'])['status']
            filesystems.append({'path': path, 'status': status, 'capacity': usage if fs_freshness == 'fresh' else None})
        for row in mount_rows:
            live = local_only == 'fresh' or row['status'] == 'UNAVAILABLE'
            mounts.append({'path': row['path'], 'status': row['status'] if live else 'STALE',
                           'reason': row['reason'] if live else 'unverified'})
        containers = []
        if is_local:
            docker_tunnel = data.get('post_boot', {}).get('connectors', {}).get('docker', {})
            running = {row['name']: row.get('running') for row in data.get('containers', []) if 'name' in row}
            if docker_tunnel:
                running[DOCKER_NAME] = docker_tunnel.get('running')
            containers = [{'name': name, **measurement(value, freshness, status='HEALTHY' if value else 'WARNING')}
                          for name, value in running.items()]
        health_freshness = sensor_freshness if not is_local or not checked else local_freshness
        hosts.append({'name': name, 'connectivity': connectivity, 'telemetry': sensor_freshness.upper(),
                      'status': host_health(health_freshness, metrics, filesystems, mounts, containers, is_local),
                      'last_checked_at': checked or stamp, 'sample_at': stamp,
                      'last_success_at': (checked or stamp) if is_local else source.get('last_success_at'),
                      'reason': source.get('reason', 'not_configured') if not is_local else None,
                      'metrics': metrics, 'filesystems': filesystems, 'mounts': mounts, 'containers': containers})
    return {'hosts': hosts}
