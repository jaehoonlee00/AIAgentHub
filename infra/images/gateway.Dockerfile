# agentgateway의 공식 배포 파일을 담은 이미지. 버전과 SHA-256은 scripts/agentgateway.env에서 온다.
# 설정, 시작 스크립트, 공개 키는 넣지 않고 띄울 때 붙인다(contracts/gateway/README.md).
ARG GATEWAY_BASE_IMAGE=debian:13.8-slim

FROM scratch AS binary-amd64
ARG AGENTGATEWAY_DOWNLOAD_BASE AGENTGATEWAY_VERSION AGENTGATEWAY_SHA256_LINUX_AMD64
ADD --chmod=755 --checksum=sha256:$AGENTGATEWAY_SHA256_LINUX_AMD64 \
    $AGENTGATEWAY_DOWNLOAD_BASE/v$AGENTGATEWAY_VERSION/agentgateway-linux-amd64 /agentgateway

FROM scratch AS binary-arm64
ARG AGENTGATEWAY_DOWNLOAD_BASE AGENTGATEWAY_VERSION AGENTGATEWAY_SHA256_LINUX_ARM64
ADD --chmod=755 --checksum=sha256:$AGENTGATEWAY_SHA256_LINUX_ARM64 \
    $AGENTGATEWAY_DOWNLOAD_BASE/v$AGENTGATEWAY_VERSION/agentgateway-linux-arm64 /agentgateway

FROM binary-$TARGETARCH AS binary

FROM $GATEWAY_BASE_IMAGE
COPY --from=binary /agentgateway /usr/local/bin/agentgateway
# 빈 볼륨을 붙이면 Docker가 이 디렉터리의 소유자를 볼륨에 옮긴다. 그래서 게이트웨이가 감사 기록을 쓸 수 있다.
# 10004는 감사 기록을 읽는 그룹이다. 단계 2의 승인 창구만 받는다(contracts/approvals/README.md의 "기록 파일을 읽는 권한").
# 게이트웨이는 이 그룹이 아니고 주인으로 쓴다. 다른 사용자에게는 열지 않는다.
RUN install -d -m 750 -o 10002 -g 10004 /var/log/agentgateway
WORKDIR /etc/agentgateway
USER 10002:10002
ENTRYPOINT ["/etc/agentgateway/entrypoint.sh"]
