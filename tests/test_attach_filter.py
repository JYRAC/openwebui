import asyncio, sys, tempfile, types
from pathlib import Path

tmp = Path(tempfile.mkdtemp()) / 'a.docx'; tmp.write_bytes(b'PK-test')
record = types.SimpleNamespace(filename='a.docx', user_id='u1', path=str(tmp))
text = types.SimpleNamespace(filename='b.txt', user_id='u1', path='')

async def get_file_by_id(i): return {'1': record, '2': text}[i]

for name in ('open_webui', 'open_webui.models', 'open_webui.storage'):
    sys.modules[name] = types.ModuleType(name)
sys.modules['open_webui.models.files'] = types.SimpleNamespace(Files=types.SimpleNamespace(get_file_by_id=get_file_by_id))
sys.modules['open_webui.storage.provider'] = types.SimpleNamespace(Storage=types.SimpleNamespace(get_file=lambda p: p))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from attach_filter import Filter

def run(user):
    meta = {'files': [{'type': 'file', 'id': '1'}, {'type': 'file', 'id': '2'}]}
    body = {'messages': [{'role': 'user', 'content': 'q'}]}
    out = asyncio.run(Filter().inlet(body, meta, {'id': user}))
    return out['messages'][0]['content'], meta['files']

content, rest = run('u1')
assert content[1]['image_url']['url'].startswith('data:application/vnd.openxml')
assert [f['id'] for f in rest] == ['2']
try:
    run('u2'); raise SystemExit('other user read the file')
except Exception as e:
    assert '利用できません' in str(e)
print('OK')
