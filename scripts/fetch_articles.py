"""
Collect articles about a political figure from https://www.thenewsapi.com
between 2021-01-20 and 2025-01-20, one request per outlet per month.

Usage from a script (see scripts/fox_cbc/fetch_fox_cbc.py):

    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # scripts/
    from fetch_articles import CollectArticles

    c = CollectArticles('api_token.txt',
                        {'Fox News': 'foxnews.com', 'CBC News': 'cbc.ca'},
                        'fox_cbc')
    c.collect(dry_run=True)    # preview only, uses no API tokens
    c.collect()                # real run
    c.summary()                # what did we get, per outlet / year / month

Or from the command line:

    python fetch_articles.py --name fox_cbc --outlets "Fox News" "CBC News" --dry-run
    python fetch_articles.py --name fox_cbc --outlets "Fox News" "CBC News"
    python fetch_articles.py --name fox_cbc --outlets "Fox News" "CBC News" --summary
    python fetch_articles.py --name mine --outlets "Politico=politico.com"   # outlet not in KNOWN_OUTLETS

Files written to <project>/data/<name>/, one set per outlet (Fox News -> fox_news):
    fox_news_all.csv         every candidate article (raw, resumable)
    clean_fox_news_all.csv   same, newlines / extra spaces removed
    fox_news_log.csv         per request: month, articles returned, articles available
    summary_<name>.csv       the summary report, then a per outlet/month table (from summary())
"""

import argparse
import csv
import http.client
import json
import re
import sys
import time
import urllib.parse
from datetime import date
from pathlib import Path

API_HOST = 'api.thenewsapi.com'
API_PATH = '/v1/news/all'

START = date(2021, 1, 20)   # start of Biden's presidency
END = date(2025, 1, 20)     # end of Biden's presidency

COLUMNS = ['Title', 'Snippet', 'Published', 'Outlet', 'Month', 'URL', 'UUID']
LOG_COLUMNS = ['Month', 'Returned', 'Available', 'FetchedOn']
MONTH_ABBR = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

KNOWN_OUTLETS = {
    'Fox News':            'foxnews.com',
    'CBC News':            'cbc.ca',
    'CTV News':            'ctvnews.ca',
    'Mexico News Daily':   'mexiconewsdaily.com',
    'The Globe and Mail':  'theglobeandmail.com',
    'Wall Street Journal': 'wsj.com',
    'Forbes':              'forbes.com',
    'ABC News':            'abcnews.go.com',
    'CNN':                 'cnn.com',
}

# HTTP statuses after which there is no point continuing (bad token, plan/daily limit, ...)
STOP_STATUSES = {401, 402, 403, 429}


def slugify(name):
    """'Fox News' -> 'fox_news'  (used in file names)"""
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')


def find_project_root():
    """Nearest folder above this script that contains a 'data' folder.
    Makes paths independent of the directory the script is run from."""
    here = Path(__file__).resolve().parent
    for p in [here, *here.parents]:
        if (p / 'data').is_dir():
            return p
    return here.parent


def month_windows(start=START, end=END):
    """Yield (month_key, published_after, published_before) for each calendar
    month, clipped to [start, end]. e.g. ('2021-01', '2021-01-20', '2021-02-01')"""
    y, m = start.year, start.month
    while date(y, m, 1) < end:
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        after = max(date(y, m, 1), start)
        before = min(date(ny, nm, 1), end)
        yield f'{y}-{m:02d}', after.isoformat(), before.isoformat()
        y, m = ny, nm


def parse_outlets(items):
    """['Fox News', 'Politico=politico.com'] -> {'Fox News': 'foxnews.com', 'Politico': 'politico.com'}"""
    lookup = {k.lower(): (k, v) for k, v in KNOWN_OUTLETS.items()}
    result = {}
    for item in items:
        if '=' in item:
            name, domain = (s.strip() for s in item.split('=', 1))
        elif item.lower() in lookup:
            name, domain = lookup[item.lower()]
        else:
            raise ValueError(f'Unknown outlet "{item}". Known: {", ".join(KNOWN_OUTLETS)}. '
                             f'Or pass it as "Name=domain.com".')
        result[name] = domain
    return result


class CollectArticles:
    def __init__(self, token, outlets, output, figure='"Joe Biden"',
                 root=None, limit=3, pause=2):
        '''
        token:   path of the file holding the thenewsapi token, e.g. "api_token.txt".
                 A relative path is looked for in the current folder, next to this
                 script, then in the project root.
        outlets: {display name: domain}, e.g. {'Fox News': 'foxnews.com', 'CBC News': 'cbc.ca'}
        output:  folder name inside data/, e.g. "fox_cbc" -> data/fox_cbc/
                 Each outlet gets its own files there: fox_news_all.csv, cbc_news_all.csv, ...
        figure:  search term (quotes = exact phrase)
        root:    project folder (the one containing data/). Auto-detected if None.
        limit:   articles per request (3 is the max on the free plan)
        pause:   seconds to wait between requests
        '''
        if not outlets:
            raise ValueError('outlets is empty')
        slugs = [slugify(n) for n in outlets]
        if len(set(slugs)) != len(slugs):
            raise ValueError('Two outlets have the same file name: ' + ', '.join(outlets))

        self.token_file = token
        self.outlets = outlets
        self.output = output
        self.figure = figure
        self.limit = limit
        self.pause = pause

        self.root = Path(root).resolve() if root else find_project_root()
        self.out_dir = self.root / 'data' / output / 'fetched'
        self.files = {
            name: {
                'raw':   self.out_dir / f'{slugify(name)}_all.csv',         # all possible articles
                'clean': self.out_dir / f'clean_{slugify(name)}_all.csv',   # cleaned version
                'log':   self.out_dir / f'{slugify(name)}_log.csv',         # per-request counts
            } for name in outlets
        }
        self.summary_file = self.out_dir / f'summary_{output}.csv'

    # ---------- helpers ----------
    def _load_token(self):
        p = Path(self.token_file)
        candidates = [p] if p.is_absolute() else [
            Path.cwd() / p, Path(__file__).resolve().parent / p, self.root / p]
        for c in candidates:
            if c.is_file():
                return c.read_text(encoding='utf-8').strip()
        raise FileNotFoundError('Token file not found. Looked in:\n  ' +
                                '\n  '.join(str(c) for c in candidates))

    def _read_progress(self, name):
        """What is already saved for this outlet: finished months and seen article ids."""
        done, seen = set(), set()
        raw = self.files[name]['raw']
        if raw.exists():
            with open(raw, encoding='utf-8', newline='') as f:
                for row in csv.DictReader(f):
                    done.add(row['Month'])
                    seen.add(row['UUID'])
        return done, seen

    def _get(self, connection, params, max_retries=5):
        """GET one page. Waits and retries on the per-minute rate limit (429).
        Returns (connection, status, data)."""
        for _ in range(max_retries):
            try:
                connection.request('GET', f'{API_PATH}?{params}')
                response = connection.getresponse()
                raw = response.read().decode('utf-8')
            except (http.client.HTTPException, OSError) as e:
                print('   connection problem (%s), reconnecting...' % e)
                connection.close()
                connection = http.client.HTTPSConnection(API_HOST)
                time.sleep(5)
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                data = {'error': {'message': 'non-JSON response: ' + raw[:200]}}
            if response.status == 429:
                print('   rate limit (per minute) hit, waiting 60 seconds...')
                time.sleep(60)
                continue
            return connection, response.status, data
        return connection, 429, {'error': {'message': 'gave up after repeated failures'}}

    # ---------- main steps ----------
    def collect(self, dry_run=False, max_requests=None):
        '''
        dry_run:      only print the requests that would be made (no API call, no token needed)
        max_requests: stop after this many API calls (protects your daily quota)
        '''
        progress = {name: self._read_progress(name) for name in self.outlets}
        windows = list(month_windows())
        todo = [(name, key, after, before)
                for name in self.outlets
                for key, after, before in windows
                if key not in progress[name][0]]

        if dry_run:
            for name, key, after, before in todo:
                print(f'[dry run] {name} ({self.outlets[name]}) {key}: {after} -> {before}')
            print(f'\n{len(todo)} request(s) would be made; '
                  f'{len(self.outlets) * len(windows) - len(todo)} month(s) already done.')
            print(f'Output folder: {self.out_dir}')
            return

        token = self._load_token()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        for name in self.outlets:
            for kind, header in (('raw', COLUMNS), ('log', LOG_COLUMNS)):
                path = self.files[name][kind]
                if not path.exists():
                    with open(path, 'w', encoding='utf-8', newline='') as f:
                        csv.writer(f).writerow(header)

        connection = http.client.HTTPSConnection(API_HOST)
        made = 0
        for name, key, after, before in todo:
            if max_requests is not None and made >= max_requests:
                print(f'Reached --max-requests ({max_requests}). Run again to continue.')
                return

            params = urllib.parse.urlencode({
                'api_token':        token,
                'search':           self.figure,
                'domains':          self.outlets[name],
                'language':         'en',
                'published_after':  after,
                'published_before': before,
                'limit':            self.limit,
            })
            connection, status, data = self._get(connection, params)
            made += 1

            if status >= 400 or 'error' in data:
                err = data.get('error')
                msg = err.get('message') if isinstance(err, dict) else err
                print(name, key, f'ERROR {status}:', msg)
                if status in STOP_STATUSES:
                    print('Stopping (bad token or limit reached). Run again later; '
                          'finished months are skipped.')
                    return
                continue

            articles = data.get('data', [])
            available = data.get('meta', {}).get('found', '')
            print(name, key, '->', len(articles), 'articles',
                  '({} available)'.format(available if available != '' else '?'))

            seen = progress[name][1]
            with open(self.files[name]['raw'], 'a', encoding='utf-8', newline='') as f:
                writer = csv.writer(f)
                for a in articles:
                    if a['uuid'] in seen:
                        continue
                    seen.add(a['uuid'])
                    writer.writerow([
                        a.get('title', ''),
                        a.get('snippet') or a.get('description') or '',
                        (a.get('published_at') or '')[:10],
                        name,
                        key,
                        a.get('url', ''),
                        a['uuid'],
                    ])
                # marker so an empty month is not requested again
                if not articles:
                    writer.writerow(['', '', '', name, key, '', f'EMPTY-{name}{key}'])

            with open(self.files[name]['log'], 'a', encoding='utf-8', newline='') as f:
                csv.writer(f).writerow([key, len(articles), available, date.today().isoformat()])

            time.sleep(self.pause)

    def clean(self):
        '''Remove newlines / repeated spaces; writes one clean file per outlet.'''
        def clean_line(text):
            return ' '.join((text or '').split())

        for name in self.outlets:
            raw, clean = self.files[name]['raw'], self.files[name]['clean']
            if not raw.exists():
                print('Nothing to clean yet for', name)
                continue
            with open(raw, encoding='utf-8', newline='') as f:
                reader = csv.DictReader(f)
                columns = reader.fieldnames
                rows = [{k: clean_line(v) for k, v in r.items()} for r in reader]
            with open(clean, 'w', encoding='utf-8', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
            print('Wrote', clean)

    def summary(self, save=True):
        '''
        Print, per outlet: articles per month (grid), per year, months with no
        articles, months not fetched yet. Also saves the same report, followed by a
        per-month table, in summary_<output>.csv.

        Grid legend:  number = articles retrieved   0 = fetched but empty   . = not fetched yet
        '''
        keys = [k for k, _, _ in month_windows()]
        years = sorted({k[:4] for k in keys})
        csv_rows, totals = [], []
        report = []   # the printed report, also saved at the top of summary_<output>.csv

        def emit(*parts):
            text = ' '.join(str(p) for p in parts)
            print(text)
            report.extend(text.split('\n'))

        for name in self.outlets:
            counts, fetched, available = {}, set(), {}
            raw, log = self.files[name]['raw'], self.files[name]['log']
            if raw.exists():
                with open(raw, encoding='utf-8', newline='') as f:
                    for row in csv.DictReader(f):
                        fetched.add(row['Month'])
                        if not row['UUID'].startswith('EMPTY-'):
                            counts[row['Month']] = counts.get(row['Month'], 0) + 1
            if log.exists():
                with open(log, encoding='utf-8', newline='') as f:
                    for row in csv.DictReader(f):
                        available[row['Month']] = row['Available']

            def status(k):
                if k not in fetched:
                    return 'not fetched'
                return 'articles' if counts.get(k, 0) else 'empty'

            empty = [k for k in keys if status(k) == 'empty']
            todo = [k for k in keys if status(k) == 'not fetched']
            with_articles = [k for k in keys if status(k) == 'articles']
            total = sum(counts.values())

            emit(f'\n=== {name} ({self.outlets[name]}) ===')
            emit(f'Articles retrieved: {total}')
            emit(f'Months: {len(keys)} total | {len(with_articles)} with articles | '
                  f'{len(empty)} empty | {len(todo)} not fetched yet')
            if empty:
                emit('Empty months:', ', '.join(empty))
            if todo:
                emit('Not fetched yet:', todo[0] if len(todo) == 1 else f'{todo[0]} ... {todo[-1]} ({len(todo)} months)')
            known = [int(v) for k, v in available.items() if v.isdigit() and k in fetched]
            if known:
                emit(f'Articles available on the API for the {len(known)} months with a log entry: '
                      f'{sum(known)} (we keep at most {self.limit} per month)')

            emit('\n      ' + ''.join(f'{m:>4}' for m in MONTH_ABBR) + '  | Total Empty Left')
            for y in years:
                cells, y_total, y_empty, y_left = [], 0, 0, 0
                for mi in range(12):
                    k = f'{y}-{mi + 1:02d}'
                    if k not in keys:
                        cells.append('   -')   # outside the 2021-01-20 .. 2025-01-20 window
                        continue
                    s = status(k)
                    n = counts.get(k, 0)
                    y_total += n
                    y_empty += s == 'empty'
                    y_left += s == 'not fetched'
                    cells.append(f'{"." if s == "not fetched" else n:>4}')
                emit(f'{y}  ' + ''.join(cells) + f'  | {y_total:>5} {y_empty:>5} {y_left:>4}')

            for k in keys:
                csv_rows.append([name, k, k[:4], status(k), counts.get(k, 0), available.get(k, '')])
            totals.append((name, total, len(with_articles), len(empty), len(todo)))

        if len(totals) > 1:
            emit('\n=== All outlets ===')
            emit(f'{"Outlet":<24}{"Articles":>9}{"Months+":>9}{"Empty":>7}{"Left":>6}')
            for n, t, w, e, l in totals:
                emit(f'{n:<24}{t:>9}{w:>9}{e:>7}{l:>6}')

        if save:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            with open(self.summary_file, 'w', encoding='utf-8', newline='') as f:
                w = csv.writer(f)
                while report and not report[0].strip():
                    report.pop(0)
                for line in report:          # one report line per row (a single cell)
                    w.writerow([line] if line else [])
                w.writerow([])
                w.writerow(['Outlet', 'Month', 'Year', 'Status', 'Retrieved', 'Available'])
                w.writerows(csv_rows)
            print('\nWrote', self.summary_file)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--name', required=True, help='output folder name, e.g. fox_cbc -> data/fox_cbc/')
    ap.add_argument('--outlets', nargs='+', required=True,
                    help='known outlet names and/or "Name=domain.com"')
    ap.add_argument('--token', default='api_token.txt', help='token file (default: api_token.txt)')
    ap.add_argument('--figure', default='"Joe Biden"', help='search term (default: "Joe Biden")')
    ap.add_argument('--root', help='project folder containing data/ (auto-detected by default)')
    ap.add_argument('--dry-run', action='store_true', help='print requests only; uses no API tokens')
    ap.add_argument('--summary', action='store_true', help='only print the summary of saved data')
    ap.add_argument('--max-requests', type=int, help='stop after this many API calls')
    args = ap.parse_args(argv)

    try:
        outlets = parse_outlets(args.outlets)
        c = CollectArticles(args.token, outlets, args.name, figure=args.figure, root=args.root)
        if args.summary:
            c.summary()
            return
        c.collect(dry_run=args.dry_run, max_requests=args.max_requests)
        if not args.dry_run:
            c.clean()
            c.summary()
    except (ValueError, FileNotFoundError) as e:
        sys.exit(str(e))


if __name__ == '__main__':
    main()
