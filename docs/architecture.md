# Architecture

```text
Client -> Nginx -> cache-proxy -> new-api -> authorized upstream providers
                   |               |
                   |               +-> model routing / channel selection
                   +-> Redis cache for deterministic prompts
```

## Request flow

1. Client sends an OpenAI-compatible request to `/v1/chat/completions`.
2. Nginx forwards traffic to `cache-proxy`.
3. `cache-proxy` checks Redis for cacheable deterministic requests.
4. Cache miss requests are forwarded to `new-api`.
5. `new-api` selects an upstream model/channel and returns the response.
6. `key-manager` tracks inventory and usage, then raises alerts when thresholds are crossed.

## Cache policy

- Cache only non-streaming requests.
- Cache only deterministic requests with `temperature=0`.
- Streaming requests always pass through.

## Operating model

- `cache-proxy` is the public API edge.
- `new-api` is the control plane.
- `key-manager` is the inventory and alerting layer.

