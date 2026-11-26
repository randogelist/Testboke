#!/usr/bin/env python3
"""Static Testboke validation: parse JSON/Python and reconstruct source bytes only."""
import argparse
import ast
import hashlib
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-pin', action='store_true')
    options = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    case = json.loads((root/'testcase.json').read_text())
    provenance = json.loads((root/'fixture/provenance.json').read_text())
    raw = (root/'fixture/fixture.json').read_bytes()
    fixture = json.loads(raw)
    reference = (root/'fixture/Target.reference.lean').read_bytes()
    assert hashlib.sha256(raw).hexdigest() == case['fixture_sha256'] == provenance['fixture_sha256']
    assert hashlib.sha256(reference).hexdigest() == fixture['final_source_sha256'] == provenance['source_sha256']
    pin = case['provider_commit']
    assert pin is None or re.fullmatch(r'[0-9a-f]{40}', pin)
    if options.require_pin:
        assert pin is not None, 'Exact provider pin required before runtime'
    assert case['api_origin'] == 'http://127.0.0.1:19436'
    assert case['profile'] == 'system-joint-dummy-api-v1'
    assert case['publication']['repository'] == 'randogelist/Testboke'
    assert case['simulation'] is True and case['lean_executed'] is False and case['proof_verified'] is False
    source = fixture['baseline_utf8']
    assert hashlib.sha256(source.encode()).hexdigest() == fixture['baseline_sha256']
    assert len(fixture['batches']) == 12
    assert [item['intentional_class'] for item in fixture['batches']] == ['WRONG', 'CORRECT'] * 6
    for number, batch in enumerate(fixture['batches'], 1):
        assert batch['sequence'] == number and batch['line_count'] == 25
        assert hashlib.sha256(source.encode()).hexdigest() == batch['expected_before_source_sha256']
        replacement = batch['replacement_utf8']
        assert replacement.count('\n') == 25 and replacement.endswith('\n') and '\r' not in replacement
        assert hashlib.sha256(replacement.encode()).hexdigest() == batch['replacement_sha256']
        lines = source.splitlines(keepends=True)
        start = batch['line_start_1based'] - 1
        lines[start:start + 25] = replacement.splitlines(keepends=True)
        source = ''.join(lines)
        assert hashlib.sha256(source.encode()).hexdigest() == batch['expected_after_source_sha256']
    assert source.encode() == reference
    ast.parse((root/'client/leaner.py').read_text())
    assert (root/'fixture/LICENSE.mathlib').is_file()
    print('TESTBOKE_STATIC_VALIDATION=PASS; CASES=1; BATCHES=12; WRONG=6; CORRECT=6; LINES_PER_BATCH=25')
    print('PROVIDER_PIN=' + (pin or 'UNRESOLVED_PREPARATION_ONLY'))
    print('RUNTIME=NOT_RUN; LEAN_EXECUTION=NONE; PUBLICATION=NOT_ESTABLISHED_BY_STATIC_CHECKS')


if __name__ == '__main__':
    main()
