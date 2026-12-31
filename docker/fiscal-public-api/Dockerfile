# syntax=docker/dockerfile:1

FROM rust:1.100-slim-bookworm AS build

WORKDIR /src

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY services/fiscal-public-api/Cargo.toml services/fiscal-public-api/Cargo.lock ./
COPY services/fiscal-public-api/src ./src

RUN --mount=type=cache,id=cargo-registry,target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=fiscal-public-api-target,target=/src/target,sharing=locked \
    cargo build --release --locked \
    && cp target/release/fiscal-public-api /usr/local/bin/fiscal-public-api


FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /usr/local/bin/fiscal-public-api /usr/local/bin/fiscal-public-api

WORKDIR /app

ENV LIBREFACT_FISCAL_PUBLIC_BIND=0.0.0.0:9119

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=5 \
    CMD curl -fsS http://127.0.0.1:9119/ready || exit 1

ENTRYPOINT ["/usr/local/bin/fiscal-public-api"]
