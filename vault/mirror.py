"""Preserve one preferred glibc artifact per product line and architecture."""
import datetime as dt
import urllib.error

from .catalog import fetch, write_json
from .policy import admitted_row


def preferred_artifact(row, architecture):
    candidates = [a for a in row['artifacts'] if a['architecture'] == architecture
                  and not any(word in a['name'] for word in ('composite', 'aot', 'symbols'))]
    def priority(artifact):
        rid = artifact['rid']
        if rid.startswith('debian'):
            return (0, rid, artifact['name'])
        if rid.startswith('linux-'):
            return (1, rid, artifact['name'])
        if rid.startswith('ubuntu.'):
            # Prefer the newest explicitly versioned Ubuntu build if Debian is absent.
            distro = rid.split('-', 1)[0].split('.')[1:]
            return (2, tuple(-int(n) for n in distro), artifact['name'])
        return (3, rid, artifact['name'])
    return min(candidates, key=priority) if candidates else None


def mirror(catalog, products, architecture, cache, receipt):
    records = []
    for row in catalog['products']:
        if row['product'] not in products:
            continue
        if not admitted_row(row):
            raise ValueError('Mirror requires official-upstream admission; regenerate the catalog first')
        record = {'product': row['product'], 'line': row['line'], 'version': row['version'], 'track': row.get('track'),
                  'lifecycle': row['lifecycle'], 'admission': row.get('admission', 'unknown')}
        artifact = preferred_artifact(row, architecture)
        if artifact is None:
            record.update(status='unavailable', error='No matching glibc Linux artifact listed')
        else:
            record['artifact'] = artifact
            try:
                path = fetch(artifact, cache)
                record.update(status='verified', path=str(path), bytes=path.stat().st_size)
            except (OSError, ValueError, urllib.error.URLError) as error:
                record.update(status='unresolved', error=str(error))
        records.append(record)
        print(f"{row['product']} {row['version']}: {record['status']}", flush=True)
        write_json(receipt, {'schema_version': 1, 'catalog_as_of': catalog['as_of'],
                            'checked_at': dt.datetime.now(dt.timezone.utc).isoformat(),
                            'architecture': architecture, 'records': records})
    return all(record['status'] == 'verified' for record in records)
