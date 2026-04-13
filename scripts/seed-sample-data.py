from pathlib import Path
import requests

base = 'http://127.0.0.1:8765'
items = [
    'buy dog food and dishwasher tablets',
    'call mom tomorrow afternoon',
    'idea: build a tiny dashboard for today and tiny wins',
    'remember to book dentist sometime next week',
]

for item in items:
    response = requests.post(f'{base}/api/ingest/text', json={'text': item}, timeout=10)
    response.raise_for_status()
    print('seeded:', item)
