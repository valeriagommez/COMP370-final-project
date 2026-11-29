import csv
import random
import sys
from pathlib import Path

# make the parent folder (scripts/) importable, so `fetch_articles` can be found
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fetch_articles import find_project_root, slugify, month_windows, MONTH_ABBR

OUTPUT = 'fox_cbc'                       # folder inside data/
OUTLETS = {'Fox News': 'foxnews.com',
           'CBC News': 'cbc.ca'}

TARGET = 64                              # articles per outlet

ROOT = find_project_root()
FETCHED_DIR = ROOT / 'data' / OUTPUT / 'fetched'
SELECTED_DIR = ROOT / 'data' / OUTPUT / 'selected'
SUMMARY_FILE = SELECTED_DIR / f'summary_selected_{OUTPUT}.csv'


# randomly pick 64 articles for one news outlet
def select(name):
    random.seed(2026)

    slug = slugify(name)
    source_file = FETCHED_DIR / f'{slug}_all.csv'
    final_file = SELECTED_DIR / f'{slug}_selected.csv'

    with open(source_file, encoding='utf-8', newline='') as f:
        all_rows = [r for r in csv.DictReader(f) if r['Outlet'] == name]
    fetched_months = {r['Month'] for r in all_rows}      # includes empty months
    rows = [r for r in all_rows if r['Title']]           # skip empty months

    # group by month
    by_month = {}
    for curRow in rows:
        by_month.setdefault(curRow['Month'], []).append(curRow)
    retrieved = {m: len(v) for m, v in by_month.items()}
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

    print(name, ':', len(picked), 'picked from', len(by_month), 'months')

    if len(picked) < TARGET:
        print('   Not enough articles for', name)
    picked = sorted(picked, key=lambda r: r['Published'])

    SELECTED_DIR.mkdir(parents=True, exist_ok=True)
    with open(final_file, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['Title', 'Snippet', 'Date_published', 'News_outlet', 'URL'])
        for r in picked:
            writer.writerow([r['Title'], r['Snippet'], r['Published'], r['Outlet'], r['URL']])

    print('Saved', len(picked), 'articles to', final_file)

    selected = {}
    for r in picked:
        selected[r['Month']] = selected.get(r['Month'], 0) + 1
    return {'name': name, 'retrieved': retrieved, 'selected': selected, 'fetched': fetched_months}


def summary(results):
    '''
    Print, per outlet, how many articles were selected in each month, and save the
    same report followed by a per-month table to summary_selected_<OUTPUT>.csv.

    Grid legend:  number = articles selected   0 = none selected   . = month not fetched
    Total   = articles selected that year
    Empty   = months where nothing was retrieved (nothing to pick from)
    Skipped = months that had articles but none were selected
    '''
    keys = [k for k, _, _ in month_windows()]
    years = sorted({k[:4] for k in keys})
    report, csv_rows, totals = [], [], []

    def emit(*parts):
        text = ' '.join(str(p) for p in parts)
        print(text)
        report.extend(text.split('\n'))

    for res in results:
        name, retrieved, selected, fetched = res['name'], res['retrieved'], res['selected'], res['fetched']

        def status(k):
            if k not in fetched:
                return 'not fetched'
            if not retrieved.get(k):
                return 'empty'
            return 'selected' if selected.get(k) else 'skipped'

        empty = [k for k in keys if status(k) == 'empty']
        skipped = [k for k in keys if status(k) == 'skipped']
        todo = [k for k in keys if status(k) == 'not fetched']
        with_sel = [k for k in keys if status(k) == 'selected']
        n_sel, n_ret = sum(selected.values()), sum(retrieved.values())

        emit(f'\n=== {name} ({OUTLETS[name]}) ===')
        emit(f'Articles selected: {n_sel} of {n_ret} retrieved (target {TARGET})')
        if n_sel < TARGET:
            emit(f'NOT ENOUGH ARTICLES: {TARGET - n_sel} short of the target')
        emit(f'Months: {len(keys)} total | {len(with_sel)} with selected articles | '
             f'{len(skipped)} skipped | {len(empty)} empty | {len(todo)} not fetched yet')
        if empty:
            emit('Empty months (nothing retrieved):', ', '.join(empty))
        if skipped:
            emit('Skipped months (articles available, none selected):', ', '.join(skipped))

        emit('\n      ' + ''.join(f'{m:>4}' for m in MONTH_ABBR) + '  | Total Empty Skipped')
        for y in years:
            cells, y_sel, y_empty, y_skip = [], 0, 0, 0
            for mi in range(12):
                k = f'{y}-{mi + 1:02d}'
                if k not in keys:
                    cells.append('   -')    # outside the 2021-01-20 .. 2025-01-20 window
                    continue
                s = status(k)
                n = selected.get(k, 0)
                y_sel += n
                y_empty += s == 'empty'
                y_skip += s == 'skipped'
                cells.append(f'{"." if s == "not fetched" else n:>4}')
            emit(f'{y}  ' + ''.join(cells) + f'  | {y_sel:>5} {y_empty:>5} {y_skip:>7}')

        for k in keys:
            csv_rows.append([name, k, k[:4], status(k), retrieved.get(k, 0), selected.get(k, 0)])
        totals.append((name, n_ret, n_sel, len(with_sel), len(skipped), len(empty)))

    if len(totals) > 1:
        emit('\n=== All outlets ===')
        emit(f'{"Outlet":<24}{"Retrieved":>10}{"Selected":>9}{"Months+":>9}{"Skipped":>9}{"Empty":>7}')
        for n, r, s, w, sk, e in totals:
            emit(f'{n:<24}{r:>10}{s:>9}{w:>9}{sk:>9}{e:>7}')

    SELECTED_DIR.mkdir(parents=True, exist_ok=True)
    with open(SUMMARY_FILE, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        while report and not report[0].strip():
            report.pop(0)
        for line in report:                  # one report line per row (a single cell)
            w.writerow([line] if line else [])
        w.writerow([])
        w.writerow(['Outlet', 'Month', 'Year', 'Status', 'Retrieved', 'Selected'])
        w.writerows(csv_rows)
    print('\nWrote', SUMMARY_FILE)


if __name__ == '__main__':
    summary([select(name) for name in OUTLETS])