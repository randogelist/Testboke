#!/usr/bin/env python3
"""Register six isolated Netcup workers concurrently without submitting Lean."""
import concurrent.futures
import datetime
import fcntl
import hashlib
import json
import os
import re
import socket
import stat
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = 'v2202607376101477840'
LAB = Path('/opt/spinal-test03')
PROFILE = 'TEST03_PARALLEL_SETUP_V1'
WIRE = 'testboke-real-lean-binary-v1'
HEX40 = re.compile(r'[0-9a-f]{40}\Z')
DIGEST = re.compile(r'sha256:[0-9a-f]{64}\Z')
UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z')
MAX_JSON = 2 * 1024 * 1024


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def digest(value):
    return 'sha256:' + hashlib.sha256(value).hexdigest()


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


class CheckFailure(Exception):
    pass


def require(condition, label):
    if not condition:
        raise CheckFailure(label)


def checked_directory(path):
    require(path.is_absolute() and path.is_relative_to(LAB), 'scoped_directory')
    # Walk the existing ancestors without following any symlink.
    for candidate in reversed([path, *path.parents]):
        if candidate.exists() or candidate.is_symlink():
            info = candidate.lstat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                'root_owned_directory')
        elif candidate.is_relative_to(LAB):
            candidate.mkdir(mode=0o700)
    return path


def read_file(path, limit=MAX_JSON, private=False):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0, 'root_owned_file')
        if private:
            require(not info.st_mode & 0o077, 'private_token_permissions')
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, 'bounded_file')
    return raw


def save_json(path, value):
    checked_directory(path.parent)
    require(not path.is_symlink(), 'report_path_not_symlink')
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(canonical(value) + b'\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def persistent_request(testcase, worker):
    directory = checked_directory(LAB/'registration-requests'/testcase['provider_commit'])
    path = directory/(worker['slot'] + '.json')
    fixed = {'wire_version': WIRE, 'target_id': 'CASE016', 'mode': 'REAL_LEAN_TEST',
        'publication': {'repository': 'randogelist/Testboke', 'base_branch': worker['admission_branch'],
            'base_commit': worker['admission_commit']},
        'autonomy': {'no_poll_seconds': 120, 'deadline_seconds': 600, 'recovery_deadline_seconds': 180}}
    if path.exists():
        stored = json.loads(read_file(path), object_pairs_hook=unique)
        require(stored.get('schema') == 'test03-registration-request-v1' and
            stored.get('provider_commit') == testcase['provider_commit'] and stored.get('slot') == worker['slot'] and
            stored.get('api_origin') == worker['api_origin'], 'persistent_request_scope')
        request = stored.get('request') or {}
        require(set(request) == set(fixed) | {'request_id', 'leaner'} and
            all(request.get(key) == value for key, value in fixed.items()) and
            re.fullmatch(r'test03-' + worker['slot'] + r'-[0-9a-f]{32}', request.get('request_id', '')) and
            set(request.get('leaner') or {}) == {'prompt_id'} and
            re.fullmatch(r'gpt-test03-' + worker['slot'] + r'-[0-9a-f]{32}', request['leaner']['prompt_id']) and
            stored.get('request_sha256') == digest(canonical(request)), 'persistent_request_immutable')
        return request, True
    request = {**fixed, 'request_id': 'test03-' + worker['slot'] + '-' + uuid.uuid4().hex,
        'leaner': {'prompt_id': 'gpt-test03-' + worker['slot'] + '-' + uuid.uuid4().hex}}
    save_json(path, {'schema': 'test03-registration-request-v1', 'created_at': now(),
        'provider_commit': testcase['provider_commit'], 'slot': worker['slot'], 'api_origin': worker['api_origin'],
        'request_sha256': digest(canonical(request)), 'request': request})
    return request, False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class WorkerClient:
    def __init__(self, testcase, worker, request, reused, barrier):
        self.testcase, self.worker, self.request, self.barrier = testcase, worker, request, barrier
        self.report = {'slot': worker['slot'], 'worker_id': worker['worker_id'], 'api_origin': worker['api_origin'],
            'api_url': worker['api_origin'], 'execution_enabled': False,
            'admission_branch': worker['admission_branch'], 'admission_commit': worker['admission_commit'],
            'status': 'RUNNING', 'request_id': request['request_id'], 'prompt_id': request['leaner']['prompt_id'],
            'request_sha256': digest(canonical(request)), 'persistent_request_reused': reused,
            'checks': [], 'http_requests': 0, 'reset_target_requests': 0, 'status_requests': 0,
            'feed_requests': 0, 'states_observed': [], 'lean_executed': False, 'binary_published': False,
            'github_published': False}
        self.passed = set()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def check(self, label, condition):
        if condition and label in self.passed:
            return
        self.report['checks'].append({'check': label, 'passed': bool(condition)})
        require(condition, label)
        self.passed.add(label)

    def http(self, method, path, body=None):
        allowed = (method == 'POST' and path == '/api/v1/reset_target' and body == self.request) or (
            method == 'GET' and path == '/api/v1/status/' + self.request['request_id'] and body is None)
        self.check('registration_and_status_only', allowed)
        headers = {'Accept': 'application/json', 'Authorization': 'Bearer ' + self.token}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(self.worker['api_origin'] + path, headers=headers,
            data=None if body is None else canonical(body), method=method)
        self.report['http_requests'] += 1
        self.report['reset_target_requests' if method == 'POST' else 'status_requests'] += 1
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw, code = response.read(MAX_JSON + 1), response.status
        self.check('bounded_response', len(raw) <= MAX_JSON)
        value = json.loads(raw, object_pairs_hook=unique)
        self.check('response_object', isinstance(value, dict))
        return code, value

    def inspect(self, value):
        registration = value.get('registration') or value
        state = registration.get('state')
        if state not in self.report['states_observed']:
            self.report['states_observed'].append(state)
        if state == 'REGISTRATION_BLOCKED':
            raise CheckFailure('registration_blocked')
        self.check('setup_profile', registration.get('profile') == PROFILE and
            registration.get('execution_enabled') is False)
        self.check('registration_worker_policy', registration.get('worker_id') == self.worker['worker_id'] and
            registration.get('admission_branch') == self.worker['admission_branch'] and
            registration.get('base_branch') == self.worker['admission_branch'])
        return registration

    def verify(self, status):
        registration = self.inspect(status)
        leaner, environment = registration.get('leaner') or {}, registration.get('environment') or {}
        identity, plan = leaner.get('identity') or {}, registration.get('publication') or {}
        registration_id, lease_id = registration.get('registration_id'), registration.get('lease_id')
        self.check('armed_registration_uuid_lease', registration.get('state') == 'ARMED' and
            bool(UUID.fullmatch(registration_id or '')) and bool(UUID.fullmatch(lease_id or '')))
        self.check('publication_policy_frozen', all(plan.get(key) == value for key, value in {
            'repository': 'randogelist/Testboke', 'base_branch': self.worker['admission_branch'],
            'base_commit': self.worker['admission_commit'], 'provider_commit': self.testcase['provider_commit'],
            'branch': self.worker['admission_branch'] + '_result_' + registration_id}.items()))
        self.check('prompt_lease_identity', identity.get('registration_id') == registration_id and
            identity.get('lease_id') == lease_id and identity.get('lease_generation') == 1 and
            identity.get('workspace_epoch') == 1 and identity.get('worker_id') == self.worker['worker_id'] and
            identity.get('prompt_id') == self.request['leaner']['prompt_id'] and identity.get('execution_enabled') is False and
            all(identity.get(key) == plan.get(key) for key in ['repository', 'base_branch', 'base_commit', 'branch', 'provider_commit']))
        self.check('registration_identity_digest', leaner.get('registration_binding_sha256') == digest(canonical(identity)))
        self.check('baseline_source_revision_zero', registration.get('source_revision') == 0 and
            registration.get('source_sha256') == self.testcase['baseline_source_sha256'] and
            registration.get('workspace_epoch') == 1 and registration.get('lease_generation') == 1)
        self.check('real_pinned_environment_ready', environment.get('ready') is True and
            environment.get('worker_instance_id') == self.worker['worker_id'] and
            environment.get('toolchain') == self.testcase['toolchain'] and
            bool(re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', environment.get('container_identity', ''))) and
            all(bool(DIGEST.fullmatch(environment.get(key, ''))) for key in
                ['environment_sha256', 'dependency_lock_sha256', 'target_type_sha256', 'compiler_sha256', 'image_digest']) and
            all(identity.get(key) == environment.get(key) for key in
                ['environment_sha256', 'dependency_lock_sha256', 'target_type_sha256']) and
            environment.get('environment_sha256') == digest(canonical({k: v for k, v in environment.items()
                if k not in {'environment_sha256', 'container_identity'}})))
        setup = status.get('setup') or {}
        health = setup.get('compiler_health') or {}
        self.check('real_compiler_health', health.get('status') == 'ok' and health.get('ready') is True and
            health.get('schema') == 'test02-compiler-health-v1' and
            health.get('service') == 'test02-lean-compiler' and all(health.get(key) == environment.get(key) for key in
                ['worker_instance_id', 'container_identity', 'environment_sha256', 'dependency_lock_sha256', 'target_type_sha256']))
        self.check('no_feed_or_attempts', setup.get('feed_request_count') == 0 and setup.get('attempt_count') == 0 and
            setup.get('finalization_count') == 0 and setup.get('execution_enabled') is False and
            setup.get('setup_only') is True and setup.get('feed_enabled') is False and
            setup.get('profile') == PROFILE and setup.get('worker_id') == self.worker['worker_id'] and
            setup.get('admission_branch') == self.worker['admission_branch'] and status.get('attempt') is None and
            status.get('source_revision', 0) == 0 and not any(event.get('event') in
                {'FEED_ACCEPTED', 'COMPILER_PAIR_STARTED', 'SUCCESS_LOCK_SNAPPED'} for event in status.get('events', [])))
        self.check('no_execution_lock_or_publication', (status.get('success_lock') or {}).get('state') == 'OPEN' and
            status.get('artifact') is None and status.get('reuse_receipt') is None and
            (status.get('publication') or {}).get('state') == 'WAITING_LOCK' and
            all(status.get(key) is False for key in ['simulation', 'lean_executed', 'proof_verified',
                'real_success_snap', 'certified_admission', 'binary_published', 'github_published']))
        self.report.update(registration_id=registration_id, lease_id=lease_id, lease_generation=1, workspace_epoch=1,
            state='ARMED', source_revision=0, source_sha256=registration['source_sha256'],
            registration_binding_sha256=leaner['registration_binding_sha256'],
            environment={key: environment[key] for key in ['worker_instance_id', 'container_identity',
                'environment_sha256', 'dependency_lock_sha256', 'target_type_sha256', 'toolchain', 'compiler_sha256', 'image_digest']},
            publication={key: plan[key] for key in ['repository', 'base_branch', 'base_commit', 'branch', 'provider_commit']},
            compiler_ready=True, attempt_count=0, feed_request_count=0, finalization_count=0,
            success_lock_state='OPEN', success_lock_count=0, binary_count=0)

    def run(self):
        started = None
        try:
            token_path = Path(self.worker['worker_root'])/'secrets/api_token'
            checked_directory(token_path.parent)
            raw_token = read_file(token_path, 4096, private=True).strip()
            require(re.fullmatch(rb'[0-9a-f]{64}', raw_token), 'token_format')
            self.token = raw_token.decode('ascii')
            self.barrier.wait(timeout=30)
            started = time.monotonic()
            self.report.update(started_at=now(), started_monotonic=started)
            code, acceptance = self.http('POST', '/api/v1/reset_target', self.request)
            self.check('registration_accepted', code in {201, 202})
            self.inspect(acceptance)
            self.report['acceptance_elapsed_seconds'] = round(time.monotonic() - started, 6)
            deadline = started + self.testcase['registration_deadline_seconds']
            while True:
                self.check('registration_deadline', time.monotonic() < deadline)
                status_code, status = self.http('GET', '/api/v1/status/' + self.request['request_id'])
                self.check('status_identity', status_code == 200 and status.get('request_id') == self.request['request_id'] and
                    status.get('operation') == 'RESET_TARGET' and status.get('request_sha256') == digest(canonical(self.request)))
                registration = self.inspect(status)
                if registration.get('state') == 'ARMED':
                    break
                self.check('registration_wait_state', registration.get('state') == 'REGISTERING')
                time.sleep(0.25)
            self.report.update(armed_at=now(), armed_elapsed_seconds=round(time.monotonic() - started, 6))
            self.verify(status)
            repeat_code, repeated = self.http('POST', '/api/v1/reset_target', self.request)
            self.check('registration_replay_original', repeat_code == code and repeated == acceptance)
            status_code, repeated = self.http('GET', '/api/v1/status/' + self.request['request_id'])
            self.check('repeated_status_ok', status_code == 200)
            self.verify(repeated)
            self.check('identity_stable_after_replay', repeated.get('registration') == status.get('registration'))
            self.report['status'] = 'PASS'
        except CheckFailure as error:
            self.report.update(status='FAIL', failure={'kind': 'CHECK_FAILED', 'check': str(error)})
        except Exception as error:
            self.report.update(status='FAIL', failure={'kind': 'SETUP_OBSTRUCTION', 'exception_type': type(error).__name__})
        finally:
            self.report['finished_at'] = now()
            self.report['elapsed_seconds'] = None if started is None else round(time.monotonic() - started, 6)
            self.report['finished_monotonic'] = time.monotonic()
            self.report['checks_passed'] = sum(item['passed'] for item in self.report['checks'])
            self.token = None
        return self.report


def validate_testcase(value):
    provider = os.environ.get('TEST03_PROVIDER_COMMIT')
    require(bool(HEX40.fullmatch(provider or '')) and value.get('provider_commit') == provider, 'exact_provider_pin')
    require(value.get('profile') == PROFILE and value.get('setup_enabled') is True and
        value.get('execution_enabled') is False and value.get('execution_host') == HOST and
        value.get('registration_deadline_seconds') == 180, 'setup_only_assignment')
    workers = value.get('workers') or []
    require(len(workers) == 6, 'six_workers_required')
    for number, worker in enumerate(workers, 1):
        suffix = str(number).zfill(2)
        require(worker.get('slot') == suffix and worker.get('worker_id') == 'test03-worker-' + suffix and
            worker.get('api_origin') == 'http://127.0.0.1:' + str(19459 + number) and
            worker.get('worker_root') == str(LAB/'workers'/suffix) and
            worker.get('admission_branch') == 'Test_branches_' + suffix and
            bool(HEX40.fullmatch(worker.get('admission_commit', ''))), 'exact_worker_assignment')
    return workers


def main():
    require(socket.gethostname().split('.')[0] == HOST and os.getuid() == 0, 'authorized_netcup_root_required')
    report = {'schema': 'test03-setup-registration-v1', 'profile': PROFILE, 'status': 'RUNNING', 'started_at': now(),
        'provider_commit': os.environ.get('TEST03_PROVIDER_COMMIT'), 'workers': [], 'checks': [],
        'source_revision': os.environ.get('TEST03_PROVIDER_COMMIT'),
        'testboke_revision': os.environ.get('TEST03_CONSUMER_COMMIT'),
        'setup_only': True, 'execution_enabled': False, 'lean_executed': False, 'simulation': False,
        'concurrent_compilation_tested': False, 'binary_published': False, 'github_published': False,
        'certified_admission': False, 'feed_requests': 0, 'feed_sent': False}
    started = time.monotonic()
    destination = Path(os.environ.get('TEST03_REPORT_PATH', str(LAB/'reports/registration.json')))
    descriptor = None
    try:
        checked_directory(LAB/'registration-requests')
        descriptor = os.open(LAB/'registration-requests/client.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        lock_info = os.fstat(descriptor)
        require(stat.S_ISREG(lock_info.st_mode) and lock_info.st_uid == 0 and not lock_info.st_mode & 0o077,
            'root_owned_process_lock')
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        testcase = json.loads((ROOT/'testcase03.json').read_bytes(), object_pairs_hook=unique)
        require(bool(HEX40.fullmatch(report['testboke_revision'] or '')), 'exact_consumer_pin')
        workers = validate_testcase(testcase)
        fixture = (ROOT/'fixture/fixture.json').read_bytes()
        require(digest(fixture) == testcase['fixture_sha256'] and
            'sha256:' + json.loads(fixture)['baseline_sha256'] == testcase['baseline_source_sha256'], 'fixture_binding')
        barrier = threading.Barrier(6)
        clients = [WorkerClient(testcase, worker, *persistent_request(testcase, worker), barrier) for worker in workers]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6, thread_name_prefix='test03-register') as executor:
            report['workers'] = list(executor.map(lambda client: client.run(), clients))
        def check(label, condition):
            report['checks'].append({'check': label, 'passed': bool(condition)})
            require(condition, label)
        check('all_six_armed', len(report['workers']) == 6 and all(worker['status'] == 'PASS' and
            worker.get('state') == 'ARMED' for worker in report['workers']))
        for key in ['registration_id', 'lease_id', 'worker_id', 'request_id', 'prompt_id']:
            check('distinct_' + key, len({worker[key] for worker in report['workers']}) == 6)
        for key in ['container_identity', 'environment_sha256']:
            check('distinct_' + key, len({worker['environment'][key] for worker in report['workers']}) == 6)
        check('no_feed_or_compilation', all(worker['feed_requests'] == worker['feed_request_count'] == worker['attempt_count'] == 0
            and worker['lean_executed'] is False and worker['success_lock_state'] == 'OPEN' for worker in report['workers']))
        report['registration_start_span_seconds'] = round(max(worker['started_monotonic'] for worker in report['workers']) -
            min(worker['started_monotonic'] for worker in report['workers']), 6)
        report['registration_windows_overlap'] = max(worker['started_monotonic'] for worker in report['workers']) < min(
            worker['finished_monotonic'] for worker in report['workers'])
        check('concurrent_registration_windows', report['registration_windows_overlap'])
        report.update(status='PASS', armed_workers=6)
    except CheckFailure as error:
        report.update(status='FAIL', failure={'kind': 'CHECK_FAILED', 'check': str(error)})
    except Exception as error:
        report.update(status='FAIL', failure={'kind': 'SETUP_OBSTRUCTION', 'exception_type': type(error).__name__})
    finally:
        if descriptor is not None:
            os.close(descriptor)
    report['finished_at'] = now()
    report['elapsed_seconds'] = round(time.monotonic() - started, 6)
    report['checks_passed'] = sum(item['passed'] for item in report['checks'])
    report['worker_checks'] = sum(len(worker['checks']) for worker in report['workers'])
    report['worker_checks_passed'] = sum(worker['checks_passed'] for worker in report['workers'])
    for worker in report['workers']:
        worker.pop('started_monotonic', None)
        worker.pop('finished_monotonic', None)
    try:
        save_json(destination, report)
    except Exception:
        report.update(status='FAIL', failure={'kind': 'REPORT_WRITE_FAILED'})
    projection = {key: value for key, value in report.items() if key not in {'checks', 'workers'}}
    projection['checks'] = len(report['checks'])
    projection['workers'] = [{**{key: value for key, value in worker.items() if key != 'checks'},
        'checks': len(worker['checks'])} for worker in report['workers']]
    print('TEST03_REGISTRATION_REPORT=' + json.dumps(projection, sort_keys=True))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
