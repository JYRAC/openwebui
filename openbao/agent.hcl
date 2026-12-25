# vault ブロック（接続先、証明書）は、entrypoint.sh が、経路に合わせて作って、この前に付ける。

auto_auth {
  method {
    type = "token_file"
    config = {
      token_file_path = "/tmp/vault-token"
    }
  }
}

env_template "GATE_S3_ACCESS_KEY" {
  contents = "{{ with secret \"kv/data/secrets/shared/rclone-gdrive\" }}{{ .Data.data.access_key }}{{ end }}"
}

env_template "GATE_S3_SECRET_KEY" {
  contents = "{{ with secret \"kv/data/secrets/shared/rclone-gdrive\" }}{{ .Data.data.secret_key }}{{ end }}"
}

env_template "GATE_POLICY_KEY" {
  contents = "{{ with secret \"kv/data/secrets/shared/gate\" }}{{ .Data.data.gate_policy_key }}{{ end }}"
}

env_template "WEBUI_SECRET_KEY" {
  contents = "{{ with secret \"kv/data/secrets/openwebui/config\" }}{{ .Data.data.webui_secret_key }}{{ end }}"
}

env_template "OAUTH_CLIENT_ID" {
  contents = "{{ with secret \"kv/data/secrets/openwebui/config\" }}{{ .Data.data.oauth_client_id }}{{ end }}"
}

env_template "OAUTH_CLIENT_SECRET" {
  contents = "{{ with secret \"kv/data/secrets/openwebui/config\" }}{{ .Data.data.oauth_client_secret }}{{ end }}"
}

env_template "CF_ACCOUNT_ID" {
  contents = "{{ with secret \"kv/data/secrets/openwebui/config\" }}{{ .Data.data.cf_account_id }}{{ end }}"
}

env_template "CF_API_TOKEN" {
  contents = "{{ with secret \"kv/data/secrets/openwebui/config\" }}{{ .Data.data.cf_api_token }}{{ end }}"
}

# Open WebUI 本体（/server）は、ゲートが起動する（Dockerfile の GATE_CHILD_CMD）。
# ゲートは、`env -u` を通して起動する。Agent が OpenBao に出るための設定（SOCKS5 のプロキシ、
# OpenBao 向けの BAO_*）を、ゲートと Open WebUI に渡さないため。渡すと、Open WebUI の外向きの通信
# （外部の IdP、ストレージ、メール、Webhook など）まで、NetBird の SOCKS5 に流れて、失敗する。
exec {
  command = [
    "/usr/bin/env",
    "-u", "HTTPS_PROXY", "-u", "HTTP_PROXY", "-u", "NO_PROXY",
    "-u", "https_proxy", "-u", "http_proxy", "-u", "no_proxy",
    "-u", "BAO_ADDR", "-u", "BAO_CACERT", "-u", "BAO_TLS_SERVER_NAME", "-u", "BAO_CLIENT_TIMEOUT",
    "/start.sh"
  ]
  restart_on_secret_changes = "always"
}
