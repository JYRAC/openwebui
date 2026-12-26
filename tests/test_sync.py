import json, os, sys, tempfile, time
from pathlib import Path
root = Path(__file__).resolve().parents[1]
d = tempfile.mkdtemp(); os.environ['RAG_DIR'] = d
sys.path[:0] = [str(root / 'sync'), str(root / 'app')]
import sync, rag_search, sqlite_vec

docs = [('1', '経費', 'u', '経費精算は月末までです。', {'a@x'}), ('2', '秘密', 'u', '経費の秘密。', set())]
fake = lambda texts: [sqlite_vec.serialize_float32([1, 0])] * len(texts)
assert sync.build(f'{d}/rag.db', docs, {}, fake) == 2
count, cache = sync.previous(f'{d}/rag.db')
assert count == 2 and sync.build(f'{d}/again.db', docs, cache, fake) == 0
Path(d, 'manifest.json').write_text(json.dumps({'synced_at': time.time()}))
assert [r['name'] for r in rag_search.query(['経費'], [1, 0], 'a@x')] == ['経費']
assert rag_search.query(['経費'], [1, 0], 'b@x') == []
assert len(sync.split('あ' * 2000)) == 3
print('OK')
