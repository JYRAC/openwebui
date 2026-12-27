"""権限つきハイブリッド検索。rag.db は読み取り専用で開く。"""
import asyncio, json, logging, os, re, sqlite3, time, unicodedata
from contextlib import closing
from functools import lru_cache

import httpx
import sqlite_vec
from sudachipy import Dictionary, SplitMode

DIR = os.environ.get('RAG_DIR', '/var/lib/rag')
MAX_AGE = 6 * 3600
# httpx の情報ログは URL(Cloudflare のアカウント ID を含む)を出すので止める
logging.getLogger('httpx').setLevel(logging.WARNING)


@lru_cache(maxsize=1)
def _dictionary():
    return Dictionary(dict='small')


def tokens(text):
    words = _dictionary().tokenizer().tokenize(unicodedata.normalize('NFKC', text), SplitMode.A)
    return [w.normalized_form().lower() for w in words if re.search(r'\w', w.surface())]


def query(keywords, vector, email):
    with open(f'{DIR}/manifest.json') as f:
        if time.time() - json.load(f)['synced_at'] > MAX_AGE:
            raise RuntimeError('検索データが古いため、検索を停止しています。')
    words = {t for k in keywords for t in tokens(k)}
    match = ' OR '.join('"%s"' % w.replace('"', '""') for w in words)
    allowed = ('c.document_id IN (SELECT document_id FROM document_acl WHERE principal IN '
               '(SELECT email FROM users WHERE email = :me UNION '
               'SELECT group_email FROM user_groups WHERE email = :me))')
    p = {'me': email.lower(), 'v': sqlite_vec.serialize_float32(vector), 'q': match}
    with closing(sqlite3.connect(f'file:{DIR}/rag.db?mode=ro', uri=True)) as db:
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        ranked = [db.execute(f'SELECT c.id FROM chunks c WHERE {allowed} '
                             'ORDER BY vec_distance_cosine(c.embedding, :v) LIMIT 30', p).fetchall()]
        if match:
            ranked.append(db.execute(
                'SELECT c.id FROM fts JOIN chunks c ON c.id = fts.rowid '
                f'WHERE fts MATCH :q AND {allowed} ORDER BY bm25(fts) LIMIT 30', p).fetchall())
        score = {}
        for rows in ranked:
            for rank, (cid,) in enumerate(rows, 1):
                score[cid] = score.get(cid, 0) + 1 / (60 + rank)
        out = []
        for cid in sorted(score, key=score.get, reverse=True)[:8]:
            name, link, content = db.execute(
                'SELECT d.name, d.link, c.content FROM chunks c JOIN documents d '
                'ON d.id = c.document_id WHERE c.id = ?', (cid,)).fetchone()
            out.append({'name': name, 'link': link, 'content': content})
        return out


async def search(keywords: list[str], question: str, email: str) -> str:
    url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID']}"
           '/ai/run/@cf/baai/bge-m3')
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(url, json={'text': [question]},
                              headers={'Authorization': f"Bearer {os.environ['CF_API_TOKEN']}"})
        r.raise_for_status()
    vector = r.json()['result']['data'][0]
    found = await asyncio.to_thread(query, keywords, vector, email)
    return json.dumps(found, ensure_ascii=False)
