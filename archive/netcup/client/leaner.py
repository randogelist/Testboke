#!/usr/bin/env python3
"""Run the pinned Testboke Leaner through public API requests on Netcup only.

No GitHub access, publisher trigger, root API call or Lean execution occurs here.
Publication is a background consequence of the API's matched dual-pass lock.
"""
import copy
import datetime
import hashlib
import json
import os
import pwd
import re
import socket
import stat
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
API_ORIGIN = 'http://127.0.0.1:19436'
WIRE = 'system-joint-dummy-api-v1'
REPOSITORY = 'randogelist/Testboke'
TARGET = 'CASE016'
SOURCE_PATH = 'Mathlib/Combinatorics/SimpleGraph/Cayley.lean'
MAX_RESPONSE = 4 * 1024 * 1024
HEX40 = re.compile(r'[0-9a-f]{40}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z')
EVENTS = {
    'success_lock_sequence': 'DUMMY_SUCCESS_LOCK_SNAPPED',
    'terminal_sequence': 'DUMMY_SUCCESS_SNAP_SIMULATED',
    'artifact_stored_sequence': 'DUMMY_ARTIFACT_STORED',
    'publication_queued_sequence': 'DUMMY_PUBLICATION_QUEUED',
    'published_sequence': 'DUMMY_GITHUB_TEST_PUBLISHED',
}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def digest(raw):
    if isinstance(raw, str):
        raw = raw.encode('utf-8')
    return 'sha256:' + hashlib.sha256(raw).hexdigest()


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('duplicate JSON key')
        value[key] = item
    return value


class CheckFailure(Exception):
    """Only fixed check identifiers are emitted, never response bodies."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def token_file():
    path = os.environ.get('API_TOKEN_FILE', '/opt/spinal-dummy-lab/secrets/api_token')
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid not in {0, os.getuid()}:
            raise CheckFailure('api_token_file_owner_or_type')
        raw = stream.read(4097).strip()
    if not re.fullmatch(rb'[0-9a-f]{64}', raw):
        raise CheckFailure('api_token_format')
    return raw.decode('ascii')


def atomic_report(path, report):
    if not path.is_absolute() or path.is_symlink():
        raise CheckFailure('report_path')
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(json.dumps(report, indent=2).encode('utf-8') + b'\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Leaner:
    def __init__(self, token, report):
        self.token = token
        self.report = report
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.last_status_shape = {}
        self.passed_names = set()

    def check(self, name, condition):
        self.report['check_evaluations'] += 1
        if condition and name in self.passed_names:
            return
        self.report['checks'].append({'check': name, 'passed': bool(condition)})
        if not condition:
            raise CheckFailure(name)
        self.passed_names.add(name)

    def http(self, method, path, body=None):
        allowed = ((method == 'POST' and path in {'/api/v1/reset_target', '/api/v1/feed'}) or
                   (method == 'GET' and re.fullmatch(r'/api/v1/status/[A-Za-z0-9._:-]{1,128}', path)))
        self.check('public_worker_route_only', bool(allowed))
        headers = {'Authorization': 'Bearer ' + self.token, 'Accept': 'application/json'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(API_ORIGIN + path,
                                         data=canonical(body) if body is not None else None,
                                         headers=headers, method=method)
        self.report['http_requests'] += 1
        try:
            response = self.opener.open(request, timeout=4)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read(MAX_RESPONSE + 1)
            code = response.status
        self.check('bounded_json_response', len(raw) <= MAX_RESPONSE)
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
        self.check('response_object', isinstance(value, dict))
        return code, value

    def record(self, phase, request=None, response=None):
        entry = {'sequence': len(self.report['transcript']) + 1, 'phase': phase, 'observed_at': now()}
        if request:
            entry['request'] = {key: request[key] for key in
                                ['request_id', 'registration_id', 'workspace_epoch', 'source_revision',
                                 'source_sha256', 'submission_index', 'target_id', 'mode'] if key in request}
            if 'patch' in request:
                entry['request']['patch'] = {key: request['patch'][key] for key in
                                             ['path', 'start_line', 'line_count', 'replacement_sha256',
                                              'expected_result_sha256']}
                entry['request']['microgoal_ids'] = [item['id'] for item in request['microgoals']]
            entry['request']['canonical_sha256'] = digest(canonical(request))
        if response:
            entry['response'] = {key: response[key] for key in
                                 ['request_id', 'request_state', 'registration_id', 'workspace_epoch',
                                  'source_revision', 'source_sha256', 'attempt_id', 'state',
                                  'status_processing_sequence'] if key in response}
            attempt = response.get('attempt') or {}
            entry['response'].update(attempt_state=attempt.get('state'), outcome=attempt.get('outcome'),
                                     success_lock_state=(response.get('success_lock') or {}).get('state'),
                                     artifact_state=(response.get('artifact') or {}).get('state'),
                                     publication_state=(response.get('publication') or {}).get('state'))
        self.report['transcript'].append(entry)

    def status(self, request_id):
        code, value = self.http('GET', '/api/v1/status/' + request_id)
        self.check('status_http_200', code == 200)
        self.check('status_request_identity', value.get('request_id') == request_id)
        shape = ((value.get('attempt') or {}).get('state'),
                 (value.get('attempt') or {}).get('outcome'),
                 (value.get('success_lock') or {}).get('state'),
                 (value.get('artifact') or {}).get('state'),
                 (value.get('publication') or {}).get('state'))
        if self.last_status_shape.get(request_id) != shape:
            self.record('STATUS', response=value)
            self.last_status_shape[request_id] = shape
        return value

    def wait_attempt(self, request_id):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            status = self.status(request_id)
            attempt = status.get('attempt') or {}
            if attempt.get('state') == 'BLOCKED':
                raise CheckFailure('compiler_attempt_blocked')
            if attempt.get('state') == 'FINISHED':
                return status
            time.sleep(0.1)
        raise CheckFailure('compiler_attempt_deadline')

    def simulation(self, value, label):
        self.check(label + '_simulation_only', value.get('simulation') is True and
                   value.get('lean_executed') is False and value.get('proof_verified') is False)


def feed_body(run_id, fixture, registration, batch):
    return {'wire_version': WIRE, 'request_id': run_id + '-feed-' + str(batch['sequence']),
            'registration_id': registration['registration_id'],
            'workspace_epoch': registration['workspace_epoch'],
            'source_revision': batch['sequence'] - 1,
            'source_sha256': 'sha256:' + batch['expected_before_source_sha256'],
            'submission_index': batch['sequence'],
            'patch': {'path': fixture['source_path'], 'start_line': batch['line_start_1based'],
                      'line_count': 25, 'replacement_utf8': batch['replacement_utf8'],
                      'replacement_sha256': 'sha256:' + batch['replacement_sha256'],
                      'expected_result_sha256': 'sha256:' + batch['expected_after_source_sha256']},
            'microgoals': [{'id': 'M1', 'goal': 'Submit the next exact 25-line Lean fixture window.'},
                          {'id': 'M2', 'goal': 'Observe both compiler results for this source revision.'},
                          {'id': 'M3', 'goal': 'Close CASE016 and observe automatic test-branch publication.'}]}


def run(leaner, testcase, fixture_raw):
    report = leaner.report
    fixture = json.loads(fixture_raw, object_pairs_hook=unique_object)
    base, provider = report['testboke_base_commit'], report['source_revision']
    leaner.check('exact_provider_and_consumer_pins',
                 isinstance(base, str) and HEX40.fullmatch(base) is not None and
                 isinstance(provider, str) and HEX40.fullmatch(provider) is not None and
                 testcase.get('provider_commit') == provider)
    leaner.check('fixed_test_profile', testcase.get('profile') == WIRE and
                 testcase.get('target_id') == TARGET and testcase.get('api_origin') == API_ORIGIN and
                 testcase.get('publication', {}).get('repository') == REPOSITORY)
    leaner.check('fixture_hash', hashlib.sha256(fixture_raw).hexdigest() == testcase.get('fixture_sha256'))
    batches = fixture['batches']
    leaner.check('twelve_balanced_25_line_batches', len(batches) == 12 and
                 [item['sequence'] for item in batches] == list(range(1, 13)) and
                 [item['intentional_class'] for item in batches] == ['WRONG', 'CORRECT'] * 6 and
                 all(item['line_count'] == 25 and item['replacement_utf8'].count('\n') == 25 and
                     digest(item['replacement_utf8']) == 'sha256:' + item['replacement_sha256'] for item in batches))
    leaner.check('fixture_case_path', fixture['source_path'] == SOURCE_PATH and fixture['source_case'] == TARGET)
    report['fixture_sha256'] = digest(fixture_raw)
    request = {'wire_version': WIRE, 'request_id': report['run_id'] + '-register',
               'target_id': TARGET, 'mode': 'DUMMY', 'leaner': {'prompt_id': report['prompt_id']},
               'publication': {'repository': REPOSITORY, 'base_branch': 'main', 'base_commit': base}}
    code, registration = leaner.http('POST', '/api/v1/reset_target', request)
    leaner.check('registration_created_and_armed', code == 201 and registration.get('state') == 'DUMMY_ARMED')
    leaner.simulation(registration, 'registration')
    registration_id = registration.get('registration_id')
    leaner.check('registration_uuid', isinstance(registration_id, str) and UUID.fullmatch(registration_id) is not None)
    branch = 'test/case016-' + registration_id
    identity = {'schema': 'dummy-leaner-registration-v1', 'registration_id': registration_id,
                'prompt_id': report['prompt_id'], 'worker_id': 'netcup-dummy-compiler-pair-v1',
                'target_id': TARGET, 'repository': REPOSITORY, 'base_branch': 'main',
                'base_commit': base, 'branch': branch, 'provider_commit': provider}
    expected_leaner = {'prompt_id': report['prompt_id'], 'worker_id': identity['worker_id'],
                      'registration_binding_sha256': digest(canonical(identity)), 'identity': identity}
    leaner.check('prompt_worker_registration_binding', registration.get('leaner') == expected_leaner)
    expected_publication = {'repository': REPOSITORY, 'base_branch': 'main', 'base_commit': base,
                            'branch': branch, 'provider_commit': provider, 'state': 'WAITING_LOCK'}
    leaner.check('frozen_publication_destination', registration.get('publication') == expected_publication)
    leaner.check('registration_baseline', registration.get('workspace_epoch') == 1 and
                 registration.get('source_revision') == 0 and
                 registration.get('source_sha256') == 'sha256:' + fixture['baseline_sha256'])
    report.update(registration_id=registration_id, registration_request_id=request['request_id'],
                  registration_binding_sha256=expected_leaner['registration_binding_sha256'],
                  leaner=expected_leaner)
    leaner.record('RESET_TARGET', request, registration)
    replay_code, replay = leaner.http('POST', '/api/v1/reset_target', request)
    leaner.check('registration_replay_is_original', replay_code == code and replay == registration)
    report['observed_attempts'] = []
    final_request = final_acceptance = final_status = None
    for batch in batches:
        sequence = batch['sequence']
        body = feed_body(report['run_id'], fixture, registration, batch)
        code, accepted = leaner.http('POST', '/api/v1/feed', body)
        leaner.check('feed_' + str(sequence) + '_accepted', code == 202 and
                     accepted.get('source_revision') == sequence and
                     accepted.get('source_sha256') == 'sha256:' + batch['expected_after_source_sha256'])
        leaner.record('FEED', body, accepted)
        if sequence == 12:
            # No HTTP request is made during this interval. Compiler locking,
            # storage and publication workers remain independent of STATUS.
            report['final_no_poll_seconds'] = 2
            time.sleep(2)
        status = leaner.wait_attempt(body['request_id'])
        leaner.simulation(status, 'attempt_' + str(sequence))
        attempt = status.get('attempt') or {}
        expected_outcome = 'PASS' if sequence == 12 else 'FAIL'
        leaner.check('attempt_' + str(sequence) + '_identity_and_outcome',
                     attempt.get('attempt_id') == accepted.get('attempt_id') and
                     attempt.get('registration_id') == registration_id and
                     attempt.get('workspace_epoch') == 1 and attempt.get('source_revision') == sequence and
                     attempt.get('source_sha256') == 'sha256:' + batch['expected_after_source_sha256'] and
                     attempt.get('outcome') == expected_outcome)
        results = attempt.get('compiler_results') or {}
        leaner.check('attempt_' + str(sequence) + '_matched_compiler_pair',
                     set(results) == {'compiler_1', 'compiler_2'} and all(
                         item.get('attempt_id') == attempt['attempt_id'] and
                         item.get('source_sha256') == attempt['source_sha256'] and
                         item.get('outcome') in {'PASS', 'FAIL'} for item in results.values()) and
                     (all(item['outcome'] == 'PASS' for item in results.values()) == (sequence == 12)))
        tails = [attempt.get('compiler_1_tail'), attempt.get('compiler_2_tail')]
        leaner.check('attempt_' + str(sequence) + '_bounded_compiler_tails', all(
            isinstance(tail, list) and len(tail) <= 15 and all(isinstance(line, str) and
            len(line) <= 2000 and '\n' not in line and '\r' not in line for line in tail) for tail in tails))
        lock = status.get('success_lock') or {}
        leaner.check('attempt_' + str(sequence) + '_lock_state', lock.get('state') ==
                     ('SNAPPED' if sequence == 12 else 'OPEN'))
        if sequence < 12:
            leaner.check('attempt_' + str(sequence) + '_unpublished', status.get('github_published') is False and
                         (status.get('publication') or {}).get('state') == 'WAITING_LOCK' and
                         status.get('artifact') is None)
        report['observed_attempts'].append({
            'submission_index': sequence, 'intentional_class': batch['intentional_class'],
            'request_id': body['request_id'], 'attempt_id': attempt['attempt_id'],
            'source_revision': attempt['source_revision'], 'source_sha256': attempt['source_sha256'],
            'outcome': attempt['outcome'], 'compiler_results': results,
            'compiler_1_tail': tails[0], 'compiler_2_tail': tails[1], 'success_lock_state': lock['state']})
        if sequence == 12:
            final_request, final_acceptance, final_status = body, accepted, status
    leaner.check('eleven_failures_then_dual_pass',
                 [item['outcome'] for item in report['observed_attempts']] == ['FAIL'] * 11 + ['PASS'])
    leaner.check('final_source_restored', final_status['attempt']['source_sha256'] ==
                 'sha256:' + fixture['final_source_sha256'])
    deadline = time.monotonic() + 180
    while (final_status.get('publication') or {}).get('state') != 'PUBLISHED':
        if (final_status.get('publication') or {}).get('state') == 'BLOCKED':
            raise CheckFailure('automatic_publication_blocked')
        if time.monotonic() >= deadline:
            raise CheckFailure('automatic_publication_deadline')
        time.sleep(0.25)
        final_status = leaner.status(final_request['request_id'])
    verify_publication(leaner, final_status, expected_publication)
    report['success_lock'] = copy.deepcopy(final_status['success_lock'])
    report['artifact'] = copy.deepcopy(final_status['artifact'])
    report['publication'] = copy.deepcopy(final_status['publication'])
    report['final_request_id'] = final_request['request_id']
    report['github_published'] = True
    replay_code, replay = leaner.http('POST', '/api/v1/feed', final_request)
    leaner.check('published_feed_replay_is_original', replay_code == 202 and replay == final_acceptance)
    repeated = leaner.status(final_request['request_id'])
    verify_publication(leaner, repeated, expected_publication)
    leaner.check('replay_keeps_lock_artifact_publication',
                 repeated.get('success_lock') == report['success_lock'] and
                 repeated.get('artifact') == report['artifact'] and
                 repeated.get('publication') == report['publication'])
    earlier = leaner.status(report['observed_attempts'][0]['request_id'])
    leaner.check('historical_failed_attempt_not_promoted',
                 earlier.get('success_lock', {}).get('state') == 'OPEN' and
                 earlier.get('publication', {}).get('state') == 'WAITING_LOCK' and
                 earlier.get('github_published') is False and earlier.get('artifact') is None)
    report['status'] = 'PASS'
    report['e2e_pass'] = True


def verify_publication(leaner, status, expected):
    publication, artifact, lock = status.get('publication') or {}, status.get('artifact') or {}, status.get('success_lock') or {}
    attempt = status.get('attempt') or {}
    leaner.simulation(status, 'publication')
    leaner.check('published_flag_and_state', publication.get('state') == 'PUBLISHED' and
                 status.get('github_published') is True)
    leaner.check('publication_frozen_destination', all(publication.get(key) == expected[key] for key in
                 ['repository', 'base_branch', 'base_commit', 'branch', 'provider_commit']))
    leaner.check('publication_attempt_and_digest', publication.get('publication_id') == attempt.get('attempt_id') and
                 isinstance(publication.get('payload_sha256'), str) and
                 re.fullmatch(r'sha256:[0-9a-f]{64}', publication['payload_sha256']) is not None)
    leaner.check('stored_dummy_snapshot', artifact.get('state') == 'STORED' and
                 artifact.get('attempt_id') == attempt.get('attempt_id') and
                 artifact.get('classification') == 'DUMMY' and artifact.get('certified') is False and
                 artifact.get('eligible_for_supply') is False and
                 all(isinstance(artifact.get(key), str) and HEX64.fullmatch(artifact[key]) for key in
                     ['artifact_id', 'object_sha256']))
    leaner.check('published_lock_bound', lock.get('state') == 'SNAPPED' and all(
        lock.get(key) == attempt.get(key) for key in
        ['registration_id', 'workspace_epoch', 'source_revision', 'source_sha256', 'attempt_id']) and
        lock.get('compiler_results') == attempt.get('compiler_results'))
    receipt = publication.get('receipt') or {}
    leaner.check('publisher_readback_receipt', set(receipt) ==
                 {'repository', 'branch', 'base_commit', 'commit_sha', 'tree_sha', 'source_sha256',
                  'artifact_id', 'readback_verified'} and receipt.get('readback_verified') is True and
                 all(receipt.get(key) == expected[key] for key in ['repository', 'branch', 'base_commit']) and
                 receipt.get('source_sha256') == attempt.get('source_sha256') and
                 receipt.get('artifact_id') == artifact.get('artifact_id') and
                 all(isinstance(receipt.get(key), str) and HEX40.fullmatch(receipt[key]) for key in
                     ['commit_sha', 'tree_sha']))
    events = status.get('events') or []
    chronology = {'ordering_domain': status.get('ordering_domain')}
    for key, event_name in EVENTS.items():
        matches = [event for event in events if event.get('event') == event_name and
                   event.get('attempt_id') == attempt.get('attempt_id')]
        leaner.check('single_' + key, len(matches) == 1 and type(matches[0].get('sequence')) is int)
        chronology[key] = matches[0]['sequence']
    sequence = [chronology[key] for key in EVENTS]
    leaner.check('lock_storage_publication_chronology', all(first < second for first, second in zip(sequence, sequence[1:])))
    prior = leaner.report.get('chronology')
    leaner.check('chronology_stable', prior is None or prior == chronology)
    leaner.report['chronology'] = chronology


def main():
    if (socket.gethostname().split('.')[0] != 'v2202607376101477840' or
            (os.getuid() != 0 and pwd.getpwuid(os.getuid()).pw_name != 'spinal-runner')):
        raise SystemExit('TESTBOKE_REFUSED: authorized Netcup operator required')
    nonce = uuid.uuid4().hex
    report = {'schema': 'testboke-e2e-report-v1', 'test_id': 'TESTBOKE-CASE016-AUTOMATIC-PUBLICATION',
              'run_id': 'testboke-' + nonce, 'prompt_id': 'gpt-testboke-' + nonce,
              'status': 'RUNNING', 'started_at': now(), 'checks': [], 'check_evaluations': 0,
              'transcript': [], 'http_requests': 0,
              'source_revision': os.environ.get('TESTBOKE_PROVIDER_COMMIT'),
              'testboke_base_commit': os.environ.get('TESTBOKE_BASE_COMMIT'),
              'simulation': True, 'lean_executed': False, 'proof_verified': False,
              'real_success_snap': False, 'binary_published': False, 'github_published': False,
              'e2e_pass': False, 'client_github_access': False, 'publisher_trigger_requested': False,
              'scope': 'Real API/storage/GitHub test publication; simulated compiler checks and no Lean certification.'}
    destination = os.environ.get('TESTBOKE_REPORT_PATH')
    try:
        if not destination:
            raise CheckFailure('report_path_required')
        testcase = json.loads((ROOT/'testcase.json').read_text(), object_pairs_hook=unique_object)
        fixture = (ROOT/'fixture/fixture.json').read_bytes()
        run(Leaner(token_file(), report), testcase, fixture)
    except CheckFailure as error:
        report['status'] = 'FAIL'
        report['failure'] = {'kind': 'CHECK_FAILED', 'check': str(error)}
    except Exception as error:
        report['status'] = 'FAIL'
        report['failure'] = {'kind': 'HARNESS_OBSTRUCTION', 'exception_type': type(error).__name__}
    report['finished_at'] = now()
    report['checks_passed'] = sum(check['passed'] for check in report['checks'])
    try:
        if not destination:
            raise CheckFailure('report_path_required')
        atomic_report(Path(destination), report)
    except Exception:
        report['status'] = 'FAIL'
        report['e2e_pass'] = False
        report['failure'] = {'kind': 'REPORT_WRITE_FAILED'}
    print('TESTBOKE_E2E_REPORT=' + json.dumps(report, sort_keys=True))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
