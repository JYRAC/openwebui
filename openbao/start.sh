#!/bin/bash
# root で動く。S3 の鍵はここ（と syncer ユーザー）だけが持つ。
set -euo pipefail
umask 022
DATA=/app/backend/data
export SSL_CERT_FILE_S3=/etc/openbao/s3-trust.crt
s3() { # syncer ユーザーで rclone を実行
  RCLONE_CONFIG_S3_TYPE=s3 RCLONE_CONFIG_S3_PROVIDER=Rclone \
  RCLONE_CONFIG_S3_ENDPOINT=http://127.0.0.2:8210 RCLONE_CONFIG_S3_FORCE_PATH_STYLE=true \
  RCLONE_CONFIG_S3_ACCESS_KEY_ID="$GATE_S3_ACCESS_KEY" \
  RCLONE_CONFIG_S3_SECRET_ACCESS_KEY="$GATE_S3_SECRET_KEY" \
  HOME=/tmp setpriv --reuid=syncer --regid=syncer --clear-groups rclone --config /dev/null "$@"
}
echo "START: S3 への接続を確認します（$RCLONE_NB_ADDR）"
CASDOOR_NB_ADDR="$RCLONE_NB_ADDR" NBTCP_TLS_NAME=rclone.netbird.cloud NBTCP_TLS_CA="$SSL_CERT_FILE_S3" nbtcp --check
echo "START: S3 接続 OK"

echo "START: DB を復元します"
litestream restore -config /etc/litestream.yml -if-db-not-exists -if-replica-exists $DATA/webui.db
echo "START: DB の復元が終わりました"
[ ! -f $DATA/webui.db ] || chown app:app $DATA/webui.db

# 添付: 復元に成功してから同期する（失敗時は set -e で止まり、S3 側を消さない）
install -d -o syncer -g syncer -m 755 $DATA/uploads
echo "START: 添付を取得します"
s3 copy s3:openwebui-files $DATA/uploads
echo "START: 添付の取得が終わりました"
chown -R app:app $DATA/uploads

# 添付のアップロード: ローカルに変化があったときだけ同期する(毎分の問い合わせで通信量を使わないため)。
# 念のため 6 時間に 1 回は、変化がなくても同期する。添付は作成後に中身が変わらないので、比較はサイズだけ。
(
  last=""
  n=0
  while true; do
    now=$(find $DATA/uploads -type f -printf '%P %s %T@\n' | sort | sha256sum) || now="error-$n"
    if [ "$now" != "$last" ] || [ $((n % 360)) -eq 0 ]; then
      if s3 sync --size-only --skip-links $DATA/uploads s3:openwebui-files; then
        last=$now
      else
        echo "UPLOAD_SYNC_FAILED" >&2
        last=""
      fi
    fi
    n=$((n + 1))
    sleep 60
  done
) &
/fetch-rag.sh &
# メモリ使用量（コンテナ全体）を 5 分ごとに記録
( while sleep 300; do echo "MEM_BYTES=$(cat /sys/fs/cgroup/memory.current 2>/dev/null || echo unknown)"; done ) &

exec litestream replicate -config /etc/litestream.yml -exec /app/gate
