"""All official release lines qualify; lifecycle remains descriptive metadata."""
import re
import json
from pathlib import Path

ADMISSION = "official-upstream"


def admitted(lifecycle, line, admission=None, eol_date=None):
    return bool(re.fullmatch(r"[0-9]+\.[0-9]+", line or "")) and admission == ADMISSION


def admitted_row(row):
    return admitted(row.get("lifecycle"), row.get("line"), row.get("admission"))


def archive_integrity(artifact):
    """Keep upstream verification separate from an explicit operator acceptance."""
    sha = artifact.get('sha512')
    if isinstance(sha, str) and re.fullmatch(r'[0-9a-f]{128}', sha):
        return {'sha512': sha, 'basis': 'upstream-sha512'}
    exceptions = json.loads((Path(__file__).resolve().parent / 'data/accepted-archives.json').read_text())
    for accepted in exceptions['archives']:
        if artifact == accepted['artifact'] and re.fullmatch(r'[0-9a-f]{128}', accepted['local_sha512']):
            return {'sha512': accepted['local_sha512'], 'basis': 'operator-accepted',
                    'accepted_on': exceptions['accepted_on'], 'reason': exceptions['reason']}
    raise ValueError('Archive is quarantined: no valid upstream SHA-512 or explicit archive acceptance')
