#!/bin/bash
# rag.db を 5 分ごとに確認し、ハッシュが変わったときだけ取得する
set -uo pipefail
umask 022
D=/var/lib/rag
export RCLONE_CONFIG_S3_TYPE=s3 RCLONE_CONFIG_S3_PROVIDER=Rclone \
  RCLONE_CONFIG_S3_ENDPOINT=http://127.0.0.2:8210 RCLONE_CONFIG_S3_FORCE_PATH_STYLE=true \
  RCLONE_CONFIG_S3_ACCESS_KEY_ID="$GATE_S3_ACCESS_KEY" \
  RCLONE_CONFIG_S3_SECRET_ACCESS_KEY="$GATE_S3_SECRET_KEY"
while true; do
  rm -f $D/manifest.new
  if rclone --config /dev/null copyto s3:rag-db/manifest.json $D/manifest.new && [ -f $D/manifest.new ]; then
    want=$(jq -r .sha256 $D/manifest.new)
    have=$(sha256sum $D/rag.db 2>/dev/null | cut -d' ' -f1)
    if [ "$want" != "$have" ]; then
      rclone --config /dev/null copyto s3:rag-db/rag.db $D/rag.new \
        && [ "$(sha256sum $D/rag.new | cut -d' ' -f1)" = "$want" ] \
        && mv $D/rag.new $D/rag.db && have=$want
    fi
    [ "$want" = "$have" ] && mv $D/manifest.new $D/manifest.json
  else
    echo "RAG_NOT_AVAILABLE" >&2
  fi
  sleep 300
done
