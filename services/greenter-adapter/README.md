# Greenter Adapter

Internal PHP Composer project for Librefact's Greenter boundary.

## OAuth2 GRE

The GRE adapter caches SUNAT OAuth2 tokens in an encrypted filesystem cache
with cross-process `flock` single-flight. See
`docs/gre/gre-oauth-token-lifecycle.md` for the full lifecycle, environment
variables, error matrix and rollback.

Relevant variables: `LIBREFACT_GRE_SECRET_KEY` (or
`LIBREFACT_GRE_TOKEN_KEY`), optional `LIBREFACT_GRE_TOKEN_CACHE`,
`LIBREFACT_GRE_TOKEN_EXPIRY_MARGIN`, `LIBREFACT_GRE_TOKEN_LOCK_TIMEOUT_MS`,
`LIBREFACT_GRE_HTTP_TIMEOUT`, `LIBREFACT_GRE_HTTP_CONNECT_TIMEOUT` and
`LIBREFACT_GRE_AUTH_TIMEOUT`.

## Local Setup

```bash
composer install --working-dir services/greenter-adapter
```

## Test

```bash
composer test --working-dir services/greenter-adapter
```

The first test proves `Greenter\See` is autoloadable through Composer.
