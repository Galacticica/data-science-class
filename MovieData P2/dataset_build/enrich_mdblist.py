"""Fill missing RT critic scores via MDBList batches; reuse one SQLite cache.

API: https://api.mdblist.com/docs/
Only ratings[].source == 'tomatoes' is eligible, never 'audience' or score.
"""
import argparse
import csv
import hashlib
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

from build_dataset import ROOT, COLUMNS, connection, settings, write_csv


class MDBListStopped(RuntimeError):
    """A credential, quota or transport failure: save progress and stop."""


def critic_score(payload):
    for rating in payload.get('ratings') or []:
        if rating.get('source') != 'tomatoes':
            continue
        value = rating.get('value')
        if value is None or isinstance(value, bool):
            continue
        try:
            score = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(score) and 0 <= score <= 100:
            return int(score) if score.is_integer() else score
    return None


def identity(payload, provider):
    value = (payload.get('ids') or {}).get(provider)
    return str(value) if value is not None else None


class MDBListClient:
    def __init__(self, key, max_requests):
        self.key = key
        self.max_requests = max_requests
        self.requests = 0
        self.rate = {}

    def fetch_batch(self, provider, ids):
        if not self.key:
            raise MDBListStopped('Set MDBLIST_API_KEY in MovieData P2/.env.')
        url = f'https://api.mdblist.com/{provider}/movie/?' + urllib.parse.urlencode({'apikey': self.key})
        body = json.dumps({'ids': ids}).encode('utf-8')
        for attempt in range(3):
            if self.requests >= self.max_requests:
                raise MDBListStopped('Configured request cap reached; rerun to continue.')
            self.requests += 1
            try:
                request = urllib.request.Request(url, data=body, method='POST', headers={
                    'Content-Type': 'application/json', 'Accept': 'application/json',
                    'User-Agent': 'MovieDataP2 academic dataset collector'})
                with urllib.request.urlopen(request, timeout=45) as response:
                    self.rate = {h: response.headers[h] for h in
                                 ('X-RateLimit-Limit', 'X-RateLimit-Remaining', 'X-RateLimit-Reset')
                                 if h in response.headers}
                    payload = json.load(response)
                if not isinstance(payload, list) or any(not isinstance(x, dict) for x in payload):
                    raise MDBListStopped('Unexpected MDBList response shape; nothing from this batch was cached.')
                requested = set(ids)
                matched = {}
                for record in payload:
                    media_id = identity(record, provider)
                    if media_id not in requested:
                        raise MDBListStopped('MDBList returned an unexpected/missing ID; batch was not cached.')
                    if record.get('type') not in (None, 'movie'):
                        raise MDBListStopped('MDBList returned a non-movie record; batch was not cached.')
                    if media_id in matched:
                        raise MDBListStopped('MDBList returned a duplicate ID; batch was not cached.')
                    matched[media_id] = record
                return matched
            except urllib.error.HTTPError as error:
                if error.code in (401, 403):
                    raise MDBListStopped(f'MDBList rejected the credential/access (HTTP {error.code}).') from None
                if error.code == 429:
                    retry = error.headers.get('Retry-After', 'unknown')
                    raise MDBListStopped(f'MDBList rate/quota limit reached; Retry-After: {retry} seconds. Rerun after reset.') from None
                if error.code not in (500, 502, 503, 504) or attempt == 2:
                    raise MDBListStopped(f'MDBList HTTP {error.code}; progress retained.') from None
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt == 2:
                    raise MDBListStopped('MDBList connection failed after three attempts; progress retained.') from None
            except (ValueError, UnicodeError):
                raise MDBListStopped('MDBList returned invalid JSON; batch was not cached.') from None
            time.sleep(2 ** attempt)


def read_csv(name):
    with ((ROOT.parent if name == 'movies_1970_2025.csv' else ROOT) / name).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def save(rows, sources, summary):
    write_csv(ROOT.parent / 'movies_1970_2025.csv', rows, COLUMNS)
    write_csv(ROOT / 'movie_sources.csv', sources, list(sources[0]))
    coverage = [{'Field': c, 'Present': sum(r[c] not in (None, '') for r in rows),
                 'Missing': sum(r[c] in (None, '') for r in rows), 'Total': len(rows)} for c in COLUMNS]
    write_csv(ROOT / 'field_coverage.csv', coverage, ['Field', 'Present', 'Missing', 'Total'])
    report_path = ROOT / 'collection_report.json'
    report = json.loads(report_path.read_text(encoding='utf-8'))
    report['fields'] = coverage
    report['mdblist_last_run'] = summary
    report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--max-requests', type=int, default=1000, help='Cap on HTTP attempts, including retries; 0 uses only the cache.')
    parser.add_argument('--batch-size', type=int, default=200, help='Movies per documented batch request (1–200).')
    parser.add_argument('--max-movies', type=int, help='Optional cap on uncached movie lookups for a trial run.')
    parser.add_argument('--refresh-missing', action='store_true', help='Make fresh requests for blank scores even when a prior lookup is cached.')
    args = parser.parse_args()
    if args.max_requests < 0 or not 1 <= args.batch_size <= 200 or (args.max_movies is not None and args.max_movies < 0):
        parser.error('Use a nonnegative cap and a batch size between 1 and 200.')
    rows = read_csv('movies_1970_2025.csv')
    sources = read_csv('movie_sources.csv')
    if not rows or len(rows) != len(sources) or any((r['Movie'], r['Year']) != (s['Movie'], s['Year']) for r,s in zip(rows, sources)):
        raise SystemExit('Dataset/source rows do not align; no requests or edits made.')
    db = connection()
    db.execute('CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at TEXT NOT NULL)')
    client = MDBListClient(settings().get('MDBLIST_API_KEY'), args.max_requests)
    pending = defaultdict(list)
    filled = 0

    def apply(i, payload, fetched_at, provider, media_id):
        nonlocal filled
        value = critic_score(payload)
        if value is None:
            return
        rows[i]['RottenTomatoes'] = value
        field_sources = json.loads(sources[i]['FieldSources'])
        field_sources['RottenTomatoes'] = (f'MDBList ratings.tomatoes.value (RT critic percentage); '
            f'fetched {fetched_at}; https://api.mdblist.com/{provider}/movie/{media_id}/')
        sources[i]['FieldSources'] = json.dumps(field_sources, ensure_ascii=False)
        sources[i]['MissingFields'] = '; '.join(c for c in COLUMNS if rows[i][c] in (None, ''))
        filled += 1

    for i, source in enumerate(sources):
        if rows[i]['RottenTomatoes'] not in (None, ''):
            continue
        if source['IMDbID']:
            provider, media_id = 'imdb', source['IMDbID']
        elif source['TMDBID']:
            provider, media_id = 'tmdb', source['TMDBID']
        else:
            provider, media_id = source.get('RatingLookupProvider'), source.get('RatingLookupID')
        if not media_id:
            continue
        cached = db.execute('SELECT payload,fetched_at FROM responses WHERE key=?', (f'mdblist:{provider}:{media_id}',)).fetchone()
        if cached and not args.refresh_missing:
            apply(i, json.loads(cached[0]), cached[1], provider, media_id)
        else:
            pending[provider].append((i, media_id))
    for items in pending.values():
        items.sort(key=lambda x: hashlib.sha256(x[1].encode()).digest())
    print(f'MDBList: {sum(map(len,pending.values()))} films queued for API lookup; {filled} scores restored from cache.', flush=True)
    looked_up = 0
    stop_reason = None
    try:
        for provider, items in pending.items():
            for offset in range(0, len(items), args.batch_size):
                batch = items[offset:offset+args.batch_size]
                if args.max_movies is not None:
                    batch = batch[:max(0, args.max_movies-looked_up)]
                if not batch or client.requests >= args.max_requests:
                    break
                if client.rate.get('X-RateLimit-Remaining') == '0':
                    raise MDBListStopped('MDBList daily allowance exhausted; rerun after the reported reset.')
                records = client.fetch_batch(provider, list(dict.fromkeys(media_id for _,media_id in batch)))
                fetched_at = datetime.now(timezone.utc).isoformat()
                with db:
                    for i, media_id in batch:
                        # A successful batch can omit an unknown ID. Cache that
                        # negative lookup so it is not requested on every rerun.
                        payload = records.get(media_id, {'not_found': True})
                        db.execute('INSERT OR REPLACE INTO responses VALUES (?,?,?)',
                                   (f'mdblist:{provider}:{media_id}', json.dumps(payload, ensure_ascii=False), fetched_at))
                for i, media_id in batch:
                    apply(i, records.get(media_id, {}), fetched_at, provider, media_id)
                looked_up += len(batch)
                print(f'MDBList: checked {looked_up} films in {client.requests} requests; added {filled} scores.', flush=True)
    except MDBListStopped as error:
        stop_reason = str(error)
        print(stop_reason, flush=True)
    except KeyboardInterrupt:
        stop_reason = 'Interrupted; completed batches retained. Rerun to resume.'
        print(stop_reason, flush=True)
    summary = {'utc': datetime.now(timezone.utc).isoformat(), 'scores_added': filled,
               'movies_looked_up': looked_up, 'http_attempts': client.requests,
               'refresh_missing': args.refresh_missing,
               'stop_reason': stop_reason, 'rate_limit_headers': client.rate}
    save(rows, sources, summary)
    print(f'MDBList added {filled} scores; {sum(r["RottenTomatoes"] in (None, "") for r in rows)} still missing.', flush=True)


if __name__ == '__main__':
    main()
