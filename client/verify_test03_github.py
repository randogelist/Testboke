#!/usr/bin/env python3
"""Static, read-only Test03 GitHub metadata and receipt verification.

No network, subprocess, project imports, archive extraction, Lean or Lake execution.
Fetch every GitHub input at the immutable published commit. This program does not
download or hash binary.tar; its SHA256 is credited to authenticated Netcup readback.

Inputs:
  --e2e: direct test03-concurrent-e2e-v1 report, or a wrapper with report/e2e/
         retained_e2e/TEST03_E2E_REPORT containing that report.
  --relay: direct ROOT_ADMIN_RELAY receipt, or a wrapper with receipt/relay_receipt.
  --github-dir: six directories 01..06, each containing:
      ref.json       raw GET /git/ref/heads/<result-branch>
      commit.json    raw GET /commits/<sha> or /git/commits/<sha>
      compare.json   raw GET /compare/<admission-sha>...<result-sha>
      entries.json   raw Contents directory listing at the result commit, or a
                     Git tree listing of that registration's three result files
      root-tree.json / treeRoot.json        complete root Git tree object
      results-tree.json / treeResults.json  complete test-results Git tree object
      Target.lean    exact UTF-8 source bytes
      manifest.json  exact UTF-8 manifest bytes, including its final newline
  The GitHub directory also contains admission-01.json .. admission-06.json,
  independently fetched current refs for the six pinned admission branches.

Example:
  python3 test03_verify_github.py --e2e e2e.json --relay relay.json \
    --github-dir readback --expected-provider PROVIDER_SHA \
    --expected-consumer CONSUMER_SHA --expected-run TEST03-RUN-20261126-01

PASS means the supplied GitHub metadata, source/manifest bytes and authenticated
execution receipts agree. It does not independently re-execute or certify Lean.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import sys

MAX_JSON = 32 * 1024 * 1024
MAX_ARCHIVE = 20 * 1024 * 1024
REPOSITORY = 'randogelist/Testboke'
MODULE = 'Mathlib/Combinatorics/SimpleGraph/Cayley'
TARGET = 'SimpleGraph.mulCayley_compl_singleton_one'
AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}
HEX40 = re.compile(r'[0-9a-f]{40}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z')
BINDING_FIELDS = {'registration_id', 'lease_id', 'lease_generation', 'workspace_epoch',
    'attempt_id', 'source_revision', 'source_sha256', 'target_type_sha256',
    'environment_sha256', 'dependency_lock_sha256', 'worker_instance_id', 'container_identity'}


class Invalid(Exception):
    pass


class Checks:
    def __init__(self):
        self.names = []

    def need(self, name, condition):
        if not condition:
            raise Invalid(name)
        self.names.append(name)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid('duplicate_json_key')
        result[key] = value
    return result


def invalid_constant(_):
    raise Invalid('nonfinite_json_number')


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                      parse_constant=invalid_constant)


def read(path, limit=MAX_JSON):
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise Invalid('input_size_limit')
    return raw


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')


def sha(raw):
    return 'sha256:' + hashlib.sha256(raw).hexdigest()


def objsha(value):
    return sha(canonical(value))


def without(value, key):
    return {k: v for k, v in value.items() if k != key}


def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def tree_input(directory, names):
    paths = [directory / name for name in names if (directory / name).is_file()]
    if len(paths) != 1:
        raise Invalid('ambiguous_or_missing_git_tree_input')
    return decode(read(paths[0]))


def git_tree(value):
    if not isinstance(value, dict) or value.get('truncated') is True or not isinstance(value.get('tree'), list):
        raise Invalid('git_tree_shape')
    records, names = [], set()
    for item in value['tree']:
        name, mode, object_sha = item.get('path'), item.get('mode'), item.get('sha')
        if (not isinstance(name, str) or not name or '/' in name or '\0' in name or name in names or
                mode not in {'040000', '100644', '100755', '120000', '160000'} or not matches(HEX40, object_sha)):
            raise Invalid('git_tree_entry_shape')
        names.add(name)
        expected_type = 'tree' if mode == '040000' else ('commit' if mode == '160000' else 'blob')
        if item.get('type') != expected_type:
            raise Invalid('git_tree_entry_type')
        encoded = name.encode('utf-8')
        sort_key = encoded + (b'/' if mode == '040000' else b'')
        raw = mode.lstrip('0').encode('ascii') + b' ' + encoded + b'\0' + bytes.fromhex(object_sha)
        records.append((sort_key, raw))
    body = b''.join(raw for _, raw in sorted(records))
    return hashlib.sha1(b'tree ' + str(len(body)).encode('ascii') + b'\0' + body).hexdigest()


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def digest_value(value):
    return isinstance(value, str) and value.startswith('sha256:') and matches(HEX64, value[7:])


def subset(observed, complete):
    """Compare a bounded relay projection without treating omitted bytes as verified."""
    if isinstance(observed, dict):
        return isinstance(complete, dict) and all(
            key in complete and subset(value, complete[key]) for key, value in observed.items())
    if isinstance(observed, list):
        return isinstance(complete, list) and len(observed) == len(complete) and all(
            subset(a, b) for a, b in zip(observed, complete))
    return type(observed) is type(complete) and observed == complete


def unwrap(value, keys, predicate):
    if isinstance(value, dict) and predicate(value):
        return value
    candidates = [value[key] for key in keys if isinstance(value, dict) and
                  isinstance(value.get(key), dict) and predicate(value[key])]
    if len(candidates) != 1:
        raise Invalid('ambiguous_or_missing_evidence_object')
    return candidates[0]


def check_counts(c, label, value):
    checks = value.get('checks')
    if isinstance(checks, list):
        c.need(label, bool(checks) and all(isinstance(x, dict) and x.get('passed') is True
               for x in checks) and value.get('checks_passed') == len(checks))
    else:
        c.need(label, type(checks) is int and checks > 0 and value.get('checks_passed') == checks)


def verify_audit(c, name, audit, binding):
    c.need(name + '_target', isinstance(audit, dict) and audit.get('status') == 'PASS' and
        audit.get('target_name') == TARGET and audit.get('target_is_theorem') is True and
        audit.get('origins_verified') is True and audit.get('consumer_exit_code') == 0 and
        audit.get('target_type_sha256') == binding['target_type_sha256'])
    axioms = audit.get('axioms')
    c.need(name + '_axioms', isinstance(axioms, list) and all(isinstance(x, str) for x in axioms) and
        len(axioms) == len(set(axioms)) and set(axioms) <= AXIOMS)


def metadata_entries(value, root):
    rows = value.get('tree') if isinstance(value, dict) else value
    if isinstance(value, dict) and value.get('truncated') is True:
        raise Invalid('github_tree_truncated')
    if not isinstance(rows, list):
        raise Invalid('github_entries_shape')
    result = {}
    for row in rows:
        path = row.get('path', row.get('name'))
        if path in {'Target.lean', 'binary.tar', 'manifest.json'}:
            path = root + path
        if path in result:
            raise Invalid('duplicate_github_entry')
        result[path] = row
    return result


def verify_worker(args, report, row, c):
    slot = row['slot']
    prefix = slot + ':'
    def need(name, condition):
        c.need(prefix + name, condition)
    directory = args.github_dir / slot
    ref = decode(read(directory / 'ref.json'))
    commit = decode(read(directory / 'commit.json'))
    comparison = decode(read(directory / 'compare.json'))
    entry_data = decode(read(directory / 'entries.json'))
    root_tree = tree_input(directory, ['root-tree.json', 'treeRoot.json'])
    results_tree = tree_input(directory, ['results-tree.json', 'treeResults.json'])
    admission_ref = decode(read(args.github_dir / ('admission-' + slot + '.json')))
    source = read(directory / 'Target.lean', 1024 * 1024)
    source.decode('utf-8')
    manifest_raw = read(directory / 'manifest.json')
    manifest = decode(manifest_raw)
    check_counts(c, prefix + 'worker_checks', row)
    need('worker_pass_scope', row.get('status') == 'PASS' and row.get('e2e_pass') is True and
        row.get('source_revision') == args.expected_provider and row.get('run_id') == args.expected_run and
        row.get('execution_enabled') is True and row.get('feed_count') == 12 and
        all(row.get(key) is True for key in ['lean_executed', 'compiled_binary_observed', 'binary_published', 'github_published']) and
        all(row.get(key) is False for key in ['simulation', 'proof_verified', 'real_success_snap',
            'certified_admission', 'client_github_access', 'publisher_trigger_requested']))
    registration = row['registration_id']
    need('registration_uuid', matches(UUID, registration))
    base_branch = 'Test_branches_' + slot
    branch = base_branch + '_result_' + registration
    base = row['admission_commit']
    need('admission_identity', matches(HEX40, base) and row.get('admission_branch') == base_branch and
         row.get('testboke_base_commit') == base and row.get('worker_id') == 'test03-worker-' + slot)
    need('current_admission_ref_unchanged', admission_ref.get('ref') == 'refs/heads/' + base_branch and
         admission_ref.get('object', {}).get('type') == 'commit' and admission_ref['object'].get('sha') == base)
    root = 'test-results/' + registration + '/'
    paths = {root + name for name in ['Target.lean', 'binary.tar', 'manifest.json']}
    publication = row['publication']
    published = publication['receipt']
    expected_plan = {'repository': REPOSITORY, 'base_branch': base_branch, 'base_commit': base,
        'branch': branch, 'provider_commit': args.expected_provider, 'run_id': args.expected_run}
    need('publication_plan', publication.get('state') == 'PUBLISHED' and
         all(publication.get(k) == v for k, v in expected_plan.items()))
    need('publication_receipt', all(published.get(k) == expected_plan[k] for k in
         ['repository', 'base_branch', 'base_commit', 'branch', 'run_id']) and
         published.get('readback_verified') is True and published.get('binary_readback_verified') is True)
    commit_sha = commit['sha']
    tree = commit.get('tree', commit.get('commit', {}).get('tree', {})).get('sha')
    parents = [item.get('sha') if isinstance(item, dict) else item for item in commit['parents']]
    need('commit_parent_tree', matches(HEX40, commit_sha) and commit_sha == published.get('commit_sha') and
         parents == [base] and matches(HEX40, tree) and tree == published.get('tree_sha'))
    need('root_tree_recomputed', root_tree.get('sha') == tree == git_tree(root_tree))
    result_links = [item for item in root_tree['tree'] if item['path'] == 'test-results']
    need('results_tree_chain', len(result_links) == 1 and result_links[0]['mode'] == '040000' and
         result_links[0]['sha'] == results_tree.get('sha') == git_tree(results_tree))
    registration_links = [item for item in results_tree['tree'] if item['path'] == registration]
    need('registration_tree_chain', len(registration_links) == 1 and registration_links[0]['mode'] == '040000' and
         isinstance(entry_data, dict) and registration_links[0]['sha'] == entry_data.get('sha') == git_tree(entry_data))
    need('frozen_remote_ref', ref.get('ref') == 'refs/heads/' + branch and
         ref.get('object', {}).get('type') == 'commit' and ref['object'].get('sha') == commit_sha)
    need('compare_single_added_commit', comparison.get('status') == 'ahead' and
         comparison.get('ahead_by') == 1 and comparison.get('behind_by') == 0 and
         comparison.get('total_commits') == 1 and comparison.get('base_commit', {}).get('sha') == base and
         comparison.get('merge_base_commit', {}).get('sha') == base and
         [item.get('sha') for item in comparison.get('commits', [])] == [commit_sha])
    changes = comparison['files']
    need('exact_three_added_paths', isinstance(changes, list) and len(changes) == 3 and
         {item.get('filename') for item in changes} == paths and
         all(item.get('status') == 'added' and matches(HEX40, item.get('sha')) for item in changes))
    by_path = {item['filename']: item for item in changes}
    if 'files' in commit:
        need('commit_diff_agrees', len(commit['files']) == 3 and
             {item.get('filename') for item in commit['files']} == paths and all(
             item.get('status') == 'added' and item.get('sha') == by_path[item['filename']]['sha']
             for item in commit['files']))
    entries = metadata_entries(entry_data, root)
    need('directory_exact_three_files', set(entries) == paths and all(
         item.get('type') in {'file', 'blob'} and item.get('sha') == by_path[path]['sha'] and
         type(item.get('size')) is int and item['size'] > 0 and
         ('mode' not in item or item['mode'] == '100644') for path, item in entries.items()))
    for name, raw in [('Target.lean', source), ('manifest.json', manifest_raw)]:
        need(name + '_exact_blob_and_size', git_blob(raw) == by_path[root + name]['sha'] and
             entries[root + name]['size'] == len(raw))
    need('manifest_blob_receipt', git_blob(manifest_raw) == published.get('manifest_blob_sha'))
    need('manifest_canonical', manifest_raw == canonical(manifest) + b'\n')
    need('manifest_scope', manifest.get('schema') == 'test02-github-manifest-v1' and
         manifest.get('classification') == 'UNVERIFIED' and manifest.get('certified') is False and
         manifest.get('eligible_for_supply') is False and manifest.get('simulation') is False and
         manifest.get('lean_executed') is True)
    need('manifest_plan_and_payload', all(manifest.get(k) == v for k, v in expected_plan.items()) and
         manifest.get('source_file') == root + 'Target.lean' and manifest.get('binary_file') == root + 'binary.tar' and
         digest_value(manifest.get('payload_sha256')) and manifest['payload_sha256'] == publication.get('payload_sha256'))
    binding, lock = manifest['common_binding'], manifest['success_lock']
    need('binding_shape', isinstance(binding, dict) and set(binding) == BINDING_FIELDS and
         binding.get('registration_id') == registration and matches(UUID, binding.get('attempt_id')) and
         matches(UUID, binding.get('lease_id')) and
         all(type(binding.get(k)) is int for k in ['lease_generation', 'workspace_epoch', 'source_revision']) and
         binding.get('lease_generation') == 1 and
         binding.get('workspace_epoch') == 1 and binding.get('source_revision') == 12 and
         binding.get('worker_instance_id') == row['worker_id'] and
         all(digest_value(binding.get(k)) for k in ['source_sha256', 'target_type_sha256',
             'environment_sha256', 'dependency_lock_sha256']))
    need('lock_digest_and_report', lock.get('state') == 'SNAPPED' and lock.get('common_binding') == binding and
         lock.get('success_lock_sha256') == objsha(without(lock, 'success_lock_sha256')) and
         subset(row['success_lock'], lock) and all(lock.get(k) == binding[k] for k in
         ['registration_id', 'attempt_id', 'workspace_epoch', 'source_revision', 'source_sha256']))
    need('source_sha256', sha(source) == binding['source_sha256'] == manifest['source_sha256'] == published['source_sha256'])
    leaner, pair = manifest['leaner'], manifest['compiler_results']
    identity = leaner['identity']
    need('leaner_identity_digest', leaner.get('registration_binding_sha256') == objsha(identity) == row.get('registration_binding_sha256') and
         identity.get('schema') == 'test02-leaner-registration-v1' and identity.get('execution_enabled') is True and
         identity.get('target_id') == 'CASE016' and identity.get('registration_id') == registration and
         identity.get('prompt_id') == leaner.get('prompt_id') and
         identity.get('worker_id') == leaner.get('worker_id') == row['worker_id'] and
         all(identity.get(k) == v for k, v in expected_plan.items()) and
         all(identity.get(k) == binding[k] for k in ['lease_id', 'lease_generation', 'workspace_epoch',
             'environment_sha256', 'dependency_lock_sha256', 'target_type_sha256']))
    if 'registration' in row:
        need('full_report_registration', row['registration'].get('leaner') == leaner)
    need('two_distinct_compiler_jobs', set(pair) == {'compiler_1', 'compiler_2'} and
         all(matches(UUID, item.get('job_id')) for item in pair.values()) and
         pair['compiler_1']['job_id'] != pair['compiler_2']['job_id'])
    for name, receipt in pair.items():
        need(name + '_receipt_digest', receipt.get('receipt_sha256') == objsha(without(receipt, 'receipt_sha256')) and
             receipt['receipt_sha256'] == lock.get(name + '_receipt_sha256'))
        need(name + '_bound_real_pass', receipt.get('binding') == binding and receipt.get('compiler_id') == name and
             receipt.get('outcome') == 'PASS' and type(receipt.get('exit_code')) is int and receipt['exit_code'] == 0 and
             receipt.get('lean_executed') is True and receipt.get('simulation') is False and
             receipt.get('output_inventory_sha256') == objsha(receipt['output_inventory']))
        verify_audit(c, prefix + name, receipt['audit'], binding)
        need(name + '_audited_inventory', receipt['audit'].get('imported_inventory_sha256') == receipt['output_inventory_sha256'])
    final = row.get('final_compiler_1', {})
    need('final_compiler_report', final.get('receipt_sha256') == pair['compiler_1']['receipt_sha256'] and
         subset(without(final, 'receipt_hash_verified'), pair['compiler_1']) and
         ('receipt_hash_verified' not in final or final['receipt_hash_verified'] is True))
    inventory = manifest['selected_output_inventory']
    inventory_sha = objsha(inventory)
    need('selected_inventory_binding', inventory == pair['compiler_1']['output_inventory'] and
         inventory_sha == manifest['selected_output_inventory_sha256'] == lock['selected_output_inventory_sha256'])
    need('selected_inventory_paths', isinstance(inventory, list) and 0 < len(inventory) <= 32 and
         inventory == sorted(inventory, key=lambda x: x['path']) and len({x['path'] for x in inventory}) == len(inventory) and
         MODULE + '.olean' in {x['path'] for x in inventory} and all(
         isinstance(x.get('path'), str) and re.fullmatch(re.escape(MODULE) + r'\.[A-Za-z0-9_.-]+', x['path']) and
         not x['path'].endswith('.lean') and type(x.get('size_bytes')) is int and x['size_bytes'] > 0 and
         digest_value(x.get('sha256')) for x in inventory))
    artifact = manifest['artifact']
    need('artifact_scope', artifact.get('classification') == 'UNVERIFIED' and artifact.get('certified') is False and
         artifact.get('eligible_for_supply') is False and artifact.get('readback_verified') is True)
    need('artifact_report_binding', subset(row['artifact'], {**artifact, 'state': 'STORED'}))
    catalog = artifact['manifest']
    need('catalog_digest', matches(HEX64, artifact.get('artifact_id')) and
         artifact['artifact_id'] == hashlib.sha256(canonical(catalog)).hexdigest() and
         catalog.get('schema') == 'binary-artifact-manifest-v1' and catalog.get('classification') == 'UNVERIFIED' and
         catalog.get('media_type') == 'application/x-tar' and catalog.get('object_sha256') == artifact['object_sha256'] and
         catalog.get('size_bytes') == artifact['size_bytes'])
    metadata = catalog['metadata']
    need('catalog_run_binding', metadata.get('kind') == 'TEST03_COMPILED_LEAN_PACKAGE' and
         metadata.get('run_id') == args.expected_run and metadata.get('slot') == slot and
         metadata.get('base_branch') == base_branch and metadata.get('target_id') == 'CASE016' and
         all(metadata.get(k) == binding[k] for k in ['registration_id', 'attempt_id', 'source_sha256',
             'environment_sha256', 'dependency_lock_sha256']) and
         metadata.get('success_lock_sha256') == lock['success_lock_sha256'] and
         metadata.get('selected_output_inventory_sha256') == inventory_sha and
         digest_value(metadata.get('package_manifest_sha256')))
    binary = entries[root + 'binary.tar']
    need('archive_metadata_identity_size', matches(HEX64, artifact.get('object_sha256')) and
         type(artifact.get('size_bytes')) is int and 0 < artifact['size_bytes'] <= MAX_ARCHIVE and
         binary['size'] == artifact['size_bytes'] == published.get('binary_size_bytes') and
         manifest.get('binary_sha256') == 'sha256:' + artifact['object_sha256'] and
         all(published.get(k) == artifact[k] for k in ['artifact_id', 'object_sha256']) and
         artifact.get('success_lock_sha256') == lock['success_lock_sha256'] == published.get('success_lock_sha256') and
         artifact.get('source_sha256') == binding['source_sha256'] and
         artifact.get('selected_output_inventory_sha256') == inventory_sha)
    for supplied in [binary, by_path[root + 'binary.tar']]:
        if 'size' in supplied:
            need('optional_binary_size', supplied['size'] == artifact['size_bytes'])
        if 'sha256' in supplied:
            need('optional_binary_metadata_sha256', supplied['sha256'] in
                 {artifact['object_sha256'], 'sha256:' + artifact['object_sha256']})
    reuse = manifest['reuse_receipt']
    need('raw_reuse_digest', reuse.get('schema') == 'test02-reuse-receipt-v1' and
         reuse.get('receipt_sha256') == objsha(without(reuse, 'receipt_sha256')))
    wrapper = without(reuse, 'receipt_sha256')
    wrapper.update(artifact_id=artifact['artifact_id'], object_sha256=artifact['object_sha256'], compiler_receipt=reuse)
    wrapper['reuse_receipt_sha256'] = objsha(wrapper)
    need('raw_reuse_api_wrapper_retained_fields', subset(row['reuse_receipt'], wrapper))
    wrapper_digest_observed = 'reuse_receipt_sha256' in row['reuse_receipt']
    if wrapper_digest_observed:
        need('api_reuse_wrapper_digest', row['reuse_receipt']['reuse_receipt_sha256'] == wrapper['reuse_receipt_sha256'])
    else:
        need('wrapper_digest_omitted_only_by_relay_projection', report.get('relay_projection') is True)
    need('fresh_reuse_binding', reuse.get('binding') == binding and reuse.get('status') == 'PASS' and
         reuse.get('import_pass') is True and reuse.get('lean_executed') is True and reuse.get('simulation') is False and
         reuse.get('exit_code') == 0 and reuse.get('target_rebuilt') is False and reuse.get('target_recompiled') is False and
         reuse.get('original_target_source_visible') is False and reuse.get('target_cache_absent') is True and
         reuse.get('archive_sha256') == manifest['binary_sha256'] and
         reuse.get('success_lock_sha256') == lock['success_lock_sha256'] and
         reuse.get('imported_inventory') == inventory and reuse.get('imported_inventory_sha256') == inventory_sha and
         all(reuse.get(k) == binding[k] for k in ['environment_sha256', 'dependency_lock_sha256', 'target_type_sha256']) and
         isinstance(reuse.get('consumer_container_identity'), str) and
         reuse['consumer_container_identity'] not in {'', binding['container_identity']})
    verify_audit(c, prefix + 'reuse', reuse['audit'], binding)
    need('reuse_selected_import_origin', reuse['audit'].get('resolved_olean') == '/input/binaries/' + MODULE + '.olean' and
         reuse['audit'].get('imported_inventory_sha256') == inventory_sha)
    attempts = row['observed_attempts']
    need('twelve_attempts_same_final', len(attempts) == 12 and
         [item.get('submission_index') for item in attempts] == list(range(1, 13)) and
         [item.get('outcome') for item in attempts] == ['FAIL'] * 11 + ['PASS'] and
         attempts[-1].get('attempt_id') == binding['attempt_id'] and attempts[-1].get('source_sha256') == sha(source))
    if 'compiler_results' in attempts[-1]:
        need('final_pair_matches_observation', subset(attempts[-1]['compiler_results'], pair))
    chronology, autonomy = row['chronology'], row['autonomy']
    sequences = [chronology.get(k) for k in ['lock_sequence', 'stored_sequence', 'reuse_sequence', 'published_sequence']]
    need('autonomous_order', all(type(x) is int for x in sequences) and
         all(a < b for a, b in zip(sequences, sequences[1:])) and autonomy.get('verdict') == 'ESTABLISHED' and
         autonomy.get('published_sequence') == sequences[-1] and
         type(autonomy.get('first_status_arrival_after_final_feed_sequence')) is int and
         sequences[-1] < autonomy['first_status_arrival_after_final_feed_sequence'] and
         matches(UUID, chronology.get('ordering_domain')) and autonomy.get('ordering_domain') == chronology['ordering_domain'])
    timing = pair['compiler_1']['compile_timing']
    need('authenticated_source_process_interval', timing.get('clock_domain') == 'authorized-netcup-host-monotonic' and
         type(timing.get('started_monotonic_ms')) is int and type(timing.get('finished_monotonic_ms')) is int and
         0 < timing['started_monotonic_ms'] < timing['finished_monotonic_ms'] and
         timing.get('elapsed_ms') == timing['finished_monotonic_ms'] - timing['started_monotonic_ms'])
    api = 'https://api.github.com/repos/' + REPOSITORY
    evidence_urls = {'ref': api + '/git/ref/heads/' + branch,
        'commit': api + '/git/commits/' + commit_sha, 'compare': api + '/compare/' + base + '...' + commit_sha,
        'root_tree': api + '/git/trees/' + root_tree['sha'],
        'results_tree': api + '/git/trees/' + results_tree['sha'],
        'registration_tree': api + '/git/trees/' + entry_data['sha'],
        'source': 'https://raw.githubusercontent.com/' + REPOSITORY + '/' + commit_sha + '/' + root + 'Target.lean',
        'manifest': 'https://raw.githubusercontent.com/' + REPOSITORY + '/' + commit_sha + '/' + root + 'manifest.json',
        'admission_ref': api + '/git/ref/heads/' + base_branch}
    evidence_files = ['ref.json', 'commit.json', 'compare.json', 'entries.json', 'Target.lean', 'manifest.json']
    evidence_files += [name for name in ['root-tree.json', 'treeRoot.json', 'results-tree.json', 'treeResults.json']
                       if (directory / name).is_file()]
    input_hashes = {slot + '/' + name: sha(read(directory / name)) for name in evidence_files}
    input_hashes['admission-' + slot + '.json'] = sha(read(args.github_dir / ('admission-' + slot + '.json')))
    return {'slot': slot, 'registration_id': registration, 'lease_id': binding['lease_id'],
        'worker_id': row['worker_id'], 'container_identity': binding['container_identity'],
        'environment_sha256': binding['environment_sha256'], 'attempt_id': binding['attempt_id'],
        'job_id': pair['compiler_1']['job_id'], 'receipt_sha256': pair['compiler_1']['receipt_sha256'],
        'compile_timing': timing, 'branch': branch, 'commit_sha': commit_sha, 'tree_sha': tree,
        'artifact_id': artifact['artifact_id'], 'binary_git_blob_sha': binary['sha'],
        'binary_size_bytes': binary['size'], 'binary_sha256_from_authenticated_netcup': manifest['binary_sha256'],
        'manifest_git_blob_sha': git_blob(manifest_raw), 'source_sha256': sha(source),
        'git_tree_chain_verified': True, 'git_tree_hashes_independently_recomputed': True,
        'admission_ref_unchanged': True,
        'api_reuse_wrapper_digest_observed': wrapper_digest_observed,
        'api_reuse_wrapper_digest_reconstructed': wrapper['reuse_receipt_sha256'],
        'evidence_urls': evidence_urls, 'input_sha256': input_hashes,
        'file_modes_checked': all('mode' in item for item in entries.values()),
        'archive_downloaded': False, 'archive_sha256_independently_recomputed': False}


def verify(args, c):
    c.need('expected_pins', matches(HEX40, args.expected_provider) and matches(HEX40, args.expected_consumer) and
           re.fullmatch(r'TEST03-RUN-[0-9]{8}-[0-9]{2}', args.expected_run) is not None)
    report = unwrap(decode(read(args.e2e)), ['report', 'e2e', 'retained_e2e', 'TEST03_E2E_REPORT'],
                    lambda x: x.get('schema') == 'test03-concurrent-e2e-v1')
    relay = unwrap(decode(read(args.relay)), ['receipt', 'relay_receipt', 'ROOT_ADMIN_RELAY'],
                   lambda x: x.get('operation') == 'RUN_TEST03_E2E')
    c.need('authenticated_relay_admission', relay.get('operation') == 'RUN_TEST03_E2E' and
           relay.get('source_revision') == args.expected_provider and
           relay.get('testboke_revision') == args.expected_consumer and
           relay.get('test03_run_id') == args.expected_run and relay.get('state') == 'SUCCEEDED' and
           relay.get('exit_code') == 0 and relay.get('timed_out') is False and relay.get('output_truncated') is False and
           relay.get('root_probe_verified') is True and relay.get('test03_e2e_verified') is True and
           relay.get('test03_execution_memory_verified') is True)
    c.need('report_scope', report.get('status') == 'PASS' and report.get('e2e_pass') is True and
           report.get('source_revision') == args.expected_provider and report.get('testboke_revision') == args.expected_consumer and
           report.get('run_id') == args.expected_run and report.get('execution_enabled') is True and
           report.get('simulation') is False and report.get('lean_executed') is True)
    check_counts(c, 'global_checks', report)
    c.need('aggregate_worker_checks', type(report.get('worker_checks')) is int and report['worker_checks'] > 0 and
           report.get('worker_checks_passed') == report['worker_checks'])
    workers = report.get('workers')
    c.need('six_slots', isinstance(workers, list) and len(workers) == 6 and
           {row.get('slot') for row in workers} == {f'{i:02d}' for i in range(1, 7)})
    verified = [verify_worker(args, report, row, c) for row in sorted(workers, key=lambda x: x['slot'])]
    for key in ['registration_id', 'lease_id', 'worker_id', 'container_identity', 'environment_sha256',
                'attempt_id', 'job_id', 'branch', 'commit_sha', 'artifact_id',
                'binary_sha256_from_authenticated_netcup']:
        c.need('six_distinct_' + key, len({row[key] for row in verified}) == 6)
    concurrency = report['concurrency']
    intervals = concurrency.get('compiler_intervals')
    c.need('six_source_intervals', isinstance(intervals, list) and len(intervals) == 6 and
           {item.get('slot') for item in intervals} == {row['slot'] for row in verified} and
           concurrency.get('shared_ordering_clock') == 'authorized-netcup-host-monotonic' and
           concurrency.get('evidence') == 'AUTHENTICATED_COMPILER_PROCESS_INTERVALS' and
           concurrency.get('compiler_id') == 'compiler_1' and concurrency.get('submission_index') == 12)
    by_slot = {row['slot']: row for row in verified}
    for item in intervals:
        c.need('interval_bound_' + item['slot'], all(item.get(key) == by_slot[item['slot']][key]
               for key in ['attempt_id', 'job_id', 'receipt_sha256', 'compile_timing']))
    overlap_ms = min(row['compile_timing']['finished_monotonic_ms'] for row in verified) - max(
        row['compile_timing']['started_monotonic_ms'] for row in verified)
    c.need('six_real_source_processes_overlap', overlap_ms > 0 and concurrency.get('all_six_overlap') is True and
           concurrency.get('peak_compilers') == 6 and type(concurrency.get('overlap_duration_seconds')) in {int, float} and
           abs(concurrency['overlap_duration_seconds'] - overlap_ms / 1000) <= 0.000001)
    return {'schema': 'test03-static-github-readback-v1', 'status': 'PASS', 'checks': len(c.names),
        'verified_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'source_revision': args.expected_provider, 'testboke_revision': args.expected_consumer,
        'run_id': args.expected_run, 'workers': verified, 'source_overlap_seconds': overlap_ms / 1000,
        'local_lean_executed': False, 'application_code_executed': False, 'archive_downloaded': False,
        'archive_sha256_independently_recomputed': False,
        'archive_sha256_evidence': 'Authenticated Netcup publisher complete-byte GitHub readback receipt',
        'github_verification': 'Independent ref, parent, tree, diff, blob metadata, source and manifest byte checks',
        'execution_evidence_sha256': {'e2e': sha(read(args.e2e)), 'relay': sha(read(args.relay))},
        'proof_verified': False, 'certified_admission': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--e2e', type=Path, required=True)
    parser.add_argument('--relay', type=Path, required=True)
    parser.add_argument('--github-dir', type=Path, required=True)
    parser.add_argument('--expected-provider', required=True)
    parser.add_argument('--expected-consumer', required=True)
    parser.add_argument('--expected-run', default='TEST03-RUN-20261126-01')
    args = parser.parse_args()
    checks = Checks()
    try:
        result = verify(args, checks)
    except Invalid as error:
        result = {'schema': 'test03-static-github-readback-v1', 'status': 'FAIL',
                  'checks': len(checks.names), 'failure': str(error)}
    except (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError) as error:
        result = {'schema': 'test03-static-github-readback-v1', 'status': 'FAIL',
                  'checks': len(checks.names), 'failure': 'INPUT_SHAPE_OR_READ_ERROR',
                  'exception_type': type(error).__name__}
    print(json.dumps(result, sort_keys=True, ensure_ascii=False, allow_nan=False))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
