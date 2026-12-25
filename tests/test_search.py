import json, os, sqlite3, sys, tempfile, time
from pathlib import Path
root = Path(__file__).resolve().parents[1]
d = tempfile.mkdtemp(); os.environ['RAG_DIR'] = d
sys.path.insert(0, str(root / 'app'))
import rag_search, sqlite_vec

db = sqlite3.connect(f'{d}/rag.db')
db.executescript((root / 'app/schema.sql').read_text())
db.executemany('INSERT INTO users VALUES (?)', [('a@x',), ('b@x',)])
db.execute("INSERT INTO user_groups VALUES ('a@x', 'g@x')")
for i, (doc, who, text) in enumerate([('d1', 'g@x', '経費精算の手順'), ('d2', 'b@x', '経費の秘密'), ('d3', None, '権限なしの経費')], 1):
    db.execute('INSERT INTO documents VALUES (?,?,?)', (doc, doc, ''))
    if who: db.execute('INSERT INTO document_acl VALUES (?,?)', (doc, who))
    db.execute('INSERT INTO chunks VALUES (?,?,?,?)', (i, doc, text, sqlite_vec.serialize_float32([1, 0])))
    db.execute('INSERT INTO fts(rowid, tokens) VALUES (?,?)', (i, ' '.join(rag_search.tokens(text))))
db.commit()

def manifest(t): Path(d, 'manifest.json').write_text(json.dumps({'synced_at': t}))
def names(email): return [r['name'] for r in rag_search.query(['経費'], [1, 0], email)]

manifest(time.time())
assert names('a@x') == ['d1'] and names('A@X') == ['d1']
assert names('b@x') == ['d2']
assert names('nobody@x') == []
manifest(0)
try: names('a@x'); raise SystemExit('stale DB was used')
except RuntimeError: pass
print('OK')
