# syntax=docker/dockerfile:1

FROM composer:2 AS vendor

WORKDIR /src

COPY services/greenter-adapter/composer.json services/greenter-adapter/composer.lock ./
RUN --mount=type=cache,target=/tmp/composer-cache \
    COMPOSER_CACHE_DIR=/tmp/composer-cache composer install \
    --no-dev \
    --no-interaction \
    --prefer-dist \
    --optimize-autoloader \
    --no-scripts \
    --ignore-platform-reqs

COPY services/greenter-adapter /src
RUN --mount=type=cache,target=/tmp/composer-cache \
    COMPOSER_CACHE_DIR=/tmp/composer-cache composer install \
    --no-dev \
    --no-interaction \
    --prefer-dist \
    --optimize-autoloader \
    --no-scripts \
    --ignore-platform-reqs


FROM php:8.3-cli

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libzip-dev \
        libxml2-dev \
        libcurl4-openssl-dev \
        libssl-dev \
        libsodium-dev \
        libicu-dev \
        libonig-dev \
        libxslt1-dev \
        unzip \
    && docker-php-ext-install -j"$(nproc)" \
        zip dom soap mbstring curl xsl sodium intl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/services/greenter-adapter

COPY --from=vendor /src /app/services/greenter-adapter
COPY docker/greenter-adapter/entrypoint.sh /usr/local/bin/greenter-entrypoint.sh
RUN chmod +x /usr/local/bin/greenter-entrypoint.sh

EXPOSE 8099

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD php -r '$f=@fsockopen("127.0.0.1",8099); exit($f?0:1);'

ENTRYPOINT ["/usr/local/bin/greenter-entrypoint.sh"]
CMD ["php", "-d", "display_errors=1", "-d", "error_reporting=E_ALL", "-S", "0.0.0.0:8099", "router.php"]
