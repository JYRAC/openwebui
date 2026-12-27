"""Drive のテキストと権限から rag.db を作り、rag-db フォルダに置く。
公開ログになりうるので、文書名・ID・メールアドレスは出力しない。"""
import hashlib, json, os, sqlite3, sys, tempfile, time
from pathlib import Path

import requests
import sqlite_vec

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import casdoor
from extract import EXTRACTORS, extract
from rag_search import tokens

API = 'https://www.googleapis.com/drive/v3'
EXPORT = {
    'application/vnd.google-apps.document': 'text/plain',
    'application/vnd.google-apps.spreadsheet': 'text/csv',  # 先頭のシートだけ
    'application/vnd.google-apps.presentation': 'text/plain',
}
EDITORS = {'writer', 'fileOrganizer', 'organizer'}
ALL = {'supportsAllDrives': 'true'}


class Drive:
    def __init__(self, key_json):
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_info(
            json.loads(key_json), scopes=['https://www.googleapis.com/auth/drive'])
        self.s = AuthorizedSession(creds)
        self.skipped = 0  # 対象外の形式

    def call(self, step, method, url, **kw):
        r = self.s.request(method, url, timeout=120, **kw)
        if not r.ok:
            raise SystemExit(f'Drive API 失敗: {step} HTTP {r.status_code}')
        return r

    def pages(self, step, url, key, params):
        while True:
            data = self.call(step, 'GET', url, params=params).json()
            yield from data.get(key, [])
            if not data.get('nextPageToken'):
                return
            params = {**params, 'pageToken': data['nextPageToken']}

    def children(self, folder):
        params = {**ALL, 'includeItemsFromAllDrives': 'true', 'pageSize': 100,
                  'q': f"'{folder}' in parents and trashed=false",
                  'fields': 'nextPageToken,files(id,name,mimeType,webViewLink)'}
        return self.pages('一覧', f'{API}/files', 'files', params)

    def walk(self, folder):
        for f in self.children(folder):
            if f['mimeType'] == 'application/vnd.google-apps.folder':
                yield from self.walk(f['id'])
            elif f['mimeType'] in EXPORT or f['mimeType'] in EXTRACTORS or f['mimeType'].startswith('text/'):
                yield f
            else:
                self.skipped += 1

    def text(self, f):
        if f['mimeType'] in EXPORT:
            r = self.call('書き出し', 'GET', f"{API}/files/{f['id']}/export",
                          params={'mimeType': EXPORT[f['mimeType']]})
        else:
            r = self.call('取得', 'GET', f"{API}/files/{f['id']}", params={**ALL, 'alt': 'media'})
        if f['mimeType'] in EXTRACTORS:
            try:
                return extract(f['mimeType'], r.content)
            except Exception as e:  # 壊れている、暗号化されている等。名前は出さない
                print(f'抽出に失敗した文書があります: {type(e).__name__}', file=sys.stderr)
                return ''
        return r.content.decode('utf-8-sig', errors='replace')

    def editors(self, f):
        params = {**ALL, 'pageSize': 100,
                  'fields': 'nextPageToken,permissions(type,role,emailAddress,deleted)'}
        return {p['emailAddress'].lower()
                for p in self.pages('権限一覧', f"{API}/files/{f['id']}/permissions", 'permissions', params)
                if p.get('role') in EDITORS and p.get('type') in ('user', 'group')
                and p.get('emailAddress') and not p.get('deleted')}

    def find(self, folder, name):
        return next((f['id'] for f in self.children(folder) if f['name'] == name), None)

    def download(self, file_id):
        return self.call('前回DBの取得', 'GET', f'{API}/files/{file_id}', params={**ALL, 'alt': 'media'}).content

    def upload(self, folder, name, data):
        file_id = self.find(folder, name)
        if not file_id:
            file_id = self.call('作成', 'POST', f'{API}/files', params=ALL,
                                json={'name': name, 'parents': [folder]}).json()['id']
        self.call('アップロード', 'PATCH', f'https://www.googleapis.com/upload/drive/v3/files/{file_id}',
                  params={**ALL, 'uploadType': 'media'}, data=data)


def split(text, size=800, overlap=100):
    text = text.strip()
    return [text[i:i + size] for i in range(0, max(len(text) - overlap, 1), size - overlap)] if text else []


def embed(texts):
    url = (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID']}"
           '/ai/run/@cf/baai/bge-m3')
    out = []
    for i in range(0, len(texts), 50):
        r = requests.post(url, json={'text': texts[i:i + 50]}, timeout=120,
                          headers={'Authorization': f"Bearer {os.environ['CF_API_TOKEN']}"})
        if not r.ok:
            raise SystemExit(f'Workers AI 失敗: HTTP {r.status_code}')
        out += [sqlite_vec.serialize_float32(v) for v in r.json()['result']['data']]
    return out


def previous(path):
    """前回の DB から (文書数, 本文→ベクトル) を取り出す。"""
    db = sqlite3.connect(path)
    count = db.execute('SELECT count(*) FROM documents').fetchone()[0]
    cache = dict(db.execute('SELECT content, embedding FROM chunks'))
    db.close()
    return count, cache


def build(path, docs, cache, members, embedder=embed):
    """docs: (id, name, link, text, editors) の一覧。members: casdoor.memberships の結果。"""
    db = sqlite3.connect(path)
    db.executescript((ROOT / 'app/schema.sql').read_text())
    new = list(dict.fromkeys(c for d in docs for c in split(d[3]) if c not in cache))
    cache = {**cache, **dict(zip(new, embedder(new)))}
    emails, pairs = members
    db.executemany('INSERT INTO users VALUES (?)', [(e,) for e in emails])
    db.executemany('INSERT INTO user_groups VALUES (?,?)', list(pairs))
    for doc_id, name, link, text, editors in docs:
        db.execute('INSERT INTO documents VALUES (?,?,?)', (doc_id, name, link))
        for email in editors:
            db.execute('INSERT OR IGNORE INTO document_acl VALUES (?,?)', (doc_id, email))
        for chunk in split(text):
            cid = db.execute('INSERT INTO chunks(document_id, content, embedding) VALUES (?,?,?)',
                             (doc_id, chunk, cache[chunk])).lastrowid
            db.execute('INSERT INTO fts(rowid, tokens) VALUES (?,?)', (cid, ' '.join(tokens(f'{name} {chunk}'))))
    db.commit()
    db.close()
    return len(new)


def main():
    drive = Drive(os.environ['GDRIVE_SA_KEY'])
    source, target = os.environ['RAG_SOURCE_FOLDER_ID'], os.environ['RAG_DB_FOLDER_ID']
    members = casdoor.fetch()  # 失敗したら、ここで止める
    docs = [(f['id'], f['name'], f.get('webViewLink', ''), drive.text(f), drive.editors(f))
            for f in drive.walk(source)]
    if not docs:
        raise SystemExit(f'対象の文書が 0 件です(対象外の形式: {drive.skipped} 件)。フォルダIDと共有設定を確認してください。')
    with tempfile.TemporaryDirectory() as tmp:
        cache = {}
        old_id = drive.find(target, 'rag.db')
        if old_id and (data := drive.download(old_id)):
            Path(tmp, 'old.db').write_bytes(data)
            count, cache = previous(f'{tmp}/old.db')
            if len(docs) < count * 0.7 and os.environ.get('ALLOW_SHRINK') != 'true':
                raise SystemExit('文書が 3 割超減りました。意図した削除なら allow_shrink を付けて再実行してください。')
        embedded = build(f'{tmp}/rag.db', docs, cache, members)
        data = Path(tmp, 'rag.db').read_bytes()
        manifest = {'synced_at': int(time.time()), 'sha256': hashlib.sha256(data).hexdigest()}
        drive.upload(target, 'rag.db', data)
        drive.upload(target, 'manifest.json', json.dumps(manifest).encode())
    hidden = sum(1 for d in docs if not d[4])
    empty = sum(1 for d in docs if not d[3].strip())
    print(f'OK documents={len(docs)} new_chunks={embedded} without_editors={hidden} '
          f'empty_text={empty} skipped={drive.skipped} users={len(members[0])} memberships={len(members[1])}')


if __name__ == '__main__':
    main()
