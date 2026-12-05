# syntax=docker/dockerfile:1

FROM rust:1.100-slim-bookworm AS build

WORKDIR /src

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*

COPY services/sunat-worker/Cargo.toml services/sunat-worker/Cargo.lock ./
COPY services/sunat-worker/src ./src

RUN cargo build --release --locked


FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgcc-s1 curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /src/target/release/sunat-worker /usr/local/bin/sunat-worker
COPY docker/sunat-worker/entrypoint.sh /usr/local/bin/sunat-worker-entrypoint.sh

RUN chmod +x /usr/local/bin/sunat-worker-entrypoint.sh

ENV LIBREFACT_FISCAL_WORKER_HEALTH_BIND=0.0.0.0:9108

EXPOSE 9108

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD curl -fsS http://127.0.0.1:9108/ready || exit 1

ENTRYPOINT ["/usr/local/bin/sunat-worker-entrypoint.sh"]
