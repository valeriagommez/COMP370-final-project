import sys
from pathlib import Path

# make the parent folder (scripts/) importable, so `fetch_articles` can be found
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fetch_articles import CollectArticles

c = CollectArticles(
    'api_token.txt',
    {'Fox News': 'foxnews.com', 'CBC News': 'cbc.ca'},
    'fox_cbc',
)

# c.collect(dry_run=True)     # preview only; change to c.collect() for a real run
c.collect()
# c.clean()
c.summary()