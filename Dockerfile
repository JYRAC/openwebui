FROM golang:1.27-alpine AS go-build
ENV CGO_ENABLED=0 GOTOOLCHAIN=auto
WORKDIR /src
COPY gate/ ./
RUN mkdir nb && mv nbtcp.go nb/ && go mod init gate && go build -trimpath -ldflags="-s -w" -o /out/gate . && go build -trimpath -ldflags="-s -w" -o /out/nbtcp ./nb/nbtcp.go

FROM alpine:3.24 AS tools
RUN apk add --no-cache curl unzip && mkdir /out && cd /tmp && \
    curl -fsSL https://github.com/benbjohnson/litestream/releases/download/v0.5.17/litestream-0.5.17-linux-x86_64.tar.gz | tar -xz -C /out litestream && \
    curl -fsSL https://github.com/netbirdio/netbird/releases/download/v0.84.0/netbird_0.84.0_linux_amd64.tar.gz | tar -xz -C /out netbird && \
    curl -fsSL https://github.com/openbao/openbao/releases/download/v2.7.3/openbao_2.7.3_linux_amd64.tar.gz | tar -xz -C /out bao

FROM rclone/rclone:1.76.1 AS rclone

FROM ghcr.io/open-webui/open-webui:v0.14.3-slim
USER root
RUN pip install --no-cache-dir sqlite-vec==0.1.9 sudachipy==0.7.0 sudachidict_small==20261015
RUN useradd -m -u 10001 app && useradd -u 10002 syncer && \
    mkdir -p /app/backend/data /var/lib/rag /etc/openbao && \
    chown -R app:app /app/backend/data /app/backend/open_webui/static
COPY --from=tools /out/ /usr/local/bin/
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
COPY --from=go-build /out/gate /app/gate
COPY --from=go-build /out/nbtcp /usr/local/bin/nbtcp
COPY openbao/ca.crt openbao/agent.hcl /etc/openbao/
COPY openbao/litestream.yml /etc/litestream.yml
COPY openbao/*.sh /
COPY openbao/rclone-ca.crt /tmp/rclone-ca.crt
COPY app/ /opt/ragapp/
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
