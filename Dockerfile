FROM golang:1.25.12-alpine AS grpcurl-builder

# v1.9.3の公式配布バイナリは古いGo依存関係を内包するため、修正済み依存関係を
# 取り込んだupstream commitを固定し、新しいGo toolchainで再現可能にビルドする。
ARG GRPCURL_COMMIT=04bf23be335d794cdef202b8d175ffda6dc649a0
RUN apk add --no-cache ca-certificates git \
    && git clone https://github.com/fullstorydev/grpcurl.git /src/grpcurl \
    && cd /src/grpcurl \
    && git checkout --detach "${GRPCURL_COMMIT}" \
    && test "$(git rev-parse HEAD)" = "${GRPCURL_COMMIT}" \
    && mkdir -p /out \
    && CGO_ENABLED=0 go build -trimpath \
      -ldflags="-s -w -X main.version=1.9.3+security.${GRPCURL_COMMIT}" \
      -o /out/grpcurl ./cmd/grpcurl

FROM alpine:3.22

ARG USER_UID=10001

LABEL org.opencontainers.image.title="Network Toolbox" \
      org.opencontainers.image.description="OpenShift-compatible rootless network and database diagnostics toolbox" \
      org.opencontainers.image.source="https://github.com/kashimashuto-pixel/network-toolbox" \
      org.opencontainers.image.licenses="Apache-2.0"

RUN apk add --no-cache \
      bash \
      bind-tools \
      busybox-extras \
      ca-certificates \
      curl \
      ethtool \
      iperf3 \
      iproute2 \
      iputils \
      jq \
      libnfs \
      mtr \
      netcat-openbsd \
      nfs-utils \
      nmap \
      openssh-client \
      openssl \
      postgresql17-client \
      procps \
      py3-cryptography \
      py3-pip \
      py3-psycopg2 \
      py3-pymysql \
      python3 \
      freetds \
      mariadb-client \
      socat \
      sqlite \
      tcpdump \
      traceroute \
      unixodbc \
    && apk add --no-cache --virtual .python-build-deps \
      g++ \
      libnfs-dev \
      python3-dev \
      swig \
      unixodbc-dev \
    && CFLAGS="-O0" CXXFLAGS="-O0" pip3 install --no-cache-dir --break-system-packages \
      oracledb==2.5.1 \
      libnfs==1.0.post4 \
      pyodbc==5.2.0 \
    && sed -i '11,32cfrom . import _libnfs' /usr/lib/python3.12/site-packages/libnfs/libnfs.py \
    && python3 -c "import libnfs; assert hasattr(libnfs, 'NFS')" \
    && apk del .python-build-deps \
    && adduser -S -D -H -u "${USER_UID}" -G root nettool \
    && mkdir -p /work /tmp \
    && chgrp -R 0 /work /tmp \
    && chmod -R g=u /work /tmp

# 自作Python診断コードで利用頻度の高い汎用ライブラリ。
RUN apk add --no-cache \
      gcompat \
      ipcalc \
      kcat \
      kubectl \
      net-snmp-tools \
      openldap-clients \
      py3-dnspython \
      py3-requests \
      py3-sqlalchemy \
      py3-yaml \
      redis \
      websocat \
      whois

ARG OC_VERSION=4.20.29
ARG OC_SHA256=a8cb9187c000b4744cf87546045dbab8bf35eb4f4950b5238f7a94f2f4b63460

RUN oc_archive="/tmp/openshift-client.tar.gz" \
    && curl -fsSL "https://mirror.openshift.com/pub/openshift-v4/x86_64/clients/ocp/${OC_VERSION}/openshift-client-linux-${OC_VERSION}.tar.gz" -o "${oc_archive}" \
    && echo "${OC_SHA256}  ${oc_archive}" | sha256sum -c - \
    && tar -xzf "${oc_archive}" -C /usr/local/bin oc \
    && chmod 0755 /usr/local/bin/oc \
    && rm "${oc_archive}"

COPY --from=grpcurl-builder --chmod=0755 /out/grpcurl /usr/local/bin/grpcurl

COPY --chmod=0755 bin/network-toolbox /usr/local/bin/network-toolbox
COPY --chmod=0755 tools/dbcheck.py /usr/local/bin/dbcheck
COPY --chmod=0755 tools/netcheck.py /usr/local/bin/netcheck
COPY --chmod=0755 tools/httpcheck.py /usr/local/bin/httpcheck
COPY --chmod=0755 tools/tlscheck.py /usr/local/bin/tlscheck
COPY --chmod=0755 tools/netwatch.py /usr/local/bin/netwatch
COPY --chmod=0755 tools/nfscheck.py /usr/local/bin/nfscheck
COPY config/odbcinst.ini /etc/odbcinst.ini
COPY web /opt/network-toolbox-web
COPY LICENSE NOTICE THIRD_PARTY_NOTICES.md /usr/share/licenses/network-toolbox/

# OpenShiftによる任意UIDへの差し替えに対応するため、書き込み対象はグループ0にも許可する。
USER ${USER_UID}
WORKDIR /work

ENTRYPOINT ["/usr/local/bin/network-toolbox"]
CMD ["sleep"]
