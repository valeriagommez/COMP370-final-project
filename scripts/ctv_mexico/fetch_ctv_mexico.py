import http.client
import urllib.parse
import json
import csv
import time
from pathlib import Path

# TOKEN = Path("api_token.txt").read_text(encoding="utf-8").strip()
TOKEN = Path("api_token2.txt").read_text(encoding="utf-8").strip()
FIGURE = '"Joe Biden"'
OUTPUT_FILE = '../data/clean_ctv_mexico_all.csv'    # output file

domains = {
            'Mexico News Daily': 'mexiconewsdaily.com',
            # 'The Globe and Mail': 'theglobeandmail.com',
            'CTV News': 'ctvnews.ca',
}

months_published = {
            'jan': {'after': '-01-01', 'before': '-02-01'},
            'feb': {'after': '-02-01', 'before': '-03-01'},
            'mar': {'after': '-03-01', 'before': '-04-01'},
            'apr': {'after': '-04-01', 'before': '-05-01'},
            'may': {'after': '-05-01', 'before': '-06-01'},
            'jun': {'after': '-06-01', 'before': '-07-01'},
            'jul': {'after': '-07-01', 'before': '-08-01'},
            'aug': {'after': '-08-01', 'before': '-09-01'},
            'sep': {'after': '-09-01', 'before': '-10-01'},
            'oct': {'after': '-10-01', 'before': '-11-01'},
            'nov': {'after': '-11-01', 'before': '-12-01'},
            'dec': {'after': '-12-01', 'before': '-01-01'}
}

years = {
            2021: '2021',
            2022: '2022',
            2023: '2023',
            2024: '2024',
            2025: '2025'
}

CANDIDATES_FILE = '../data/ctv_mexico_all.csv'   # all possible articles
COLUMNS = ['Title', 'Snippet', 'Published', 'Outlet', 'Month', 'URL', 'UUID']

def collect():
    # remember what's already saved
    done_months = set()
    seen_uuids = set()

    if Path(CANDIDATES_FILE).exists():
        with open(CANDIDATES_FILE, encoding='utf-8', newline='') as f:
            for row in csv.DictReader(f):
                done_months.add((row['Outlet'], row['Month']))
                seen_uuids.add(row['UUID'])
    else:
        with open(CANDIDATES_FILE, 'w', encoding='utf-8', newline='') as f:
            csv.writer(f).writerow(COLUMNS)

    connection = http.client.HTTPSConnection('api.thenewsapi.com')

    for curDomain in domains:
        for yr in years:
            for month in months_published:
                # skip after jan 2025
                if yr == 2025 and month == 'feb': break

                month_key = years[yr] + months_published[month]['after'][:3]   
                if (curDomain, month_key) in done_months:
                    continue

                after  = years[yr] + months_published[month]['after']
                before_year = str(yr + 1) if month == 'dec' else years[yr]
                before = before_year + months_published[month]['before']

                # get only from jan 20 2021 to jan 20 2025
                if yr == 2021 and month == 'jan': after  = '2021-01-20'
                if yr == 2025 and month == 'jan': before = '2025-01-20'

                params = urllib.parse.urlencode({
                            'api_token':          TOKEN,
                            'search':             FIGURE,
                            'domains':            domains[curDomain],
                            'language':           'en',
                            'published_after' :   after,
                            'published_before':   before,
                            'limit': 3          # max
                        })

                while True:
                    connection.request('GET', '/v1/news/all?{}'.format(params))
                    response = connection.getresponse()
                    data = json.loads(response.read().decode('utf-8'))

                    # if too many requests
                    if response.status == 429:
                        print('   rate limit (per minute) hit, waiting 60 seconds...')
                        time.sleep(60)
                        continue
                    break

                # stop if daily limit is reached
                if 'error' in data:
                    print(curDomain, month_key, 'ERROR:', data['error'].get('message'))
                    if response.status == 402:
                        print('Daily limit reached. Run again tomorrow; finished months are skipped.')
                        return
                    continue

                articles = data.get('data', [])
                print(curDomain, month_key, '->', len(articles), 'articles',
                      '({} available)'.format(data.get('meta', {}).get('found', '?')))

                # write this month's articles
                with open(CANDIDATES_FILE, 'a', encoding='utf-8', newline='') as f:
                    writer = csv.writer(f)
                    for a in articles:
                        if a['uuid'] in seen_uuids:
                            continue
                        seen_uuids.add(a['uuid'])
                        writer.writerow([
                            a.get('title', ''),
                            a.get('snippet') or a.get('description') or '',
                            a.get('published_at', '')[:10],
                            curDomain,
                            month_key,
                            a.get('url', ''),
                            a['uuid'],
                        ])

                    # if there are no articles in a month
                    if not articles:
                        writer.writerow(['', '', '', curDomain, month_key, '', 'EMPTY-' + curDomain + month_key])

                time.sleep(2)


# for removing the newline characters
def clean() :
    def cleanLine(text):
        return ' '.join(text.split())

    with open(CANDIDATES_FILE, encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames
        rows = [{k: cleanLine(v) for k, v in r.items()} for r in reader]

    with open(OUTPUT_FILE, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

# calling the functions
collect()
clean()