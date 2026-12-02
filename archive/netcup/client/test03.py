#!/usr/bin/env python3
"""Run six real Lean workflows on Netcup through their public worker APIs."""
import concurrent.futures
import copy
import datetime
import fcntl
import json
import os
import re
import socket
import stat
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import test02 as baseline
from test03_setup import checked_directory, read_file, save_json

ROOT = Path(__file__).resolve().parents[1]
HOST = 'v2202607376101477840'
RUN_ID = 'TEST03-RUN-20261126-01'
RUN_ROOT = Path('/opt/spinal-test03/executions')/RUN_ID
PROFILE = 'TEST03_PARALLEL_EXECUTION_V1'
CLOCK_DOMAIN = 'authorized-netcup-host-monotonic'


def require(condition, label):
    if not condition:
        raise baseline.CheckFailure(label)


def time_value(value):
    require(isinstance(value, str), 'compiler_timestamp_string')
    parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(parsed.tzinfo is not None and parsed.utcoffset() == datetime.timedelta(), 'compiler_timestamp_utc')
    return parsed


def observed_stage_timings(status):
    """Describe existing authenticated event observations without driving work."""
    attempt = status.get('attempt') or {}
    event_names = {'REGISTRATION_REQUESTED', 'LEANER_REGISTERED', 'FEED_ACCEPTED',
        'COMPILER_PAIR_STARTED', 'SUCCESS_LOCK_SNAPPED', 'FINALIZATION_QUEUED',
        'BINARY_STORED', 'BINARY_REUSE_VERIFIED', 'PUBLICATION_QUEUED', 'GITHUB_BINARY_PUBLISHED'}
    selected = [{key: event.get(key) for key in ['sequence', 'event', 'attempt_id', 'request_id', 'observed_at']}
        for event in status.get('events', []) if event.get('event') in event_names and
        (event.get('event') in {'REGISTRATION_REQUESTED', 'LEANER_REGISTERED'} or
         event.get('attempt_id') == attempt.get('attempt_id'))]
    timings = {'schema': 'test03-worker-stage-timings-v1', 'status': 'COMPLETE',
        'clock_domain': 'api-server-utc-wall-clock',
        'scope': 'Observed wall time including queue and scheduling waits',
        'ordering_domain': status.get('ordering_domain')}
    measured = {}
    for name in event_names:
        matches = [event for event in selected if event['event'] == name]
        try:
            if len(matches) == 1:
                measured[name] = time_value(matches[0]['observed_at'])
        except (ValueError, TypeError, baseline.CheckFailure):
            pass
    spans = [
        ('registration_to_armed_seconds', 'REGISTRATION_REQUESTED', 'LEANER_REGISTERED'),
        ('registration_to_github_seconds', 'REGISTRATION_REQUESTED', 'GITHUB_BINARY_PUBLISHED'),
        ('final_feed_queue_seconds', 'FEED_ACCEPTED', 'COMPILER_PAIR_STARTED'),
        ('final_feed_to_lock_seconds', 'FEED_ACCEPTED', 'SUCCESS_LOCK_SNAPPED'),
        ('lock_to_stored_seconds', 'SUCCESS_LOCK_SNAPPED', 'BINARY_STORED'),
        ('stored_to_reuse_seconds', 'BINARY_STORED', 'BINARY_REUSE_VERIFIED'),
        ('reuse_to_github_seconds', 'BINARY_REUSE_VERIFIED', 'GITHUB_BINARY_PUBLISHED'),
        ('final_feed_to_github_seconds', 'FEED_ACCEPTED', 'GITHUB_BINARY_PUBLISHED')]
    for field, first, last in spans:
        if first in measured and last in measured and measured[last] >= measured[first]:
            timings[field] = round((measured[last] - measured[first]).total_seconds(), 6)
        else:
            timings['status'] = 'INCOMPLETE'
    for name, receipt in (attempt.get('compiler_results') or {}).items():
        if name in {'compiler_1', 'compiler_2'}:
            elapsed = (receipt.get('compile_timing') or {}).get('elapsed_ms')
            if type(elapsed) is int and elapsed >= 0:
                timings[name + '_elapsed_ms'] = elapsed
            audit_elapsed = ((receipt.get('audit') or {}).get('timing') or {}).get('elapsed_ms')
            if type(audit_elapsed) is int and audit_elapsed >= 0:
                timings[name + '_audit_elapsed_ms'] = audit_elapsed
    if timings['status'] != 'COMPLETE':
        timings['limitation'] = 'Missing or nonmonotonic server event times retained without a duration claim'
    return timings, selected


def request_state(testcase, worker):
    path = RUN_ROOT/'registration-requests'/(worker['slot'] + '.json')
    fixed = {'schema': 'test03-execution-requests-v1', 'run_id': RUN_ID,
        'provider_commit': testcase['provider_commit'],
        'consumer_commit': os.environ['TEST03_CONSUMER_COMMIT'], 'slot': worker['slot'],
        'api_origin': worker['api_origin'], 'admission_branch': worker['admission_branch'],
        'admission_commit': worker['admission_commit']}
    if path.exists():
        state = json.loads(read_file(path, 8 * 1024 * 1024), object_pairs_hook=baseline.unique_object)
        require(all(state.get(key) == value for key, value in fixed.items()), 'persistent_request_scope')
        require(re.fullmatch(r'test03-run-' + worker['slot'] + r'-[0-9a-f]{32}', state.get('request_prefix', '')),
            'persistent_request_prefix')
        require(isinstance(state.get('feeds'), dict), 'persistent_feed_requests')
        return path, state, True
    prefix = 'test03-run-' + worker['slot'] + '-' + uuid.uuid4().hex
    request = {'wire_version': baseline.WIRE, 'request_id': prefix + '-register', 'target_id': 'CASE016',
        'mode': 'REAL_LEAN_TEST', 'leaner': {'prompt_id': 'gpt-' + prefix},
        'publication': {'repository': 'randogelist/Testboke', 'base_branch': worker['admission_branch'],
            'base_commit': worker['admission_commit']}, 'autonomy': testcase['autonomy']}
    state = {**fixed, 'request_prefix': prefix, 'register_request': request,
        'register_request_sha256': baseline.digest(baseline.canonical(request)), 'feeds': {}}
    save_json(path, state)
    return path, state, False


class Worker(baseline.Leaner):
    def __init__(self, testcase, assignment, fixture, barrier):
        self.testcase, self.assignment, self.fixture, self.barrier = testcase, assignment, fixture, barrier
        self.state_path, self.saved, reused = request_state(testcase, assignment)
        request = self.saved['register_request']
        require(self.saved.get('register_request_sha256') == baseline.digest(baseline.canonical(request)),
            'persistent_registration_digest')
        expected = {'wire_version': baseline.WIRE, 'request_id': self.saved['request_prefix'] + '-register',
            'target_id': 'CASE016', 'mode': 'REAL_LEAN_TEST',
            'leaner': {'prompt_id': 'gpt-' + self.saved['request_prefix']},
            'publication': {'repository': 'randogelist/Testboke', 'base_branch': assignment['admission_branch'],
                'base_commit': assignment['admission_commit']}, 'autonomy': testcase['autonomy']}
        require(request == expected, 'persistent_registration_assignment')
        token_path = Path(assignment['worker_root'])/'secrets/api_token'
        checked_directory(token_path.parent)
        token = read_file(token_path, 4096, private=True).strip()
        require(re.fullmatch(rb'[0-9a-f]{64}', token), 'api_token_format')
        report = {'schema': 'test03-worker-e2e-report-v1', 'run_id': RUN_ID,
            'slot': assignment['slot'], 'worker_id': assignment['worker_id'],
            'api_origin': assignment['api_origin'], 'api_url': assignment['api_origin'],
            'admission_branch': assignment['admission_branch'], 'admission_commit': assignment['admission_commit'],
            'source_revision': testcase['provider_commit'], 'testboke_base_commit': assignment['admission_commit'],
            'consumer_commit': os.environ['TEST03_CONSUMER_COMMIT'], 'execution_enabled': True,
            'prompt_id': request['leaner']['prompt_id'], 'request_prefix': self.saved['request_prefix'],
            'persistent_requests_reused': reused, 'status': 'RUNNING', 'started_at': baseline.now(),
            'checks': [], 'check_evaluations': 0, 'transcript': [], 'http_requests': 0,
            'observed_attempts': [], 'feed_count': 0, 'simulation': False, 'lean_executed': False,
            'proof_verified': False, 'real_success_snap': False, 'certified_admission': False,
            'eligible_for_supply': False, 'binary_published': False, 'github_published': False,
            'e2e_pass': False, 'client_github_access': False, 'publisher_trigger_requested': False}
        super().__init__(token.decode('ascii'), report)
        self.resume_final = False

    def prepare_final_resume(self):
        previous_path = RUN_ROOT/'reports'/('worker-' + self.assignment['slot'] + '.json')
        previous = json.loads(read_file(previous_path, 8 * 1024 * 1024), object_pairs_hook=baseline.unique_object)
        self.check('final_resume_scope', all(previous.get(key) == self.report[key] for key in
            ['run_id', 'slot', 'source_revision', 'consumer_commit', 'admission_commit', 'request_prefix']) and
            isinstance(self.saved.get('armed_registration'), dict))
        observed = [item for item in previous.get('observed_attempts', []) if item.get('submission_index', 99) < 12]
        self.check('final_resume_prior_attempts_retained', [item.get('submission_index') for item in observed] == list(range(1, 12)) and
            all(item.get('outcome') == 'FAIL' and item.get('state') == 'FINISHED' and
                item.get('request_id') == self.saved['feeds'][str(item['submission_index'])]['request']['request_id'] and
                item.get('source_sha256') == 'sha256:' + self.fixture['batches'][item['submission_index'] - 1]['expected_after_source_sha256']
                for item in observed))
        self.resume_final = True
        self.report.update(observed_attempts=copy.deepcopy(observed), feed_count=11,
            resumed_final_stage=True, lean_executed=True)

    def http(self, method, path, body=None):
        allowed = (method == 'POST' and path in {'/api/v1/reset_target', '/api/v1/feed'}) or (
            method == 'GET' and re.fullmatch(r'/api/v1/status/[A-Za-z0-9._:-]{1,128}', path))
        self.check('only_three_public_worker_operations', bool(allowed))
        headers = {'Authorization': 'Bearer ' + self.token, 'Accept': 'application/json'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(self.assignment['api_origin'] + path, method=method, headers=headers,
            data=None if body is None else baseline.canonical(body))
        self.report['http_requests'] += 1
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw, code = response.read(baseline.MAX_RESPONSE + 1), response.status
        self.check('bounded_response', len(raw) <= baseline.MAX_RESPONSE)
        value = json.loads(raw, object_pairs_hook=baseline.unique_object)
        self.check('response_object', isinstance(value, dict))
        return code, value

    def checkpoint(self):
        save_json(self.state_path, self.saved)
        save_json(RUN_ROOT/'reports'/('worker-' + self.assignment['slot'] + '.json'), self.report)

    def record(self, phase, request=None, response=None):
        # The frozen Test02 recorder assumes every FEED has microgoal metadata.
        # Record the actual wire-body hash here without adding metadata to it.
        super().record(phase, response=response)
        if request:
            value = {key: request[key] for key in ['request_id', 'registration_id',
                'source_revision', 'source_sha256', 'workspace_epoch', 'submission_index'] if key in request}
            value['canonical_sha256'] = baseline.digest(baseline.canonical(request))
            if 'patch' in request:
                value['patch'] = {key: request['patch'][key] for key in
                    ['path', 'start_line', 'line_count', 'replacement_sha256', 'expected_result_sha256']}
            if 'microgoals' in request and isinstance(request['microgoals'], list):
                value['microgoal_ids'] = [goal['id'] for goal in request['microgoals']
                    if isinstance(goal, dict) and 'id' in goal]
            self.report['transcript'][-1]['request'] = value

    def sync(self, phase):
        self.report.setdefault('barrier_arrivals', []).append({'phase': phase, 'arrived_at': baseline.now()})
        self.barrier.wait(timeout=180)

    def register(self):
        request = self.saved['register_request']
        started = time.monotonic()
        code, accepted = self.http('POST', '/api/v1/reset_target', request)
        self.record('RESET_TARGET', request, accepted)
        self.check('registration_accepted', code in {201, 202} and accepted.get('state') in {'REGISTERING', 'ARMED'})
        original = self.saved.get('register_acceptance')
        self.check('registration_retry_original', original is None or original == {'code': code, 'response': accepted})
        self.saved['register_acceptance'] = {'code': code, 'response': accepted}
        self.checkpoint()
        previous_registration = self.saved.get('armed_registration')
        deadline = started + 180
        if self.resume_final:
            # Historical STATUS would count as the first arrival after final FEED.
            # Replay POST only until all final FEEDs and the no-poll interval complete.
            registration = previous_registration
            state = registration['state']
            status = None
        else:
            while True:
                self.check('registration_deadline', time.monotonic() < deadline)
                status = self.status(request['request_id'])
                registration = status.get('registration') or status
                state = registration.get('state')
                if state == 'REGISTRATION_BLOCKED':
                    raise baseline.CheckFailure('registration_blocked')
                if state == 'ARMED' or (previous_registration is not None and state in {'SNAPPED', 'PUBLISHED'}):
                    break
                self.check('registration_wait_state', state == 'REGISTERING')
                time.sleep(0.25)
        identity = (registration.get('leaner') or {}).get('identity') or {}
        self.check('execution_profile_registration', registration.get('profile') == PROFILE and
            registration.get('run_id') == RUN_ID and registration.get('execution_enabled') is True and
            registration.get('worker_id') == self.assignment['worker_id'] and
            registration.get('base_branch') == self.assignment['admission_branch'] and
            registration.get('admission_branch') == self.assignment['admission_branch'])
        registration_id, lease_id = registration.get('registration_id'), registration.get('lease_id')
        self.check('registration_uuid_and_lease', bool(baseline.UUID.fullmatch(registration_id or '')) and
            bool(baseline.UUID.fullmatch(lease_id or '')))
        self.expected_plan = {'repository': 'randogelist/Testboke', 'base_branch': self.assignment['admission_branch'],
            'base_commit': self.assignment['admission_commit'], 'provider_commit': self.testcase['provider_commit'],
            'branch': self.assignment['admission_branch'] + '_result_' + registration_id, 'run_id': RUN_ID}
        plan = registration.get('publication') or {}
        self.check('frozen_publication_assignment', all(plan.get(key) == value for key, value in self.expected_plan.items()))
        self.check('registered_prompt_worker_run_binding', identity.get('prompt_id') == self.report['prompt_id'] and
            identity.get('registration_id') == registration_id and identity.get('lease_id') == lease_id and
            identity.get('worker_id') == self.assignment['worker_id'] and identity.get('run_id') == RUN_ID and
            identity.get('execution_enabled') is True and all(identity.get(key) == value for key, value in self.expected_plan.items()))
        binding_hash = (registration.get('leaner') or {}).get('registration_binding_sha256')
        self.check('registration_binding_digest', binding_hash == baseline.digest(baseline.canonical(identity)))
        if previous_registration is None:
            self.check('fresh_registration_baseline', state == 'ARMED' and registration.get('source_revision') == 0 and
                registration.get('source_sha256') == 'sha256:' + self.fixture['baseline_sha256'] and
                registration.get('workspace_epoch') == 1 and registration.get('lease_generation') == 1 and
                status.get('attempt') is None and (status.get('success_lock') or {}).get('state') == 'OPEN')
            self.saved['armed_registration'] = copy.deepcopy(registration)
        else:
            self.check('recovered_registration_identity', previous_registration.get('registration_id') == registration_id and
                previous_registration.get('leaner') == registration.get('leaner') and
                previous_registration.get('environment') == registration.get('environment') and
                previous_registration.get('publication') == registration.get('publication'))
        self.registration = self.saved['armed_registration']
        self.report.update(registration=copy.deepcopy(self.registration), registration_id=registration_id,
            lease_id=lease_id, registration_binding_sha256=binding_hash, registration_request_id=request['request_id'],
            registration_elapsed_seconds=round(time.monotonic() - started, 6), armed_at=baseline.now())
        repeat_code, repeated = self.http('POST', '/api/v1/reset_target', request)
        self.check('registration_replay_original', repeat_code == code and repeated == accepted)
        self.checkpoint()

    def observe_attempt(self, batch, accepted, status, submitted_at, elapsed):
        number = batch['sequence']
        attempt = status.get('attempt') or {}
        pair = attempt.get('compiler_results') or {}
        observed = {'submission_index': number, 'intentional_class': batch['intentional_class'],
            'request_id': self.saved['feeds'][str(number)]['request']['request_id'],
            'attempt_id': attempt.get('attempt_id'), 'source_revision': attempt.get('source_revision'),
            'source_sha256': attempt.get('source_sha256'), 'outcome': attempt.get('outcome'), 'state': attempt.get('state'),
            'compiler_results': copy.deepcopy(pair), 'compiler_1_tail': attempt.get('compiler_1_tail'),
            'compiler_2_tail': attempt.get('compiler_2_tail'),
            'success_lock_state': (status.get('success_lock') or {}).get('state'),
            'submitted_at': submitted_at, 'observation_elapsed_seconds': elapsed}
        self.report['observed_attempts'].append(observed)
        self.report['feed_count'] = len(self.report['observed_attempts'])
        if any(item.get('lean_executed') is True and item.get('simulation') is False for item in pair.values()):
            self.report['lean_executed'] = True
        # Retain unexpected early successful evidence before checking the fixture expectation.
        self.checkpoint()
        prefix = 'attempt_' + str(number)
        self.check(prefix + '_real_finished', attempt.get('state') == 'FINISHED' and
            status.get('simulation') is False and status.get('lean_executed') is True and set(pair) == {'compiler_1', 'compiler_2'})
        self.check(prefix + '_source_binding', attempt.get('attempt_id') == accepted.get('attempt_id') and
            attempt.get('registration_id') == self.registration['registration_id'] and attempt.get('workspace_epoch') == 1 and
            attempt.get('source_revision') == number and attempt.get('source_sha256') == 'sha256:' + batch['expected_after_source_sha256'])
        binding = attempt.get('binding') or {}
        self.check(prefix + '_worker_binding', binding.get('worker_instance_id') == self.assignment['worker_id'] and
            binding.get('container_identity') == self.registration['environment']['container_identity'] and
            binding.get('environment_sha256') == self.registration['environment']['environment_sha256'])
        for name, receipt in pair.items():
            self.check(prefix + '_' + name + '_receipt', receipt.get('binding') == binding and receipt.get('compiler_id') == name and
                receipt.get('lean_executed') is True and receipt.get('simulation') is False and
                type(receipt.get('exit_code')) is int and receipt.get('outcome') in {'PASS', 'FAIL'} and
                receipt.get('receipt_sha256') == baseline.digest(baseline.canonical(
                    {key: value for key, value in receipt.items() if key != 'receipt_sha256'})))
            timing = receipt.get('compile_timing') or {}
            self.check(prefix + '_' + name + '_process_interval', timing.get('clock_domain') == CLOCK_DOMAIN and
                all(type(timing.get(key)) is int and timing[key] > 0 for key in
                    ['started_monotonic_ms', 'finished_monotonic_ms', 'process_id']) and
                timing['started_monotonic_ms'] < timing['finished_monotonic_ms'] and
                type(timing.get('elapsed_ms')) is int and timing['elapsed_ms'] ==
                    timing['finished_monotonic_ms'] - timing['started_monotonic_ms'] and
                time_value(timing.get('started_at_utc')) <= time_value(timing.get('finished_at_utc')))
            tail = attempt.get(name + '_tail')
            self.check(prefix + '_' + name + '_bounded_tail', isinstance(tail, list) and len(tail) <= 15 and
                all(isinstance(line, str) and len(line) <= 4000 and '\n' not in line and '\r' not in line for line in tail))
        self.check(prefix + '_distinct_jobs', pair['compiler_1'].get('job_id') != pair['compiler_2'].get('job_id'))
        both_pass = all(item['outcome'] == 'PASS' for item in pair.values())
        if number < 12:
            self.check(prefix + '_fault_fixture_did_not_close', not both_pass and attempt.get('outcome') == 'FAIL' and
                (status.get('success_lock') or {}).get('state') == 'OPEN' and status.get('artifact') is None and
                status.get('github_published') is False)
        else:
            self.check('final_both_audited_pass', both_pass and attempt.get('outcome') == 'PASS' and
                all(item['exit_code'] == 0 and (item.get('audit') or {}).get('status') == 'PASS' for item in pair.values()))
        return observed

    def execute(self):
        started = time.monotonic()
        try:
            self.sync('register')
            self.register()
            final_status = final_request = final_accepted = None
            for batch in self.fixture['batches'][11 if self.resume_final else 0:]:
                number = batch['sequence']
                body = baseline.feed_body(self.saved['request_prefix'], self.fixture, self.registration, batch)
                body.pop('microgoals', None)
                previous = self.saved['feeds'].get(str(number))
                stored_request = previous.get('request') if isinstance(previous, dict) else None
                self.check('feed_' + str(number) + '_stable_request', previous is None or
                    isinstance(stored_request, dict) and
                    {key: value for key, value in stored_request.items() if key != 'microgoals'} == body)
                if previous is None:
                    self.saved['feeds'][str(number)] = {'request': body}
                    self.checkpoint()
                else:
                    # Replays retain their exact original wire body and hash,
                    # including metadata carried by the executed frozen cohort.
                    body = copy.deepcopy(stored_request)
                self.sync('feed-' + str(number))
                feed_started, submitted_at = time.monotonic(), baseline.now()
                code, accepted = self.http('POST', '/api/v1/feed', body)
                self.record('FEED', body, accepted)
                self.check('feed_' + str(number) + '_accepted', code == 202 and accepted.get('source_revision') == number and
                    accepted.get('source_sha256') == 'sha256:' + batch['expected_after_source_sha256'])
                saved_acceptance = self.saved['feeds'][str(number)].get('acceptance')
                self.check('feed_' + str(number) + '_replay_original', saved_acceptance is None or saved_acceptance == accepted)
                self.saved['feeds'][str(number)]['acceptance'] = copy.deepcopy(accepted)
                self.checkpoint()
                first = None
                if number == 12:
                    publication_deadline = time.monotonic() + self.testcase['autonomy']['deadline_seconds']
                    self.sync('all-final-feeds-accepted')
                    before = self.report['http_requests']
                    self.report['final_no_poll_started_at'] = baseline.now()
                    time.sleep(self.testcase['autonomy']['no_poll_seconds'])
                    self.report['final_no_poll_finished_at'] = baseline.now()
                    self.check('no_requests_during_registered_interval', self.report['http_requests'] == before)
                    first = self.status(body['request_id'])
                status = self.wait_attempt(body['request_id'], first)
                self.observe_attempt(batch, accepted, status, submitted_at, round(time.monotonic() - feed_started, 6))
                if number == 12:
                    final_status, final_request, final_accepted = status, body, accepted
            while (final_status.get('publication') or {}).get('state') != 'PUBLISHED':
                self.check('automatic_publication_not_blocked', (final_status.get('publication') or {}).get('state') != 'BLOCKED')
                self.check('automatic_publication_deadline', time.monotonic() < publication_deadline)
                time.sleep(0.25)
                final_status = self.status(final_request['request_id'])
            baseline.verify_publication(self, final_status, self.expected_plan)
            publication_receipt = (final_status.get('publication') or {}).get('receipt') or {}
            self.check('published_run_and_admission_binding', publication_receipt.get('run_id') == RUN_ID and
                publication_receipt.get('base_branch') == self.assignment['admission_branch'])
            self.report.update(success_lock=copy.deepcopy(final_status['success_lock']), artifact=copy.deepcopy(final_status['artifact']),
                reuse_receipt=copy.deepcopy(final_status['reuse_receipt']), publication=copy.deepcopy(final_status['publication']),
                autonomy=copy.deepcopy(final_status['autonomy']), final_request_id=final_request['request_id'],
                compiled_binary_observed=True, binary_published=True, github_published=True)
            self.report['timings'], self.report['final_events'] = observed_stage_timings(final_status)
            autonomy = final_status['autonomy']
            self.check('autonomy_before_first_post_final_status', autonomy.get('verdict') == 'ESTABLISHED' and
                type(autonomy.get('published_sequence')) is int and
                type(autonomy.get('first_status_arrival_after_final_feed_sequence')) is int and
                autonomy['published_sequence'] < autonomy['first_status_arrival_after_final_feed_sequence'])
            code, repeated = self.http('POST', '/api/v1/feed', final_request)
            self.check('final_feed_replay_original', code == 202 and repeated == final_accepted)
            repeated = self.status(final_request['request_id'])
            baseline.verify_publication(self, repeated, self.expected_plan)
            self.check('final_identity_stable', all(repeated.get(key) == self.report[key] for key in
                ['success_lock', 'artifact', 'reuse_receipt', 'publication', 'autonomy']))
            for old in self.report['observed_attempts'][:-1]:
                historical = self.status(old['request_id'])
                attempt = historical.get('attempt') or {}
                self.check('history_' + str(old['submission_index']) + '_unchanged', all(attempt.get(key) == old.get(key)
                    for key in ['attempt_id', 'source_revision', 'source_sha256', 'outcome', 'state', 'compiler_results']) and
                    attempt.get('outcome') == 'FAIL' and (historical.get('success_lock') or {}).get('state') == 'OPEN' and
                    historical.get('artifact') is None and historical.get('github_published') is False)
            final_receipt = final_status['attempt']['compiler_results']['compiler_1']
            # The authenticated relay rehashes this complete receipt before
            # projecting timing metadata; an adjacent claimed hash is insufficient.
            self.report['final_compiler_1'] = copy.deepcopy(final_receipt)
            self.report['final_compiler_2'] = copy.deepcopy(final_status['attempt']['compiler_results']['compiler_2'])
            self.report.update(status='PASS', e2e_pass=True, history_verification='PASS',
                completion_signal='TEST03_WORKER_REAL_BINARY_E2E_PASS')
        except baseline.CheckFailure as error:
            self.report.update(status='FAIL', failure={'kind': 'CHECK_FAILED', 'check': str(error)})
            self.barrier.abort()
        except Exception as error:
            self.report.update(status='FAIL', failure={'kind': 'EXECUTION_OBSTRUCTION', 'exception_type': type(error).__name__})
            self.barrier.abort()
        self.report.update(finished_at=baseline.now(), elapsed_seconds=round(time.monotonic() - started, 6))
        self.report['checks_passed'] = sum(item['passed'] for item in self.report['checks'])
        try:
            self.checkpoint()
        except Exception:
            self.report.update(status='FAIL', e2e_pass=False, failure={'kind': 'REPORT_WRITE_FAILED'})
        return self.report


def worker_summary(report):
    value = baseline.summary(report)
    for key in ['run_id', 'slot', 'worker_id', 'api_origin', 'api_url', 'admission_branch', 'admission_commit',
                'consumer_commit', 'execution_enabled', 'lease_id', 'feed_count', 'elapsed_seconds',
                'registration_elapsed_seconds', 'started_at', 'armed_at', 'finished_at', 'final_compiler_1',
                'final_compiler_2', 'timings', 'final_events', 'history_verification', 'persistent_requests_reused']:
        if key in report:
            value[key] = report[key]
    return value


def validate_assignment(value):
    require(os.environ.get('TEST03_RUN_ID') == RUN_ID and value.get('run_id') == RUN_ID, 'exact_run_id')
    require(bool(baseline.HEX40.fullmatch(os.environ.get('TEST03_PROVIDER_COMMIT', ''))) and
        value.get('provider_commit') == os.environ['TEST03_PROVIDER_COMMIT'] and
        bool(baseline.HEX40.fullmatch(os.environ.get('TEST03_CONSUMER_COMMIT', ''))), 'exact_source_pins')
    require(value.get('profile') == PROFILE and value.get('execution_enabled') is True and
        value.get('execution_host') == HOST and value.get('autonomy') ==
        {'no_poll_seconds': 360, 'deadline_seconds': 600, 'recovery_deadline_seconds': 180}, 'execution_assignment')
    workers = value.get('workers') or []
    require(len(workers) == 6, 'six_workers')
    for number, worker in enumerate(workers, 1):
        slot = str(number).zfill(2)
        require(worker.get('slot') == slot and worker.get('worker_id') == 'test03-worker-' + slot and
            worker.get('admission_branch') == 'Test_branches_' + slot and
            bool(baseline.HEX40.fullmatch(worker.get('admission_commit', ''))) and
            worker.get('api_origin') == 'http://127.0.0.1:' + str(19459 + number) and
            worker.get('worker_root') == str(RUN_ROOT/'workers'/slot), 'worker_assignment')
    return workers


def main():
    require(socket.gethostname().split('.')[0] == HOST and os.getuid() == 0, 'authorized_netcup_root_required')
    started = time.monotonic()
    report = {'schema': 'test03-concurrent-e2e-v1', 'profile': PROFILE, 'run_id': RUN_ID, 'status': 'RUNNING',
        'source_revision': os.environ.get('TEST03_PROVIDER_COMMIT'),
        'testboke_revision': os.environ.get('TEST03_CONSUMER_COMMIT'), 'execution_enabled': True,
        'started_at': baseline.now(), 'checks': [], 'workers': [], 'simulation': False,
        'lean_executed': False, 'binary_published': False, 'github_published': False, 'e2e_pass': False,
        'proof_verified': False, 'real_success_snap': False, 'certified_admission': False,
        'client_github_access': False, 'publisher_trigger_requested': False, 'fault_suite_repeated': False}
    descriptor = None
    destination = Path(os.environ.get('TEST03_REPORT_PATH', str(RUN_ROOT/'reports/e2e.json')))
    try:
        checked_directory(RUN_ROOT/'registration-requests')
        descriptor = os.open(RUN_ROOT/'registration-requests/client.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        info = os.fstat(descriptor)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077, 'root_owned_client_lock')
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        testcase = json.loads((ROOT/'testcase03-execution.json').read_bytes(), object_pairs_hook=baseline.unique_object)
        assignments = validate_assignment(testcase)
        raw_fixture = (ROOT/'fixture/fixture.json').read_bytes()
        require(baseline.digest(raw_fixture) == testcase['fixture_sha256'], 'fixture_hash')
        fixture = json.loads(raw_fixture, object_pairs_hook=baseline.unique_object)
        batches = fixture['batches']
        require(len(batches) == 12 and [batch['sequence'] for batch in batches] == list(range(1, 13)) and
            [batch['intentional_class'] for batch in batches] == ['WRONG', 'CORRECT'] * 6 and all(
            batch['line_count'] == 25 and batch['replacement_utf8'].count('\n') == 25 and
            baseline.digest(batch['replacement_utf8'].encode()) == 'sha256:' + batch['replacement_sha256'] for batch in batches),
            'twelve_balanced_exact_batches')
        barrier = threading.Barrier(6)
        workers = [Worker(testcase, assignment, fixture, barrier) for assignment in assignments]
        final_requests_present = ['12' in worker.saved['feeds'] for worker in workers]
        final_accepted = any(worker.saved['feeds'].get('12', {}).get('acceptance') for worker in workers)
        require(not final_accepted or all(final_requests_present), 'persistent_final_cohort_complete')
        if all(final_requests_present):
            for worker in workers:
                worker.prepare_final_resume()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6, thread_name_prefix='test03-leaner') as executor:
            report['workers'] = list(executor.map(lambda worker: worker.execute(), workers))
        report['lean_executed'] = any(worker['lean_executed'] for worker in report['workers'])
        def check(label, condition):
            report['checks'].append({'check': label, 'passed': bool(condition)})
            require(condition, label)
        check('six_complete_workflows', len(report['workers']) == 6 and all(worker['status'] == 'PASS' and
            worker.get('e2e_pass') is True and worker['feed_count'] == 12 for worker in report['workers']))
        for key in ['registration_id', 'lease_id', 'worker_id']:
            check('distinct_' + key, len({worker[key] for worker in report['workers']}) == 6)
        for key in ['container_identity', 'environment_sha256']:
            check('distinct_' + key, len({worker['registration']['environment'][key] for worker in report['workers']}) == 6)
        for parent, key in [('success_lock', 'success_lock_sha256'), ('artifact', 'artifact_id'), ('artifact', 'object_sha256')]:
            check('distinct_' + key, len({worker[parent][key] for worker in report['workers']}) == 6)
        check('distinct_published_commits', len({worker['publication']['receipt']['commit_sha'] for worker in report['workers']}) == 6)
        intervals = []
        for worker in report['workers']:
            receipt = worker['final_compiler_1']
            intervals.append({'slot': worker['slot'], 'attempt_id': worker['success_lock']['attempt_id'],
                'job_id': receipt['job_id'], 'receipt_sha256': receipt['receipt_sha256'],
                'compile_timing': copy.deepcopy(receipt['compile_timing'])})
        common_start = max(item['compile_timing']['started_monotonic_ms'] for item in intervals)
        common_end = min(item['compile_timing']['finished_monotonic_ms'] for item in intervals)
        events = sorted([(item['compile_timing']['started_monotonic_ms'], 1) for item in intervals] +
            [(item['compile_timing']['finished_monotonic_ms'], -1) for item in intervals])
        active = peak = 0
        for _, change in events:
            active += change
            peak = max(peak, active)
        report['concurrency'] = {'shared_ordering_clock': CLOCK_DOMAIN,
            'evidence': 'AUTHENTICATED_COMPILER_PROCESS_INTERVALS', 'compiler_id': 'compiler_1',
            'submission_index': 12, 'compiler_intervals': intervals, 'peak_compilers': peak,
            'all_six_overlap': common_end > common_start,
            'overlap_duration_seconds': max(0, common_end - common_start) / 1000}
        check('six_real_compiler_processes_overlap', peak == 6 and common_end > common_start)
        report.update(status='PASS', e2e_pass=True, binary_published=True, github_published=True,
            concurrent_compilation_tested=True, completion_signal='TEST03_SIX_WORKER_BINARY_E2E_PASS')
    except baseline.CheckFailure as error:
        report.update(status='FAIL', failure={'kind': 'CHECK_FAILED', 'check': str(error)})
    except Exception as error:
        report.update(status='FAIL', failure={'kind': 'EXECUTION_OBSTRUCTION', 'exception_type': type(error).__name__})
    finally:
        if descriptor is not None:
            os.close(descriptor)
    report.update(finished_at=baseline.now(), elapsed_seconds=round(time.monotonic() - started, 6))
    report['checks_passed'] = sum(item['passed'] for item in report['checks'])
    report['worker_checks'] = sum(len(worker['checks']) for worker in report['workers'])
    report['worker_checks_passed'] = sum(worker['checks_passed'] for worker in report['workers'])
    try:
        save_json(destination, report)
    except Exception:
        report.update(status='FAIL', e2e_pass=False, failure={'kind': 'REPORT_WRITE_FAILED'})
    projection = {key: value for key, value in report.items() if key not in {'workers', 'checks'}}
    projection['checks'] = len(report['checks'])
    projection['workers'] = [worker_summary(worker) for worker in report['workers']]
    print('TEST03_E2E_REPORT=' + json.dumps(projection, sort_keys=True))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
