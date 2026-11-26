#!/usr/bin/env python3
"""Observe the real Lean binary testcase through the public API on Netcup.

The client never invokes Lean, accesses GitHub or requests publication. Compilation,
packaging, fresh binary import and publication are autonomous manager operations.
"""
import argparse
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
API_ORIGIN = 'http://127.0.0.1:19450'
WIRE = 'testboke-real-lean-binary-v1'
SOURCE_PATH = 'Mathlib/Combinatorics/SimpleGraph/Cayley.lean'
HEX40 = re.compile(r'[0-9a-f]{40}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
DIGEST = re.compile(r'sha256:[0-9a-f]{64}\Z')
UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z')
MAX_RESPONSE = 8 * 1024 * 1024


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def digest(value):
    return 'sha256:' + hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


class CheckFailure(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_token():
    path = Path(os.environ.get('API_TOKEN_FILE', '/opt/spinal-test02/secrets/api_token'))
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid not in {0, os.getuid()}:
            raise CheckFailure('api_token_file_owner_type')
        token = stream.read(4097).strip()
    if not re.fullmatch(rb'[0-9a-f]{64}', token):
        raise CheckFailure('api_token_format')
    return token.decode('ascii')


def save_report(path, value):
    if not path.is_absolute() or path.is_symlink():
        raise CheckFailure('report_path')
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(json.dumps(value, indent=2).encode() + b'\n')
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
        self.passed = set()
        self.last_shape = {}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def check(self, name, condition):
        self.report['check_evaluations'] += 1
        if condition and name in self.passed:
            return
        self.report['checks'].append({'check': name, 'passed': bool(condition)})
        if not condition:
            raise CheckFailure(name)
        self.passed.add(name)

    def http(self, method, path, body=None):
        if self.report.get('read_only'):
            self.check('history_read_only_status', method == 'GET' and body is None)
        allowed = (method == 'POST' and path in {'/api/v1/reset_target', '/api/v1/feed'}) or (
            method == 'GET' and re.fullmatch(r'/api/v1/status/[A-Za-z0-9._:-]{1,128}', path))
        self.check('only_three_public_worker_operations', bool(allowed))
        headers = {'Authorization': 'Bearer ' + self.token, 'Accept': 'application/json'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(API_ORIGIN + path,
            data=None if body is None else canonical(body), headers=headers, method=method)
        self.report['http_requests'] += 1
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read(MAX_RESPONSE + 1)
            code = response.status
        self.check('bounded_response', len(raw) <= MAX_RESPONSE)
        value = json.loads(raw, object_pairs_hook=unique_object)
        self.check('response_object', isinstance(value, dict))
        return code, value

    def record(self, phase, request=None, response=None):
        value = {'sequence': len(self.report['transcript']) + 1, 'phase': phase, 'observed_at': now()}
        if request:
            value['request'] = {k: request[k] for k in ['request_id', 'registration_id',
                'source_revision', 'source_sha256', 'workspace_epoch', 'submission_index'] if k in request}
            value['request']['canonical_sha256'] = digest(canonical(request))
            if 'patch' in request:
                value['request']['patch'] = {k: request['patch'][k] for k in
                    ['path', 'start_line', 'line_count', 'replacement_sha256', 'expected_result_sha256']}
                value['request']['microgoal_ids'] = [g['id'] for g in request['microgoals']]
        if response:
            value['response'] = {k: response[k] for k in ['request_id', 'registration_id',
                'attempt_id', 'source_revision', 'source_sha256', 'state', 'status_processing_sequence'] if k in response}
            value['response'].update(attempt_state=(response.get('attempt') or {}).get('state'),
                outcome=(response.get('attempt') or {}).get('outcome'),
                success_lock_state=(response.get('success_lock') or {}).get('state'),
                publication_state=(response.get('publication') or {}).get('state'))
        self.report['transcript'].append(value)

    def status(self, request_id):
        code, value = self.http('GET', '/api/v1/status/' + request_id)
        self.check('status_http_200', code == 200)
        self.check('status_request_identity', value.get('request_id') == request_id)
        shape = (value.get('state'), (value.get('attempt') or {}).get('state'),
            (value.get('attempt') or {}).get('outcome'), (value.get('publication') or {}).get('state'))
        if self.last_shape.get(request_id) != shape:
            self.record('STATUS', response=value)
            self.last_shape[request_id] = shape
        return value

    def wait_attempt(self, request_id, initial=None):
        deadline = time.monotonic() + 180
        value = initial
        while time.monotonic() < deadline:
            if value is None:
                value = self.status(request_id)
            if (value.get('attempt') or {}).get('state') in {'FINISHED', 'BLOCKED'}:
                return value
            time.sleep(0.25)
            value = None
        raise CheckFailure('compiler_attempt_deadline')


def feed_body(run_id, fixture, registration, batch):
    return {'wire_version': WIRE, 'request_id': run_id + '-feed-' + str(batch['sequence']),
        'registration_id': registration['registration_id'], 'workspace_epoch': registration['workspace_epoch'],
        'source_revision': batch['sequence'] - 1,
        'source_sha256': 'sha256:' + batch['expected_before_source_sha256'],
        'submission_index': batch['sequence'],
        'patch': {'path': SOURCE_PATH, 'start_line': batch['line_start_1based'], 'line_count': 25,
            'replacement_utf8': batch['replacement_utf8'],
            'replacement_sha256': 'sha256:' + batch['replacement_sha256'],
            'expected_result_sha256': 'sha256:' + batch['expected_after_source_sha256']},
        'microgoals': [
            {'id': 'M1', 'goal': 'Submit the next exact 25-line candidate window.'},
            {'id': 'M2', 'goal': 'Observe both real Lean compile and target-audit results.'},
            {'id': 'M3', 'goal': 'Close CASE016 and observe identical binary publication.'}]}


def registration_value(status):
    return status.get('registration') or status


def run(leaner, testcase, raw_fixture):
    report = leaner.report
    fixture = json.loads(raw_fixture, object_pairs_hook=unique_object)
    base, provider = report['testboke_base_commit'], report['source_revision']
    leaner.check('source_pins_and_execution_enabled', bool(HEX40.fullmatch(base or '')) and
        bool(HEX40.fullmatch(provider or '')) and testcase.get('provider_commit') == provider and
        testcase.get('execution_enabled') is True)
    leaner.check('profile_and_destination', testcase.get('profile') == WIRE and
        testcase.get('mode') == 'REAL_LEAN_TEST' and testcase.get('api_origin') == API_ORIGIN and
        testcase.get('target_id') == 'CASE016' and testcase.get('publication', {}).get('repository') == 'randogelist/Testboke')
    leaner.check('fixture_hash', hashlib.sha256(raw_fixture).hexdigest() == testcase['fixture_sha256'])
    batches = fixture['batches']
    leaner.check('twelve_balanced_batches', len(batches) == 12 and
        [b['sequence'] for b in batches] == list(range(1, 13)) and
        [b['intentional_class'] for b in batches] == ['WRONG', 'CORRECT'] * 6 and all(
        b['line_count'] == 25 and b['replacement_utf8'].count('\n') == 25 and
        digest(b['replacement_utf8']) == 'sha256:' + b['replacement_sha256'] for b in batches))
    autonomy = testcase['autonomy']
    leaner.check('fixed_autonomy_bounds', autonomy == {'no_poll_seconds': 120,
        'deadline_seconds': 600, 'recovery_deadline_seconds': 180})
    request = {'wire_version': WIRE, 'request_id': report['run_id'] + '-register', 'target_id': 'CASE016',
        'mode': 'REAL_LEAN_TEST', 'leaner': {'prompt_id': report['prompt_id']},
        'publication': {'repository': 'randogelist/Testboke', 'base_branch': 'main', 'base_commit': base},
        'autonomy': autonomy}
    code, accepted_registration = leaner.http('POST', '/api/v1/reset_target', request)
    leaner.check('registration_accepted', code in {201, 202} and
        accepted_registration.get('state') in {'REGISTERING', 'ARMED'})
    leaner.record('RESET_TARGET', request, accepted_registration)
    repeat_code, repeated_registration = leaner.http('POST', '/api/v1/reset_target', request)
    leaner.check('registration_replay_is_original', repeat_code == code and repeated_registration == accepted_registration)
    registration = accepted_registration
    deadline = time.monotonic() + 180
    while registration.get('state') != 'ARMED':
        if time.monotonic() >= deadline:
            raise CheckFailure('registration_arming_deadline')
        value = leaner.status(request['request_id'])
        registration = registration_value(value)
        if registration.get('state') in {'BLOCKED', 'REGISTRATION_BLOCKED'} or value.get('state') in {'BLOCKED', 'REGISTRATION_BLOCKED'}:
            raise CheckFailure('registration_blocked')
        if registration.get('state') != 'ARMED':
            time.sleep(0.25)
    registration_id = registration.get('registration_id')
    leaner.check('registration_uuid', bool(UUID.fullmatch(registration_id or '')))
    branch = 'test/binary-case016-' + registration_id
    plan = registration.get('publication') or {}
    leaner.check('frozen_publication_plan', all(plan.get(k) == v for k, v in {
        'repository': 'randogelist/Testboke', 'base_branch': 'main', 'base_commit': base,
        'branch': branch, 'provider_commit': provider}.items()))
    identity = (registration.get('leaner') or {}).get('identity') or {}
    binding_hash = (registration.get('leaner') or {}).get('registration_binding_sha256')
    leaner.check('registration_identity_digest', bool(identity) and digest(canonical(identity)) == binding_hash)
    leaner.check('prompt_registration_binding', identity.get('prompt_id') == report['prompt_id'] and
        identity.get('registration_id') == registration_id and identity.get('base_commit') == base and
        identity.get('provider_commit') == provider and identity.get('branch') == branch)
    leaner.check('registration_source_baseline', registration.get('workspace_epoch') == 1 and
        registration.get('source_revision') == 0 and registration.get('source_sha256') == 'sha256:' + fixture['baseline_sha256'])
    report.update(registration_id=registration_id, registration_binding_sha256=binding_hash,
        registration_request_id=request['request_id'], registration=copy.deepcopy(registration))
    expected_plan = {key: plan[key] for key in ['repository', 'base_branch', 'base_commit', 'branch', 'provider_commit']}
    final_request = final_acceptance = final_status = first_final_status = None
    publication_deadline = None
    for batch in batches:
        number = batch['sequence']
        body = feed_body(report['run_id'], fixture, registration, batch)
        code, accepted = leaner.http('POST', '/api/v1/feed', body)
        leaner.record('FEED', body, accepted)
        leaner.check('feed_' + str(number) + '_accepted', code == 202 and
            accepted.get('source_revision') == number and
            accepted.get('source_sha256') == 'sha256:' + batch['expected_after_source_sha256'])
        if number == 12:
            publication_deadline = time.monotonic() + autonomy['deadline_seconds']
            report['final_no_poll_seconds'] = autonomy['no_poll_seconds']
            report['http_requests_before_no_poll'] = report['http_requests']
            time.sleep(autonomy['no_poll_seconds'])
            leaner.check('no_requests_during_registered_interval',
                report['http_requests'] == report['http_requests_before_no_poll'])
            first_final_status = leaner.status(body['request_id'])
        status = leaner.wait_attempt(body['request_id'], first_final_status if number == 12 else None)
        attempt = status.get('attempt') or {}
        results = attempt.get('compiler_results') or {}
        tails = [attempt.get('compiler_1_tail'), attempt.get('compiler_2_tail')]
        # Persist observations before assertions: unexpected early passes are evidence.
        observed = {'submission_index': number, 'intentional_class': batch['intentional_class'],
            'request_id': body['request_id'], 'attempt_id': attempt.get('attempt_id'),
            'source_revision': attempt.get('source_revision'), 'source_sha256': attempt.get('source_sha256'),
            'outcome': attempt.get('outcome'), 'state': attempt.get('state'),
            'compiler_results': copy.deepcopy(results), 'compiler_1_tail': tails[0], 'compiler_2_tail': tails[1],
            'success_lock_state': (status.get('success_lock') or {}).get('state')}
        report['observed_attempts'].append(observed)
        if any(item.get('lean_executed') is True and item.get('simulation') is False for item in results.values()):
            report['lean_executed'] = True
        leaner.check('attempt_' + str(number) + '_finished_real_execution',
            attempt.get('state') == 'FINISHED' and status.get('simulation') is False and
            status.get('lean_executed') is True)
        leaner.check('attempt_' + str(number) + '_source_binding',
            attempt.get('attempt_id') == accepted.get('attempt_id') and
            attempt.get('registration_id') == registration_id and attempt.get('workspace_epoch') == 1 and
            attempt.get('source_revision') == number and
            attempt.get('source_sha256') == 'sha256:' + batch['expected_after_source_sha256'])
        leaner.check('attempt_' + str(number) + '_compiler_pair_present', set(results) == {'compiler_1', 'compiler_2'})
        for name, item in results.items():
            bound = item.get('binding') or item
            leaner.check('attempt_' + str(number) + '_' + name + '_bound',
                bound.get('attempt_id') == attempt['attempt_id'] and
                bound.get('source_sha256') == attempt['source_sha256'] and
                item.get('outcome') in {'PASS', 'FAIL'} and type(item.get('exit_code')) is int)
        leaner.check('attempt_' + str(number) + '_bounded_real_tails', all(
            isinstance(tail, list) and len(tail) <= 15 and all(isinstance(line, str) and
            len(line) <= 4000 and '\n' not in line and '\r' not in line for line in tail) for tail in tails))
        both_pass = all(item['outcome'] == 'PASS' for item in results.values())
        if number < 12:
            leaner.check('attempt_' + str(number) + '_fault_fixture_did_not_close',
                not both_pass and attempt.get('outcome') == 'FAIL' and
                (status.get('success_lock') or {}).get('state') == 'OPEN')
            leaner.check('attempt_' + str(number) + '_unpublished', status.get('artifact') is None and
                status.get('github_published') is False)
        else:
            leaner.check('final_both_audited_pass', both_pass and attempt.get('outcome') == 'PASS' and
                all(item['exit_code'] == 0 for item in results.values()))
            final_request, final_acceptance, final_status = body, accepted, status
    while (final_status.get('publication') or {}).get('state') != 'PUBLISHED':
        if (final_status.get('publication') or {}).get('state') == 'BLOCKED':
            raise CheckFailure('automatic_publication_blocked')
        if time.monotonic() >= publication_deadline:
            raise CheckFailure('automatic_publication_deadline')
        time.sleep(0.25)
        final_status = leaner.status(final_request['request_id'])
    verify_publication(leaner, final_status, expected_plan)
    report.update(success_lock=copy.deepcopy(final_status['success_lock']),
        artifact=copy.deepcopy(final_status['artifact']), reuse_receipt=copy.deepcopy(final_status['reuse_receipt']),
        publication=copy.deepcopy(final_status['publication']), autonomy=copy.deepcopy(final_status['autonomy']),
        final_request_id=final_request['request_id'], lean_executed=True, compiled_binary_observed=True,
        binary_published=True, github_published=True)
    leaner.check('autonomy_completed_before_first_post_final_status',
        final_status['autonomy'].get('verdict') == 'ESTABLISHED' and
        type(final_status['autonomy'].get('published_sequence')) is int and
        type(final_status['autonomy'].get('first_status_arrival_after_final_feed_sequence')) is int and
        final_status['autonomy']['published_sequence'] <
        final_status['autonomy']['first_status_arrival_after_final_feed_sequence'])
    repeat_code, repeat = leaner.http('POST', '/api/v1/feed', final_request)
    leaner.check('final_feed_replay_is_original', repeat_code == 202 and repeat == final_acceptance)
    repeated = leaner.status(final_request['request_id'])
    verify_publication(leaner, repeated, expected_plan)
    leaner.check('replay_preserves_lock_binary_commit', all(repeated.get(k) == report[k] for k in
        ['success_lock', 'artifact', 'reuse_receipt', 'publication', 'autonomy']))
    historical = leaner.status(report['observed_attempts'][0]['request_id'])
    leaner.check('historical_failure_not_promoted', (historical.get('attempt') or {}).get('outcome') == 'FAIL' and
        (historical.get('success_lock') or {}).get('state') == 'OPEN' and historical.get('artifact') is None and
        historical.get('github_published') is False)
    report.update(status='PASS', e2e_pass=True, completion_signal='TEST02_REAL_BINARY_E2E_PASS')


def verify_publication(leaner, status, expected):
    attempt, lock = status.get('attempt') or {}, status.get('success_lock') or {}
    artifact, publication = status.get('artifact') or {}, status.get('publication') or {}
    reuse = status.get('reuse_receipt') or {}
    leaner.check('real_profile_without_certified_admission', status.get('simulation') is False and
        status.get('lean_executed') is True and status.get('proof_verified') is False and
        status.get('real_success_snap') is False and status.get('certified_admission') is False)
    leaner.check('published_binary_flags', publication.get('state') == 'PUBLISHED' and
        status.get('github_published') is True and status.get('binary_published') is True)
    leaner.check('publication_destination_frozen', all(publication.get(k) == v for k, v in expected.items()))
    binding = lock.get('common_binding') or {}
    registration = leaner.report.get('registration') or {}
    identity = (registration.get('leaner') or {}).get('identity') or {}
    environment = registration.get('environment') or {}
    leaner.check('lock_matches_attempt', lock.get('state') == 'SNAPPED' and
        binding == attempt.get('binding') and bool(binding) and all(binding.get(key) == attempt.get(key)
        for key in ['registration_id', 'attempt_id', 'workspace_epoch', 'source_revision', 'source_sha256']))
    leaner.check('lock_matches_registration', all(binding.get(key) == identity.get(key)
        for key in ['registration_id', 'lease_id', 'lease_generation', 'workspace_epoch',
                    'target_type_sha256', 'environment_sha256', 'dependency_lock_sha256']) and
        binding.get('worker_instance_id') == environment.get('worker_instance_id') and
        binding.get('container_identity') == environment.get('container_identity'))
    leaner.check('immutable_lock_digest', lock.get('success_lock_sha256') ==
        digest(canonical({k: v for k, v in lock.items() if k != 'success_lock_sha256'})))
    results = attempt.get('compiler_results') or {}
    leaner.check('published_compiler_pair', set(results) == {'compiler_1', 'compiler_2'})
    for name, item in results.items():
        audit = item.get('audit') or {}
        leaner.check('published_' + name + '_receipt', item.get('binding') == binding and
            item.get('compiler_id') == name and item.get('outcome') == 'PASS' and
            item.get('exit_code') == 0 and item.get('lean_executed') is True and item.get('simulation') is False and
            item.get('receipt_sha256') == digest(canonical({k: v for k, v in item.items() if k != 'receipt_sha256'})) and
            lock.get(name + '_receipt_sha256') == item.get('receipt_sha256') and
            audit.get('status') == 'PASS' and audit.get('target_is_theorem') is True and
            audit.get('origins_verified') is True and audit.get('consumer_exit_code') == 0 and
            audit.get('target_type_sha256') == binding['target_type_sha256'] and
            audit.get('target_name') == 'SimpleGraph.mulCayley_compl_singleton_one' and
            isinstance(audit.get('axioms'), list) and
            all(x in {'propext', 'Classical.choice', 'Quot.sound'} for x in audit['axioms']))
    inventory = results['compiler_1'].get('output_inventory')
    inventory_sha = digest(canonical(inventory))
    leaner.check('selected_inventory_digest', isinstance(inventory, list) and bool(inventory) and
        results['compiler_1'].get('output_inventory_sha256') == inventory_sha and
        lock.get('selected_output_inventory_sha256') == inventory_sha and
        results['compiler_1'].get('job_id') != results['compiler_2'].get('job_id'))
    leaner.check('stored_unverified_binary', artifact.get('state') == 'STORED' and
        artifact.get('classification') == 'UNVERIFIED' and artifact.get('certified') is False and
        artifact.get('eligible_for_supply') is False and
        bool(HEX64.fullmatch(artifact.get('artifact_id', ''))) and
        bool(HEX64.fullmatch(artifact.get('object_sha256', ''))) and
        type(artifact.get('size_bytes')) is int and 0 < artifact['size_bytes'] <= 20971520 and
        artifact.get('readback_verified') is True and
        artifact.get('success_lock_sha256') == lock['success_lock_sha256'] and
        artifact.get('source_sha256') == binding['source_sha256'] and
        artifact.get('selected_output_inventory_sha256') == inventory_sha)
    manifest = artifact.get('manifest') or {}
    metadata = manifest.get('metadata') or {}
    leaner.check('catalog_manifest_digest', hashlib.sha256(canonical(manifest)).hexdigest() == artifact['artifact_id'] and
        manifest.get('object_sha256') == artifact['object_sha256'] and manifest.get('size_bytes') == artifact['size_bytes'] and
        manifest.get('classification') == 'UNVERIFIED' and all(metadata.get(k) == binding[k] for k in
        ['registration_id', 'attempt_id', 'source_sha256', 'environment_sha256', 'dependency_lock_sha256']) and
        metadata.get('success_lock_sha256') == lock['success_lock_sha256'] and
        metadata.get('selected_output_inventory_sha256') == inventory_sha)
    original = reuse.get('compiler_receipt') or {}
    leaner.check('reuse_receipt_digests', bool(original) and original.get('receipt_sha256') ==
        digest(canonical({k: v for k, v in original.items() if k != 'receipt_sha256'})) and
        reuse.get('reuse_receipt_sha256') == digest(canonical({k: v for k, v in reuse.items() if k != 'reuse_receipt_sha256'})) and
        all(reuse.get(k) == v for k, v in original.items() if k != 'receipt_sha256'))
    leaner.check('fresh_import_receipt', reuse.get('status') == 'PASS' and reuse.get('import_pass') is True and
        reuse.get('lean_executed') is True and reuse.get('simulation') is False and
        reuse.get('target_recompiled') is False and reuse.get('target_rebuilt') is False and
        reuse.get('original_target_source_visible') is False and reuse.get('exit_code') == 0 and
        reuse.get('binding') == binding and all(reuse.get(k) == binding[k] for k in
        ['environment_sha256', 'dependency_lock_sha256', 'target_type_sha256']) and
        reuse.get('artifact_id') == artifact['artifact_id'] and reuse.get('object_sha256') == artifact['object_sha256'] and
        reuse.get('archive_sha256') == 'sha256:' + artifact['object_sha256'] and
        reuse.get('success_lock_sha256') == lock['success_lock_sha256'] and
        reuse.get('imported_inventory') == inventory and reuse.get('imported_inventory_sha256') == inventory_sha)
    receipt = publication.get('receipt') or {}
    leaner.check('remote_publication_receipt', receipt.get('readback_verified') is True and
        receipt.get('binary_readback_verified') is True and receipt.get('binary_size_bytes') == artifact['size_bytes'] and
        all(receipt.get(k) == expected[k] for k in ['repository', 'branch', 'base_commit']) and
        bool(HEX40.fullmatch(receipt.get('commit_sha', ''))) and bool(HEX40.fullmatch(receipt.get('tree_sha', ''))) and
        receipt.get('artifact_id') == artifact['artifact_id'] and
        receipt.get('object_sha256') == artifact['object_sha256'] and
        receipt.get('success_lock_sha256') == lock['success_lock_sha256'] and
        receipt.get('source_sha256') == binding['source_sha256'])
    events = status.get('events') or []
    ordering = {'ordering_domain': status.get('ordering_domain')}
    for key, name in [('lock_sequence', 'SUCCESS_LOCK_SNAPPED'),
                      ('stored_sequence', 'BINARY_STORED'),
                      ('reuse_sequence', 'BINARY_REUSE_VERIFIED'),
                      ('published_sequence', 'GITHUB_BINARY_PUBLISHED')]:
        found = [event for event in events if event.get('event') == name and
            event.get('attempt_id') == attempt.get('attempt_id')]
        leaner.check('single_' + key, len(found) == 1 and type(found[0].get('sequence')) is int)
        ordering[key] = found[0]['sequence']
    leaner.check('lock_store_reuse_publication_order', ordering['lock_sequence'] < ordering['stored_sequence'] <
        ordering['reuse_sequence'] < ordering['published_sequence'])
    prior = leaner.report.get('chronology')
    leaner.check('chronology_stable', prior is None or prior == ordering)
    leaner.report['chronology'] = ordering


def summary(report):
    keys = ['schema', 'test_id', 'status', 'source_revision', 'testboke_base_commit', 'simulation',
        'lean_executed', 'proof_verified', 'real_success_snap', 'certified_admission', 'binary_published',
        'github_published', 'e2e_pass', 'client_github_access', 'publisher_trigger_requested', 'registration_id',
        'registration_binding_sha256', 'success_lock', 'artifact', 'reuse_receipt', 'publication',
        'chronology', 'autonomy', 'compiled_binary_observed', 'completion_signal', 'failure']
    result = {key: report[key] for key in keys if key in report}
    result.update(checks=len(report['checks']), checks_passed=report['checks_passed'])
    result['observed_attempts'] = [{key: item.get(key) for key in
        ['submission_index', 'attempt_id', 'source_sha256', 'outcome', 'state', 'success_lock_state']} |
        {'compiler_1_tail_lines': len(item.get('compiler_1_tail') or []),
         'compiler_2_tail_lines': len(item.get('compiler_2_tail') or [])} for item in report['observed_attempts']]
    return result


def verify_history(path):
    report = {'schema': 'test02-history-report-v1', 'status': 'RUNNING', 'started_at': now(),
        'checks': [], 'check_evaluations': 0, 'transcript': [], 'http_requests': 0,
        'read_only': True, 'mutation_sent': False, 'history_verified': False,
        'source_revision': os.environ.get('TEST02_PROVIDER_COMMIT', os.environ.get('TESTBOKE_PROVIDER_COMMIT')),
        'testboke_base_commit': os.environ.get('TEST02_BASE_COMMIT', os.environ.get('TESTBOKE_BASE_COMMIT'))}
    destination = Path(str(path) + '.history.json')
    try:
        prior = json.loads(path.read_text(), object_pairs_hook=unique_object)
        leaner = Leaner(read_token(), report)
        leaner.check('prior_happy_report_passed', prior.get('status') == 'PASS' and prior.get('e2e_pass') is True)
        leaner.check('history_source_pins', bool(HEX40.fullmatch(report['source_revision'] or '')) and
            bool(HEX40.fullmatch(report['testboke_base_commit'] or '')) and all(prior.get(k) == report[k]
            for k in ['source_revision', 'testboke_base_commit']))
        report.update(registration=prior['registration'], registration_id=prior['registration_id'],
            chronology=prior['chronology'])
        expected = {k: prior['publication'][k] for k in
            ['repository', 'base_branch', 'base_commit', 'branch', 'provider_commit']}
        current = leaner.status(prior['final_request_id'])
        verify_publication(leaner, current, expected)
        leaner.check('durable_publication_exactly_preserved', all(current.get(k) == prior[k] for k in
            ['success_lock', 'artifact', 'reuse_receipt', 'publication', 'autonomy']))
        for old in prior['observed_attempts']:
            historical = leaner.status(old['request_id'])
            attempt = historical.get('attempt') or {}
            leaner.check('historical_attempt_' + str(old['submission_index']) + '_unchanged', all(
                attempt.get(k) == old.get(k) for k in ['attempt_id', 'source_revision', 'source_sha256',
                    'outcome', 'state', 'compiler_results', 'compiler_1_tail', 'compiler_2_tail']))
            if old['submission_index'] < 12:
                leaner.check('historical_attempt_' + str(old['submission_index']) + '_not_promoted',
                    attempt.get('outcome') == 'FAIL' and historical.get('state') == 'FINISHED' and
                    (historical.get('success_lock') or {}).get('state') == 'OPEN' and
                    historical.get('artifact') is None and historical.get('github_published') is False)
        report.update(status='PASS', history_verified=True,
            success_lock_sha256=current['success_lock']['success_lock_sha256'],
            artifact_id=current['artifact']['artifact_id'], object_sha256=current['artifact']['object_sha256'],
            commit_sha=current['publication']['receipt']['commit_sha'])
    except CheckFailure as error:
        report.update(status='FAIL', history_verified=False, failure={'kind': 'CHECK_FAILED', 'check': str(error)})
    except Exception as error:
        report.update(status='FAIL', history_verified=False,
            failure={'kind': 'HARNESS_OBSTRUCTION', 'exception_type': type(error).__name__})
    report['checks_passed'] = sum(check['passed'] for check in report['checks'])
    report['finished_at'] = now()
    try:
        save_report(destination, report)
    except Exception:
        report.update(status='FAIL', history_verified=False, failure={'kind': 'REPORT_WRITE_FAILED'})
    selected = {k: report[k] for k in ['schema', 'status', 'source_revision', 'testboke_base_commit',
        'registration_id', 'success_lock_sha256', 'artifact_id', 'object_sha256', 'commit_sha',
        'history_verified', 'mutation_sent', 'checks_passed', 'failure'] if k in report}
    selected['checks'] = len(report['checks'])
    print('TEST02_HISTORY_REPORT=' + json.dumps(selected, sort_keys=True))
    return 0 if report['status'] == 'PASS' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-history', type=Path)
    arguments = parser.parse_args()
    if socket.gethostname().split('.')[0] != 'v2202607376101477840' or (
            os.getuid() != 0 and pwd.getpwuid(os.getuid()).pw_name != 'spinal-runner'):
        raise SystemExit('TEST02_REFUSED: authorized Netcup operator required')
    if arguments.verify_history:
        return verify_history(arguments.verify_history)
    nonce = uuid.uuid4().hex
    report = {'schema': 'test02-e2e-report-v1', 'test_id': 'TEST02-REAL-LEAN-LOCK-BINARY-GITHUB',
        'run_id': 'test02-' + nonce, 'prompt_id': 'gpt-test02-' + nonce,
        'status': 'RUNNING', 'started_at': now(), 'checks': [], 'check_evaluations': 0,
        'transcript': [], 'http_requests': 0, 'observed_attempts': [],
        'source_revision': os.environ.get('TEST02_PROVIDER_COMMIT', os.environ.get('TESTBOKE_PROVIDER_COMMIT')),
        'testboke_base_commit': os.environ.get('TEST02_BASE_COMMIT', os.environ.get('TESTBOKE_BASE_COMMIT')),
        'simulation': False, 'lean_executed': False, 'compiled_binary_observed': False,
        'proof_verified': False, 'real_success_snap': False, 'certified_admission': False,
        'binary_published': False, 'github_published': False, 'e2e_pass': False,
        'client_github_access': False, 'publisher_trigger_requested': False}
    destination = os.environ.get('TEST02_REPORT_PATH')
    try:
        if not destination:
            raise CheckFailure('report_path_required')
        testcase = json.loads((ROOT/'testcase02.json').read_text(), object_pairs_hook=unique_object)
        run(Leaner(read_token(), report), testcase, (ROOT/'fixture/fixture.json').read_bytes())
    except CheckFailure as error:
        report.update(status='FAIL', failure={'kind': 'CHECK_FAILED', 'check': str(error)})
    except Exception as error:
        report.update(status='FAIL', failure={'kind': 'HARNESS_OBSTRUCTION', 'exception_type': type(error).__name__})
    report['finished_at'] = now()
    report['checks_passed'] = sum(check['passed'] for check in report['checks'])
    try:
        if not destination:
            raise CheckFailure('report_path_required')
        save_report(Path(destination), report)
    except Exception:
        report.update(status='FAIL', e2e_pass=False, failure={'kind': 'REPORT_WRITE_FAILED'})
    print('TEST02_E2E_REPORT=' + json.dumps(summary(report), sort_keys=True))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
