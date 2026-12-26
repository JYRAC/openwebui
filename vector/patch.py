from pathlib import Path

base = Path('/app/backend/open_webui/retrieval/vector')


def patch(name, old, new):
    p = base / name
    s = p.read_text()
    assert s.count(old) == 1, f'{name}: パッチ位置が見つかりません'
    p.write_text(s.replace(old, new))


patch('type.py', "    CHROMA = 'chroma'\n", "    CHROMA = 'chroma'\n    SQLITE_VEC = 'sqlite-vec'\n")
patch('factory.py', "            case VectorType.CHROMA:\n",
      "            case VectorType.SQLITE_VEC:\n"
      "                from open_webui.retrieval.vector.dbs.sqlite_vec_db import SqliteVecClient\n\n"
      "                return SqliteVecClient()\n"
      "            case VectorType.CHROMA:\n")
# slim版の「pgvectorのみ」という制限に sqlite-vec を追加
patch('factory.py', 'if USE_SLIM and vector_type != VectorType.PGVECTOR:',
      'if USE_SLIM and vector_type not in (VectorType.PGVECTOR, VectorType.SQLITE_VEC):')
