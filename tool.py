# 管理画面（ツール）に貼る薄いコード。本体は app/rag_search.py
from rag_search import search


class Tools:
    async def search_documents(self, keywords: list[str], question: str, __user__: dict = None) -> str:
        """
        社内の共有文書を検索する。
        :param keywords: 検索キーワード
        :param question: 利用者の質問
        """
        return await search(keywords, question, __user__['email'])
