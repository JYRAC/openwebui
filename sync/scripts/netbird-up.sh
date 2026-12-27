#!/bin/sh
# NetBird に接続し、OpenBao(8210)と Casdoor の内部口 B(8444)に届くことを確かめる。
#   使い方: NB_SETUP_KEY_ACTIONS=... sh scripts/netbird-up.sh
# casdoor の .github/workflows/sync-client-secrets.yml と同じ方式:
#  - 検証は切らない。信頼するのは netbird/ca.crt だけ(--cacert は、システムの CA を使わない)。TLS 1.3 のみ。
#  - 両方に届き、証明書を検証できたときだけ、GITHUB_ENV に NB_UP=1 を書く。どちらかが届かなければ失敗する。
#  - DNS には触らせない(--disable-dns)。接続先は --resolve で固定する。
# 書き込むのは NB_UP と、証明書のパスだけ。シークレットは書かない。
set -u
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
# shellcheck disable=SC1091
. "$ROOT/netbird/hosts.env"
CA="$ROOT/netbird/ca.crt"

fail() {
  echo "::error::NetBird に接続できませんでした: $1"
  sudo netbird down >/dev/null 2>&1
  exit 1
}

[ -n "${NB_SETUP_KEY_ACTIONS:-}" ] || fail "NETBIRD_SETUP_KEY_ACTIONS が未設定です(リポジトリか Organization の Secrets に登録してください)"
echo "::add-mask::$NB_SETUP_KEY_ACTIONS"
[ -s "$CA" ] || fail "netbird/ca.crt がありません"

curl -fsSL -o /tmp/netbird.tgz \
  "https://github.com/netbirdio/netbird/releases/download/v${NB_VER}/netbird_${NB_VER}_linux_amd64.tar.gz" || fail "ダウンロード"
tar -xzf /tmp/netbird.tgz -C /tmp netbird || fail "展開"
sudo install -m 0755 /tmp/netbird /usr/local/bin/netbird
sudo netbird service install >/dev/null 2>&1
sudo netbird service start || fail "サービスの起動"

# ホスト名は、NetBird のピアの一覧で、どの実行かを見分けるため
sudo netbird up --setup-key "$NB_SETUP_KEY_ACTIONS" \
  --hostname "gh-${GITHUB_REPOSITORY##*/}-${GITHUB_RUN_ID}" --disable-dns \
  > /tmp/nb-up.log 2>&1 || { tail -n 5 /tmp/nb-up.log; fail "netbird up"; }

# 応答の中身(HTTP の値)は問わない。000 = 接続か、TLS の検証の失敗。
# Casdoor の内部口 B は、許可した API 以外は 403 を返すので、403 でも、届いている。
probe() { # url resolve
  curl -s -o /dev/null -w '%{http_code}' --max-time 5 --proto '=https' --tlsv1.3 \
    --cacert "$CA" --resolve "$2" "$1"
}
OK_BAO=0; OK_CAS=0
i=0
while [ "$i" -lt 30 ]; do
  i=$((i + 1))
  if [ "$OK_BAO" != 1 ]; then
    code=$(probe "https://${OPENBAO_NB_NAME}:${OPENBAO_NB_PORT}/v1/sys/health" "${OPENBAO_NB_NAME}:${OPENBAO_NB_PORT}:${OPENBAO_NB_IP}")
    if [ "$code" != "000" ]; then OK_BAO=1; echo "NB: OpenBao に届きました (HTTP $code)"; fi
  fi
  if [ "$OK_CAS" != 1 ]; then
    code=$(probe "https://${CASDOOR_NB_NAME}:${CASDOOR_NB_PORT}/" "${CASDOOR_NB_NAME}:${CASDOOR_NB_PORT}:${CASDOOR_NB_IP}")
    if [ "$code" != "000" ]; then OK_CAS=1; echo "NB: Casdoor の内部口 B に届きました (HTTP $code)"; fi
  fi
  if [ "$OK_BAO" = 1 ] && [ "$OK_CAS" = 1 ]; then
    {
      echo "NB_UP=1"
      echo "NB_CA_FILE=$CA"
    } >> "$GITHUB_ENV"
    exit 0
  fi
  sleep 2
done
[ "$OK_BAO" = 1 ] || fail "OpenBao に届きません(ポリシー、証明書、OpenBao の起動を確認)"
fail "Casdoor の内部口 B に届きません(ポリシー actions→casdoor:8444、Casdoor の固定ピアの起動、証明書を確認)"
