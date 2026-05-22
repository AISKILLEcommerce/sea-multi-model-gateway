"""
缓存代理层 - 放在用户和 new-api 之间
功能：
1. 精确匹配缓存（temperature=0 的非流式请求）
2. 透传流式请求
3. 请求计数统计
"""

import hashlib
import json
import os
import time

import httpx
import redis.asyncio as redis
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse, JSONResponse

app = FastAPI()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
UPSTREAM_URL = os.getenv("UPSTREAM_URL", "http://localhost:3000")
CACHE_TTL = int(os.getenv("CACHE_TTL", "3600"))

redis_client = None


@app.on_event("startup")
async def startup():
    global redis_client
    redis_client = redis.from_url(REDIS_URL, decode_responses=False)


@app.on_event("shutdown")
async def shutdown():
    if redis_client:
        await redis_client.close()


def make_cache_key(body: dict) -> str | None:
    """生成缓存 key，只对 temperature=0 的请求缓存"""
    temperature = body.get("temperature", 1)
    if temperature != 0:
        return None

    stream = body.get("stream", False)
    if stream:
        return None

    model = body.get("model", "")
    messages = body.get("messages", [])

    content = json.dumps({"model": model, "messages": messages}, sort_keys=True)
    return f"cache:{hashlib.sha256(content.encode()).hexdigest()}"


async def stream_upstream(method: str, path: str, headers: dict, body: bytes):
    """流式转发到上游"""
    async with httpx.AsyncClient() as client:
        async with client.stream(
            method,
            f"{UPSTREAM_URL}{path}",
            headers=headers,
            content=body,
            timeout=120.0,
        ) as response:
            yield response.status_code, response.headers
            async for chunk in response.aiter_bytes():
                yield chunk


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(request: Request, path: str):
    path = f"/{path}"

    forward_headers = dict(request.headers)
    forward_headers.pop("host", None)

    body = await request.body()

    # 统计请求数
    await redis_client.incr("stats:total_requests")

    # 只对 POST /v1/chat/completions 做缓存
    if request.method == "POST" and "/v1/chat/completions" in path:
        try:
            body_json = json.loads(body)
        except json.JSONDecodeError:
            body_json = {}

        is_stream = body_json.get("stream", False)
        cache_key = make_cache_key(body_json)

        # 尝试命中缓存
        if cache_key:
            cached = await redis_client.get(cache_key)
            if cached:
                await redis_client.incr("stats:cache_hits")
                return JSONResponse(
                    content=json.loads(cached),
                    headers={"X-Cache": "HIT"},
                )

        # 流式请求：直接透传
        if is_stream:
            async def generate():
                async with httpx.AsyncClient() as client:
                    async with client.stream(
                        "POST",
                        f"{UPSTREAM_URL}{path}",
                        headers=forward_headers,
                        content=body,
                        timeout=120.0,
                    ) as resp:
                        async for chunk in resp.aiter_bytes():
                            yield chunk

            return StreamingResponse(
                generate(),
                media_type="text/event-stream",
                headers={"X-Cache": "BYPASS-STREAM"},
            )

        # 非流式：转发并缓存
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{UPSTREAM_URL}{path}",
                headers=forward_headers,
                content=body,
                timeout=120.0,
            )

        if resp.status_code == 200 and cache_key:
            await redis_client.setex(cache_key, CACHE_TTL, resp.content)
            await redis_client.incr("stats:cache_sets")

        return JSONResponse(
            content=resp.json(),
            status_code=resp.status_code,
            headers={"X-Cache": "MISS"},
        )

    # 非 chat/completions 请求：直接透传
    async with httpx.AsyncClient() as client:
        resp = await client.request(
            method=request.method,
            url=f"{UPSTREAM_URL}{path}",
            headers=forward_headers,
            content=body,
            timeout=60.0,
        )

    return JSONResponse(
        content=resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {"raw": resp.text},
        status_code=resp.status_code,
    )


@app.get("/cache/stats")
async def cache_stats():
    """缓存统计接口"""
    total = int(await redis_client.get("stats:total_requests") or 0)
    hits = int(await redis_client.get("stats:cache_hits") or 0)
    sets = int(await redis_client.get("stats:cache_sets") or 0)
    hit_rate = (hits / total * 100) if total > 0 else 0

    return {
        "total_requests": total,
        "cache_hits": hits,
        "cache_sets": sets,
        "hit_rate_percent": round(hit_rate, 2),
    }
