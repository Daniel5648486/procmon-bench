"""Verify the exact Git candidate set and reject bundled binaries and private paths."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = frozenset("""
.dockerignore .gitignore .zenodo.json CITATION.cff Dockerfile LICENSE MANIFEST.in
Makefile README.md RELEASE_CHECKLIST.md pyproject.toml
evidence/PITFALL_EVIDENCE_REGISTRY.json evidence/SURVEY_SUMMARY.json
evidence/survey_schema.csv evidence/EXCLUSION_LOG.csv
scripts/build_evidence.py scripts/verify_release.py
src/procmon_bench/__init__.py src/procmon_bench/data_contract.py
src/procmon_bench/demo.py src/procmon_bench/protocol_v2.py src/procmon_bench/workflow.py
src/procmon_bench/generators/__init__.py src/procmon_bench/generators/random_onset.py
src/procmon_bench/monitors/__init__.py src/procmon_bench/monitors/base.py
tests/test_protocol_v2.py tests/test_workflow.py
""".split())
PRIVATE = re.compile(
    r'(?i)(?:[a-z]:[\\/](?:users|windows|onedrive)[\\/]|/home/[\w.-]+/|'
    r'-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{35,}|'
    r'AKIA[A-Z0-9]{16})'
)


def verify():
    tracked = subprocess.check_output(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT)
    names = frozenset(x.decode('utf-8') for x in tracked.split(b'\0') if x)
    if names != EXPECTED:
        raise ValueError(f'Unexpected candidates: {sorted(names - EXPECTED)}. Missing: {sorted(EXPECTED - names)}.')
    hashes = {}
    for name in sorted(names):
        f = ROOT / name
        if not f.resolve().is_relative_to(ROOT) or f.is_symlink():
            raise ValueError(f'Unexpected link: {name}')
        content = f.read_bytes()
        if len(content) > 200_000 or b'\0' in content or content.startswith((b'%PDF-', b'PK\x03\x04', b'\x1f\x8b')):
            raise ValueError(f'Binary or oversized release file: {name}')
        if PRIVATE.search(content.decode('utf-8-sig')) and name != 'scripts/verify_release.py':
            raise ValueError(f'Local machine path or token-like value: {name}')
        hashes[name] = hashlib.sha256(content).hexdigest()
    return hashes


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', type=Path, help='Write a checksum receipt outside the tracked release payload.')
    args = parser.parse_args()
    hashes = verify()
    if args.json:
        args.json.write_text(json.dumps(hashes, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f'Verified {len(hashes)} allowlisted UTF-8 files. Git candidates contain no PDFs, archives, or large data files.')
