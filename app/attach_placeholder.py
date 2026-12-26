from open_webui.retrieval.loaders.base import Document


class PlaceholderLoader:
    def load(self):
        return [Document(page_content='(このファイルは送信時にモデルへ直接渡します)', metadata={})]
