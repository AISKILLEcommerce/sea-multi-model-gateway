# SEA Multi-Model API Gateway

An OpenAI-compatible gateway for SEA agencies and automation partners.

This repository packages a self-hosted gateway stack with:

- one stable API endpoint for multiple clients and workflows
- multi-model routing through `new-api`
- deterministic response caching for low-cost repeated prompts
- key inventory tracking and usage alerts
- Docker and Nginx deployment templates

## Why this exists

Agencies and automation partners need a gateway that is:

- easy to integrate with OpenAI-compatible SDKs
- predictable in cost and routing
- usable across many client projects
- simple to operate on a VPS

## Architecture

```text
Clients (OpenAI SDK / Dify / n8n / custom apps)
        |
        v
     Nginx
        |
        v
 cache-proxy (:8080) -> new-api (:3000) -> authorized upstream providers
        |
        v
  Redis cache + key-manager alerts
```

See [docs/architecture.md](docs/architecture.md) for the full flow.

## Components

- `cache-proxy/` caches deterministic chat completions and passes through streaming requests.
- `key-manager/` tracks purchased keys, syncs usage from `new-api`, and sends alerts.
- `deploy/` contains Nginx and VPS bootstrap templates.

## Quick start

1. Copy `.env.example` to `.env`.
2. Fill in `NEWAPI_ADMIN_TOKEN`.
3. Run `docker compose up -d --build`.
4. Point your client base URL to `https://YOUR_DOMAIN/v1`.

## Example client config

```python
from openai import OpenAI

client = OpenAI(
    api_key="your-key",
    base_url="https://YOUR_DOMAIN/v1",
)
```

## Recommended use cases

- agency delivery for multiple client projects
- automation workflows for ops, support, and content
- internal AI tooling with usage control

## Compliance

Use only authorized upstream accounts and comply with provider terms and local laws.

## Public release note

No upstream keys, logs, or server IPs are committed to this repository.

