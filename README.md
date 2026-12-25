# openwebui（作りかけ）

Casdoor と同じ外側（ゲート、NetBird、OpenBao Agent、Litestream）に Open WebUI slim を載せる。

## 入っているもの
コンテナ一式、権限つき検索（`app/`）、ツール登録用 `tool.py`、起動テスト。

## まだ無いもの
- デプロイ用ワークフロー、render.yaml、watchdog
- 同期 Actions（rag.db と manifest.json の作成）
- 添付 PDF のフィルター

## 用意するもの
- OpenBao `secrets/openwebui/config`: webui_secret_key, oauth_client_id, oauth_client_secret, cf_account_id, cf_api_token, netbird_config_b64
- rclone のバケット: openwebui-db, openwebui-files（平文）, rag-db
- NetBird ACL: OpenBao、rclone、Casdoor 内部口 A
- Render の環境変数: Casdoor の render.yaml の GATE_*、NB_HOSTNAME、OPENBAO_NB_ADDR を openwebui 用にする

## 注意
起動テストは Open WebUI 単体。NetBird、Agent、Litestream、rclone の分のメモリは含まない。
