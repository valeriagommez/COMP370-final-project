import csv
import random

SOURCE_FILE = '../data/ctv_mexico/clean_ctv_mexico_all.csv'
FINAL_FILE = '../data/ctv_mexico/ctv_mexico_selected.csv'
TARGET = 64 # articles per outlet

domains = {
            'Mexico News Daily': 'mexiconewsdaily.com',
            'CTV News': 'ctvnews.ca',
}

# randomly pick 64 articles per news outlet
def select():
    random.seed(2026)

    with open(SOURCE_FILE, encoding='utf-8', newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['Title']]   # skip empty months

    final = []
    for curDomain in domains:
        # group by month
        by_month = {}
        for curRow in rows:
            if curRow['Outlet'] == curDomain:
                by_month.setdefault(curRow['Month'], []).append(curRow)
        for month_key in by_month:
            random.shuffle(by_month[month_key])

        picked = []

        # pick 1 article from each month (if there are any), then pick 2nd
        while len(picked) < TARGET:
            months_left = sorted(m for m in by_month if by_month[m])
            if not months_left:
                break
            needed = TARGET - len(picked)
            if needed < len(months_left):
                # pick remaining articles evenly
                step = len(months_left) / needed
                start = random.random() * step
                months_left = [months_left[int(start + i * step)] for i in range(needed)]
                
            for month in months_left:
                picked.append(by_month[month].pop())

        print(curDomain, ':', len(picked), 'picked from', len(by_month), 'months')
        
        if len(picked) < TARGET:
            print('   Not enough articles for', curDomain)
        final += sorted(picked, key=lambda r: r['Published'])

    with open(FINAL_FILE, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['Title', 'Snippet', 'Date_published', 'News_outlet', 'URL'])
        for r in final:
            writer.writerow([r['Title'], r['Snippet'], r['Published'], r['Outlet'], r['URL']])

    print('Saved', len(final), 'articles to', FINAL_FILE)

select()