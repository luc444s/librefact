# syntax=docker/dockerfile:1

FROM rust:1.100-slim-bookworm AS build

WORKDIR /src

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY services/r2-archiver/Cargo.toml services/r2-archiver/Cargo.lock ./
COPY services/r2-archiver/src ./src

RUN cargo build --release --locked


FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /src/target/release/r2-archiver /usr/local/bin/r2-archiver

WORKDIR /app

ENV LIBREFACT_R2_HEALTH_BIND=127.0.0.1:9118

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD curl -fsS http://127.0.0.1:9118/ready || exit 1

ENTRYPOINT ["/usr/local/bin/r2-archiver"]
