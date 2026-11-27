import csv
from pathlib import Path

CANDIDATES_FILE = '../data/ctv_mexico_all.csv'
OUTPUT_FILE = '../data/clean_ctv_mexico_all.csv'

def clean(text):
    return ' '.join(text.split())

with open(CANDIDATES_FILE, encoding='utf-8', newline='') as f:
    reader = csv.DictReader(f)
    columns = reader.fieldnames
    rows = [{k: clean(v) for k, v in r.items()} for r in reader]

with open(OUTPUT_FILE, 'w', encoding='utf-8', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)

print('Cleaned', len(rows), 'rows')