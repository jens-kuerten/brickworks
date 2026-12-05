# Brickworks

A modular, batteries-included backend framework built on FastAPI and SQLAlchemy (async, Postgres).

Features are organised as *bricks*: auth (password, magic link, OIDC, family invitations, RBAC), tenancy,
email (templated, localised, SMTP/Mailjet connectors), file storage (any S3-compatible service; private buckets with short-lived download URLs), cron, rich text (Tiptap), and the
`mason` CLI.

Invite-only apps: self-registration (registration form, passwordless registration, first-time OIDC login) is
controlled per tenant by the `bw_self_registration_enabled` setting. Its default comes from
`BrickworksAuth(..., self_registration_default=False)`; admins then create users via `POST /common/users/`.

> Status: freshly extracted from the application it grew up in. APIs may still change before 1.0.
> Versions 0.0.x on PyPI belong to an unrelated earlier prototype (see the `legacy-0.0.9` tag).

## Install

```sh
uv add "brickworks @ git+https://github.com/jens-kuerten/brickworks"
```

## Development

```sh
uv sync
uv run pytest      # needs a Postgres instance, configured via env vars (see brickworks/core/env.py)
uv run ruff check
```

## Licence

MIT
