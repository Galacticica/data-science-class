"""Look up films without IDs by exact TMDB title and year for rating queries.

Does not replace canonical source IDs or use fuzzy matches. Ambiguous and
unmatched records remain in rating_lookup_audit.csv for review.
"""
import concurrent.futures as futures
import argparse
import json
import re
import unicodedata
import urllib.parse
import urllib.request
import urllib.error
import threading
from datetime import datetime, timezone

from build_dataset import ROOT, TMDB, LOCK, connection, get_json, settings, write_csv
from enrich_mdblist import read_csv

STOP_SEARCH = threading.Event()


def normalized(title):
    return re.sub(r'[\W_]', '', unicodedata.normalize('NFKC', title).casefold())


def lookup(row, token, provider='tmdb'):
    title = re.sub(r'^Box Office Mojo\s*>\s*', '', row['Movie'], flags=re.I).strip()
    if provider == 'mdblist':
        return lookup_mdblist(row, title, token)
    params = urllib.parse.urlencode({'query': title, 'primary_release_year': row['Year'], 'include_adult': 'true'})
    url = TMDB + 'search/movie?' + params
    data = get_json(url, token=token) or {}
    matches = {r['id']: r for r in data.get('results', [])
               if (r.get('release_date') or '')[:4] == row['Year']
               and normalized(title) in {normalized(r.get('title') or ''), normalized(r.get('original_title') or '')}}
    match = next(iter(matches.values())) if len(matches) == 1 and data.get('total_pages', 1) == 1 else None
    return {'Movie': row['Movie'], 'Year': row['Year'], 'LookupTitle': title,
            'Status': 'unique exact title/year match' if match else 'ambiguous or no exact title/year match',
            'LookupProvider': 'tmdb' if match else '', 'LookupID': str(match['id']) if match else '',
            'MatchedTitle': match['title'] if match else '', 'MatchedReleaseDate': match['release_date'] if match else '',
            'SearchURL': url, 'CheckedAtUTC': datetime.now(timezone.utc).isoformat()}


def lookup_mdblist(row, title, key):
    params = urllib.parse.urlencode({'query': title, 'year': row['Year'], 'limit': 100})
    public_url = 'https://api.mdblist.com/search/movie?' + params
    db = connection()
    cached = db.execute('SELECT payload FROM responses WHERE key=?', (public_url,)).fetchone()
    if cached:
        data = json.loads(cached[0])
    else:
        if STOP_SEARCH.is_set():
            raise RuntimeError('MDBList searches stopped after a quota/access error')
        url = public_url + '&' + urllib.parse.urlencode({'apikey':key})
        req = urllib.request.Request(url,headers={'Accept':'application/json','User-Agent':'MovieDataP2 academic dataset collector'})
        try:
            with urllib.request.urlopen(req,timeout=45) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code in (401,403,429):
                STOP_SEARCH.set()
            retry = error.headers.get('Retry-After')
            suffix = f'; Retry-After {retry} seconds' if retry else ''
            raise RuntimeError(f'MDBList search HTTP {error.code}{suffix}') from None
        except (urllib.error.URLError,TimeoutError,OSError):
            raise RuntimeError('MDBList search network error') from None
        if not isinstance(data,dict) or not isinstance(data.get('search'),list):
            raise RuntimeError('Unexpected MDBList search response')
        with LOCK:
            db.execute('INSERT OR REPLACE INTO responses VALUES (?,?,?)',
                       (public_url,json.dumps(data,ensure_ascii=False),datetime.now(timezone.utc).isoformat()))
            db.commit()
    matches = [r for r in data['search'] if str(r.get('year'))==row['Year']
               and normalized(r.get('title') or '')==normalized(title)
               and r.get('type') in (None,'movie')]
    match = matches[0] if len(matches)==1 else None
    ids = (match or {}).get('ids') or {}
    imdb = ids.get('imdbid') or ids.get('imdb')
    tmdb = ids.get('tmdbid') or ids.get('tmdb')
    lookup_provider, media_id = ('imdb',imdb) if imdb else ('tmdb',tmdb)
    return {'Movie':row['Movie'],'Year':row['Year'],'LookupTitle':title,
            'Status':'unique exact title/year match' if media_id else 'ambiguous or no exact title/year match',
            'LookupProvider':lookup_provider if media_id else '', 'LookupID':str(media_id) if media_id else '',
            'MatchedTitle':match['title'] if match else '', 'MatchedReleaseDate':str(match['year']) if match else '',
            'SearchURL':public_url,'CheckedAtUTC':datetime.now(timezone.utc).isoformat()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider',choices=['tmdb','mdblist'],default='tmdb')
    args = parser.parse_args()
    rows = read_csv('movies_1970_2025.csv')
    sources = read_csv('movie_sources.csv')
    assert len(rows) == len(sources) and all((r['Movie'],r['Year']) == (s['Movie'],s['Year']) for r,s in zip(rows,sources))
    token = settings().get('TMDB_READ_ACCESS_TOKEN' if args.provider=='tmdb' else 'MDBLIST_API_KEY')
    if not token:
        raise SystemExit('Configure the selected provider credential in MovieData P2/.env.')
    pending = [(i,r) for i,(r,s) in enumerate(zip(rows,sources))
               if not r['RottenTomatoes'] and not s['IMDbID'] and not s['TMDBID'] and not s.get('RatingLookupID')]
    print(f'Checking {len(pending)} films with no canonical ID.', flush=True)
    audit, resolved = [], 0
    for source in sources:
        source.setdefault('RatingLookupProvider', '')
        source.setdefault('RatingLookupID', '')
    with futures.ThreadPoolExecutor(max_workers=8) as pool:
        jobs = {pool.submit(lookup,row,token,args.provider): (i,row) for i,row in pending}
        for number,job in enumerate(futures.as_completed(jobs),1):
            i,row = jobs[job]
            try:
                record = job.result()
            except Exception as error:
                record = {'Movie': row['Movie'], 'Year': row['Year'], 'LookupTitle': row['Movie'],
                          'Status': 'request failed: ' + str(error), 'LookupProvider': '', 'LookupID': '',
                          'MatchedTitle': '', 'MatchedReleaseDate': '', 'SearchURL': '',
                          'CheckedAtUTC': datetime.now(timezone.utc).isoformat()}
            audit.append(record)
            if record['LookupID']:
                resolved += 1
                sources[i]['RatingLookupProvider'] = record['LookupProvider']
                sources[i]['RatingLookupID'] = record['LookupID']
                note = f'Rating lookup resolved by unique exact {args.provider} title/year search; canonical source IDs preserved'
                if note not in sources[i]['Warnings']:
                    sources[i]['Warnings'] = '; '.join(filter(None,[sources[i]['Warnings'],note]))
            if number % 100 == 0 or number == len(pending):
                print(f'Searched {number}/{len(pending)}; resolved {resolved} lookup IDs.', flush=True)
    audit.sort(key=lambda r:(r['Year'],r['Movie']))
    if audit:
        audit_name = 'rating_lookup_audit.csv' if args.provider=='tmdb' else 'rating_lookup_audit_mdblist.csv'
        write_csv(ROOT/audit_name,audit,list(audit[0]))
    write_csv(ROOT/'movie_sources.csv',sources,list(sources[0]))
    report_path = ROOT/'collection_report.json'
    report = json.loads(report_path.read_text(encoding='utf-8'))
    report['rating_id_resolution_'+args.provider] = {'utc':datetime.now(timezone.utc).isoformat(),'searched':len(pending),'resolved':resolved,
                                     'request_failures':sum(r['Status'].startswith('request failed') for r in audit)}
    report_path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    failures = sum(r['Status'].startswith('request failed') for r in audit)
    print(f'Resolved {resolved}; {len(pending)-resolved} remain unverified; {failures} request failures/skips.',flush=True)


if __name__ == '__main__':
    main()
