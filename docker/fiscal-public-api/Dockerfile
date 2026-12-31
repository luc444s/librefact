# syntax=docker/dockerfile:1

FROM debian:bookworm-slim

ARG RUST_BINARIES_TAG=build-20261231
ARG BINARY_ASSET=fiscal-public-api-x86_64-unknown-linux-gnu

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && cd /tmp \
    && curl -fsSL --retry 3 -o "$BINARY_ASSET" \
        "https://github.com/luc444s/librefact/releases/download/${RUST_BINARIES_TAG}/${BINARY_ASSET}" \
    && curl -fsSL --retry 3 -o SHA256SUMS \
        "https://github.com/luc444s/librefact/releases/download/${RUST_BINARIES_TAG}/SHA256SUMS" \
    && grep "  ${BINARY_ASSET}$" SHA256SUMS | sha256sum -c - \
    && install -m 0755 "$BINARY_ASSET" /usr/local/bin/fiscal-public-api \
    && rm -f "$BINARY_ASSET" SHA256SUMS

WORKDIR /app

ENV LIBREFACT_FISCAL_PUBLIC_BIND=0.0.0.0:9119

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=5 \
    CMD curl -fsS http://127.0.0.1:9119/ready || exit 1

ENTRYPOINT ["/usr/local/bin/fiscal-public-api"]
