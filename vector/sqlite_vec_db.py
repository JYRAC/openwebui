"""Open WebUI用 sqlite-vec アダプタ(非公式)。バイナリ量子化で候補を絞り、float32で並べ直す。"""

import json
import os
import re
import sqlite3
from contextlib import closing

import sqlite_vec

from open_webui.env import DATA_DIR
from open_webui.retrieval.vector.main import GetResult, SearchResult, VectorDBBase
from open_webui.retrieval.vector.utils import iter_filter_conditions, process_metadata

DB_PATH = os.environ.get('SQLITE_VEC_PATH', f'{DATA_DIR}/sqlite_vec_v2.db')
OVERSAMPLE = int(os.environ.get('SQLITE_VEC_OVERSAMPLE', '20'))


class SqliteVecClient(VectorDBBase):
    def __init__(self):
        # bitsを大きな列より前に置き、索引だけで1段目を読めるようにする
        self._run(
            'CREATE TABLE IF NOT EXISTS items('
            'collection TEXT, id TEXT, bits BLOB, metadata TEXT, text TEXT, vector BLOB,'
            'PRIMARY KEY(collection, id))'
        )
        self._run('CREATE INDEX IF NOT EXISTS items_bits ON items(collection, bits)')
        for key in ('file_id', 'hash'):
            self._run(
                f'CREATE INDEX IF NOT EXISTS items_{key} ON items'
                f'(collection, json_extract(metadata, \'$."{key}"\'))'
            )

    def _run(self, sql, params=(), many=False):
        # 呼び出しごとに接続する(Open WebUIは複数スレッドから呼ぶため)
        with closing(sqlite3.connect(DB_PATH, timeout=30)) as conn:
            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
            conn.execute('PRAGMA journal_mode=WAL')
            with conn:
                if many:
                    conn.executemany(sql, params)
                    return []
                return conn.execute(sql, params).fetchall()

    def _where(self, collection_name, filter=None, ids=None):
        sql, params = 'WHERE collection = ?', [collection_name]
        if ids:
            sql += f' AND id IN ({",".join("?" * len(ids))})'
            params += ids
        for key, op, value in iter_filter_conditions(filter):
            # キーはSQLに埋め込むので検査する(式インデックスを使うため)
            if not re.fullmatch(r'[A-Za-z0-9_\-]+', key):
                raise ValueError(f'Unsupported metadata key: {key!r}')
            column = f'json_extract(metadata, \'$."{key}"\')'
            if op == '$eq':
                sql += f' AND {column} IS ?'
                params.append(value)
            elif value:
                sql += f' AND {column} IN ({",".join("?" * len(value))})'
                params += value
            else:
                sql += ' AND 0'
        return sql, params

    def has_collection(self, collection_name):
        return bool(self._run('SELECT 1 FROM items WHERE collection = ? LIMIT 1', (collection_name,)))

    def list_collections(self):
        return [r[0] for r in self._run('SELECT DISTINCT collection FROM items')]

    def delete_collection(self, collection_name):
        self._run('DELETE FROM items WHERE collection = ?', (collection_name,))

    def upsert(self, collection_name, items):
        rows = []
        for item in items:
            i = item if isinstance(item, dict) else item.model_dump()
            vector = sqlite_vec.serialize_float32(i['vector'])
            rows.append((
                collection_name,
                i['id'],
                # バイナリ量子化は次元数が8の倍数のときだけ
                vector if len(i['vector']) % 8 == 0 else None,
                json.dumps(process_metadata(i['metadata'] or {})),
                i['text'],
                vector,
            ))
        self._run(
            'INSERT OR REPLACE INTO items VALUES '
            '(?1, ?2, CASE WHEN ?3 IS NULL THEN NULL ELSE vec_quantize_binary(?3) END, ?4, ?5, ?6)',
            rows,
            many=True,
        )

    insert = upsert

    def search(self, collection_name, vectors, filter=None, limit=10):
        where, params = self._where(collection_name, filter)
        ids, docs, metas, scores = [], [], [], []
        for v in vectors:
            blob = sqlite_vec.serialize_float32(v)
            k = -1 if limit is None else limit
            source, source_params = where, params
            if len(v) % 8 == 0 and limit is not None:
                source = (
                    'WHERE rowid IN (SELECT rowid FROM items '
                    f'{where} ORDER BY vec_distance_hamming('
                    'vec_bit(bits), vec_quantize_binary(?)) LIMIT ?)'
                )
                source_params = [*params, blob, limit * OVERSAMPLE]
            rows = self._run(
                'SELECT id, text, metadata, vec_distance_cosine(vector, ?) AS d '
                f'FROM items {source} ORDER BY d LIMIT ?',
                [blob, *source_params, k],
            )
            ids.append([r[0] for r in rows])
            docs.append([r[1] for r in rows])
            metas.append([json.loads(r[2]) for r in rows])
            # Open WebUIは 0〜1(大きいほど近い)を期待する
            scores.append([1 - (1 if r[3] is None else r[3]) / 2 for r in rows])
        return SearchResult(ids=ids, documents=docs, metadatas=metas, distances=scores)

    def query(self, collection_name, filter, limit=None):
        where, params = self._where(collection_name, filter)
        rows = self._run(
            f'SELECT id, text, metadata FROM items {where} LIMIT ?',
            [*params, -1 if limit is None else limit],
        )
        if not rows:
            return None
        return GetResult(
            ids=[[r[0] for r in rows]],
            documents=[[r[1] for r in rows]],
            metadatas=[[json.loads(r[2]) for r in rows]],
        )

    def get(self, collection_name):
        return self.query(collection_name, {})

    def delete(self, collection_name, ids=None, filter=None):
        if not ids and not filter:
            return
        where, params = self._where(collection_name, filter, ids)
        self._run(f'DELETE FROM items {where}', params)

    def reset(self):
        self._run('DELETE FROM items')
