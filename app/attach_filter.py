"""PDF と Office の添付を、文字抽出せずにそのままモデルへ渡すフィルター。"""
import asyncio
import base64
import os

from open_webui.models.files import Files
from open_webui.storage.provider import Storage

TYPES = {
    'pdf': 'application/pdf',
    'doc': 'application/msword',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'xls': 'application/vnd.ms-excel',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'ppt': 'application/vnd.ms-powerpoint',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    'odt': 'application/vnd.oasis.opendocument.text',
    'ods': 'application/vnd.oasis.opendocument.spreadsheet',
    'odp': 'application/vnd.oasis.opendocument.presentation',
}
MAX_TOTAL = 10 * 1024 * 1024  # 512 MB の枠を守るための上限


def _read(path):
    local = Storage.get_file(path)
    if os.path.getsize(local) > MAX_TOTAL:
        return None
    with open(local, 'rb') as f:
        return f.read()


class Filter:
    async def inlet(self, body: dict, __metadata__: dict = None, __user__: dict = None) -> dict:
        files = (__metadata__ or {}).get('files') or []
        parts, rest, total = [], [], 0
        for item in files:
            record = None
            if item.get('type') == 'file' and item.get('id'):
                record = await Files.get_file_by_id(item['id'])
            mime = TYPES.get(record.filename.rsplit('.', 1)[-1].lower()) if record else None
            if not mime:
                rest.append(item)  # テキストなどは本体の処理に任せる
                continue
            # 自分がアップロードしたファイルだけを読む
            if record.user_id != __user__['id']:
                raise Exception('この添付ファイルは利用できません。')
            data = await asyncio.to_thread(_read, record.path)
            total += len(data) if data is not None else MAX_TOTAL + 1
            if total > MAX_TOTAL:
                raise Exception('PDF と Office の添付は合計 10 MB までです。')
            url = f'data:{mime};base64,{base64.b64encode(data).decode()}'
            parts.append({'type': 'image_url', 'image_url': {'url': url}})

        if not parts:
            return body
        message = next(m for m in reversed(body['messages']) if m.get('role') == 'user')
        content = message.get('content') or ''
        if isinstance(content, str):
            content = [{'type': 'text', 'text': content}]
        message['content'] = content + parts
        files[:] = rest  # 本体が仮の本文を差し込まないように外す
        return body
