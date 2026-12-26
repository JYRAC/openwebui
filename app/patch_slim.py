"""slim で弾かれる PDF と Office のアップロードを、仮の本文で通す。"""
from pathlib import Path

p = Path('/app/backend/open_webui/retrieval/loaders/main.py')
s = p.read_text()
old = """                raise HTTPException(
                    503,
                    'This file type requires an external document extractor in slim."""
new = """                if file_ext in ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'odp']:
                    from attach_placeholder import PlaceholderLoader

                    return PlaceholderLoader()
""" + old
assert s.count(old) == 1, 'パッチ位置が見つかりません'
p.write_text(s.replace(old, new))
