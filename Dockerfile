FROM golang:1.27-alpine AS go-build
ENV CGO_ENABLED=0 GOTOOLCHAIN=auto
WORKDIR /src
COPY gate/ ./
RUN rm -f ./*_test.go
RUN mkdir nb && mv nbtcp.go nb/ && go mod init gate && go build -trimpath -ldflags="-s -w" -o /out/gate . && go build -trimpath -ldflags="-s -w" -o /out/nbtcp ./nb/nbtcp.go

FROM alpine:3.25 AS tools
ARG LITESTREAM_VERSION=0.5.17
ARG NETBIRD_VERSION=0.84.0
ARG BAO_VERSION=2.7.4
RUN apk add --no-cache curl unzip && mkdir /out && cd /tmp && \
    curl -fsSL https://github.com/benbjohnson/litestream/releases/download/v${LITESTREAM_VERSION}/litestream-${LITESTREAM_VERSION}-linux-x86_64.tar.gz | tar -xz -C /out litestream && \
    curl -fsSL https://github.com/netbirdio/netbird/releases/download/v${NETBIRD_VERSION}/netbird_${NETBIRD_VERSION}_linux_amd64.tar.gz | tar -xz -C /out netbird && \
    curl -fsSL https://github.com/openbao/openbao/releases/download/v${BAO_VERSION}/openbao_${BAO_VERSION}_linux_amd64.tar.gz | tar -xz -C /out bao

FROM rclone/rclone:1.76.1 AS rclone

FROM ghcr.io/open-webui/open-webui:v0.14.3-slim
USER root
ARG SQLITE_VEC_VERSION=0.1.9
ARG SUDACHIPY_VERSION=0.7.0
ARG SUDACHIDICT_VERSION=20261015
RUN pip install --no-cache-dir sqlite-vec==${SQLITE_VEC_VERSION} sudachipy==${SUDACHIPY_VERSION} sudachidict_small==${SUDACHIDICT_VERSION}
RUN useradd -m -u 10001 app && useradd -u 10002 syncer && \
    mkdir -p /app/backend/data /var/lib/rag /etc/openbao && \
    chown -R app:app /app/backend/data /app/backend/open_webui/static
# 添付は全文をモデルに渡す。ベクトルDBは削除などで参照されるので sqlite-vec を置く
COPY vector/sqlite_vec_db.py /app/backend/open_webui/retrieval/vector/dbs/
COPY vector/patch.py /tmp/patch_vector.py
RUN python /tmp/patch_vector.py
ENV VECTOR_DB=sqlite-vec BYPASS_EMBEDDING_AND_RETRIEVAL=true
# 組み込みツールは Gemini で返事が空になるので切り、添付の本文は毎回渡す
ENV DEFAULT_MODEL_METADATA='{"capabilities":{"builtin_tools":false,"file_context":true}}'
COPY --from=tools /out/ /usr/local/bin/
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
COPY --from=go-build /out/gate /app/gate
COPY --from=go-build /out/nbtcp /usr/local/bin/nbtcp
COPY openbao/ca.crt openbao/agent.hcl /etc/openbao/
COPY openbao/litestream.yml /etc/litestream.yml
COPY openbao/*.sh /
COPY openbao/rclone-ca.crt /tmp/rclone-ca.crt
COPY app/ /opt/ragapp/
RUN python /opt/ragapp/patch_slim.py
RUN cat /etc/ssl/certs/ca-certificates.crt /etc/openbao/ca.crt /tmp/rclone-ca.crt | tr -d '\r' > /etc/openbao/s3-trust.crt && \
    sed -i 's/\r$//' /*.sh && chmod 755 /*.sh && chmod 644 /etc/openbao/*
ENV PYTHONPATH=/opt/ragapp SSL_CERT_FILE=/etc/openbao/s3-trust.crt \
    CASDOOR_A_NB_ADDR=100.125.23.8:8443 RCLONE_NB_ADDR=100.125.61.26:8210 \
    GATE_CHILD_CMD='["/run-app.sh"]' GATE_CHILD_ENV='PORT=8080,HOST=127.0.0.1' \
    GATE_UPSTREAM=127.0.0.1:8080 GATE_UPSTREAM_HEALTH_PATH=/health GATE_WAIT_READY_SEC=600 \
    ENABLE_LOGIN_FORM=false ENABLE_OAUTH_SIGNUP=true DEFAULT_USER_ROLE=user \
    OAUTH_PROVIDER_NAME=Casdoor OAUTH_SCOPES="openid email profile" \
    OPENID_PROVIDER_URL=https://auth.jyrac.stki.org/.well-known/openid-configuration \
    DATABASE_ENABLE_SQLITE_WAL=true ENABLE_CODE_EXECUTION=false ENABLE_CODE_INTERPRETER=false \
    JWT_EXPIRES_IN=12h
ENTRYPOINT ["/entrypoint.sh"]
