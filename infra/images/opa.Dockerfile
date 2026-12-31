# OPA의 공식 배포 파일(정적 링크판)을 담은 이미지. 버전과 SHA-256은 scripts/opa.env의 값이고
# infra/compose.yaml이 넘긴다. 둘이 같은지는 infra/tests/test_compose.py가 본다.
# 정책과 자료, 통제 선언은 넣지 않고 띄울 때 붙인다(contracts/policy/README.md).
# OPA는 Apache-2.0이다. 공식 이미지를 쓰지 않고 받은 파일의 해시를 확인해 게이트웨이와 같은 바탕에 얹는다.
ARG OPA_BASE_IMAGE=debian:13.8-slim

FROM scratch AS binary-amd64
ARG OPA_DOWNLOAD_BASE OPA_VERSION OPA_SHA256_LINUX_AMD64
ADD --chmod=755 --checksum=sha256:$OPA_SHA256_LINUX_AMD64 \
    $OPA_DOWNLOAD_BASE/v$OPA_VERSION/opa_linux_amd64_static /opa

FROM scratch AS binary-arm64
ARG OPA_DOWNLOAD_BASE OPA_VERSION OPA_SHA256_LINUX_ARM64
ADD --chmod=755 --checksum=sha256:$OPA_SHA256_LINUX_ARM64 \
    $OPA_DOWNLOAD_BASE/v$OPA_VERSION/opa_linux_arm64_static /opa

FROM binary-$TARGETARCH AS binary

FROM $OPA_BASE_IMAGE
COPY --from=binary /opa /usr/local/bin/opa
WORKDIR /policy
USER 10003:10003
ENTRYPOINT ["/usr/local/bin/opa"]
