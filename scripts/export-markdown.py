from pathlib import Path
import sqlite3

root = Path(__file__).resolve().parents[1]
db_path = root / 'data' / 'dev' / 'chaos.db'
out_path = root / 'data' / 'dev' / 'exports' / 'captures.md'
out_path.parent.mkdir(parents=True, exist_ok=True)

conn = sqlite3.connect(db_path)
rows = conn.execute('select created_at, transcript, ai_type, ai_summary from capture_items order by created_at desc').fetchall()

with out_path.open('w', encoding='utf-8') as f:
    f.write('# CHA_OS Captures

')
    for created_at, transcript, ai_type, ai_summary in rows:
        f.write(f'## {created_at}

')
        f.write(f'- Transcript: {transcript}
')
        f.write(f'- Type: {ai_type or "unprocessed"}
')
        if ai_summary:
            f.write(f'- Summary: {ai_summary}
')
        f.write('
')

print(f'Wrote {out_path}')
