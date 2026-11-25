'''
Script to get articles from https://www.thenewsapi.com

Response Objects
meta : {
        found               The number of articles found for the request.
        returned            The number of articles returned on the page. This is useful to determine the end of the result set as if this is lower than limit, there are no more articles after this page.
        limit               The limit based on the limit parameter.
        page                The page number based on the page parameter.
        }
data : {
        uuid                The unique identifier for an article in our system. Store this and use it to find specific articles using our single article endpoint.
        title               The article title.
        description	        The article meta description.
        keywords	        The article meta keywords.
        snippet	            The first 60 characters of the article body.
        url	                The URL to the article.
        image_url	        The URL to the article image.
        language	        The language of the source.
        published_at	    The datetime the article was published.
        source	            The domain of the source.
        categories	        Array of strings which the source is categorized as.
        relevance_score	    Relevance score based on the search parameter. If the search parameter is not used, this will be null.
        }

GET Parameters:
- api_token
- search 
    'Joe Biden' : return all articles which match the search term within the title or body of the article
- locale: 'ca', 'us', 'mex
- language (use 'en')
- published_after
- published_before
    Supported formats include: Y-m-d\TH:i:s | Y-m-d\TH:i | Y-m-d\TH | Y-m-d | Y-m | Y
    Examples: 2026-11-24T17:32:50 | 2026-11-24T17:32 | 2026-11-24T17 | 2026-11-24 | 2026-11 | 2026
- limit (2 per month)
'''

import http.client
import urllib.parse
import json
from pathlib import Path

TOKEN = Path("api_token.txt").read_text(encoding="utf-8").strip()
FIGURE = 'Joe Biden'

domains = {
            'Fox News':            'foxnews.com',
            'CBC News':            'cbc.ca',
            'Mexico News Daily':   'mexiconewsdaily.com',
            'The Globe and Mail':  'theglobeandmail.com',
            'Wall Street Journal': 'wsj.com',
            'Forbes':              'forbes.com',
            'ABC News':            'abcnews.go.com',
            'CNN':                 'cnn.com'
}

locales = {
            'USA':    'us',
            'Canada': 'ca',
            'Mexico': 'mx'
}

languages = {
            'english': 'en'
}

months_published = {
            'jan': {'after': '-01-01', 'before': '-01-31'},
            'feb': {'after': '-02-01', 'before': '-02-28'},
            'mar': {'after': '-03-01', 'before': '-03-31'},
            'apr': {'after': '-04-01', 'before': '-04-30'},
            'may': {'after': '-05-01', 'before': '-05-31'},
            'jun': {'after': '-06-01', 'before': '-06-30'},
            'jul': {'after': '-07-01', 'before': '-07-31'},
            'aug': {'after': '-08-01', 'before': '-08-31'},
            'sep': {'after': '-09-01', 'before': '-09-30'},
            'oct': {'after': '-10-01', 'before': '-10-31'},
            'nov': {'after': '-11-01', 'before': '-11-30'},
            'dec': {'after': '-12-01', 'before': '-12-31'}
}

years = {
            2021: '2021', 
            2022: '2022', 
            2023: '2023', 
            2024: '2024', 
            2025: '2025'
}


connection = http.client.HTTPSConnection('api.thenewsapi.com')

# Change params as needed, put in a loop if needed
month = 'feb'
params = urllib.parse.urlencode({
            'api_token':          TOKEN,
            'search':             FIGURE,
            'domains':            domains['ABC News'],
            'published_after' :   years[2021] + months_published[month]['after'],
            'published_before':   years[2021] + months_published[month]['before'],
            # 'locale':      ,    
            # 'language':    ,
            'limit': 1          # limit is 3 if parameter is removed 
        })

connection.request('GET', '/v1/news/all?{}'.format(params))

response = connection.getresponse()
data = json.loads(response.read().decode('utf-8'))

print(data)