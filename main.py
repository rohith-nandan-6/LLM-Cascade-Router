import time
import json
import asyncio
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from collections import deque

load_dotenv()

from router import route
from cache import cache_lookup, cache_store, cache_stats
from dashboard import mount_dashboard

app = FastAPI(title="LLM Cascade Router")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

mount_dashboard(app)

request_log = deque(maxlen=200)


@app.get("/v1/models")
async def list_models():
    return {
        "object": "list",
        "data": [
            {
                "id": "cascade",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "local",
            }
        ],
    }


@app.delete("/cache")
async def clear_cache():
    import os
    if os.path.exists("cache.db"):
        os.remove("cache.db")
    return {"status": "cache cleared"}

def extract_prompt(messages: list) -> str:
    """Pull the last user message out of a messages array.
    Handles both plain strings and Continue's block-list format."""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            content = msg.get("content", "")
            if isinstance(content, list):
                return " ".join(
                    block.get("text", "") for block in content
                    if isinstance(block, dict) and block.get("type") == "text"
                )
            return str(content)
    return ""


async def stream_response(result: dict, prompt: str):
    """
    Yield the response as SSE chunks in OpenAI streaming format.
    Continue expects this when it sends stream: true.
    We fake streaming by splitting the completed response into word chunks —
    this gives the typewriter effect in Continue's UI.
    """
    req_id = f"cascade-{int(time.time())}"
    words  = result["response"].split(" ")

    first = {
        "id": req_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": "cascade",
        "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}],
    }
    yield f"data: {json.dumps(first)}\n\n"

    chunk_size = 3
    for i in range(0, len(words), chunk_size):
        chunk_words = words[i:i + chunk_size]
        # Re-add the spaces we split on (except for the very first chunk)
        text = " ".join(chunk_words)
        if i + chunk_size < len(words):
            text += " "

        chunk = {
            "id": req_id,
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": "cascade",
            "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}],
        }
        yield f"data: {json.dumps(chunk)}\n\n"
        await asyncio.sleep(0.01)  # tiny delay gives typewriter effect

    final = {
        "id": req_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": "cascade",
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    yield f"data: {json.dumps(final)}\n\n"
    yield "data: [DONE]\n\n"


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body   = await request.json()
    want_stream = body.get("stream", False)
    prompt = extract_prompt(body.get("messages", []))

    if not prompt.strip():
        return JSONResponse({"error": "No user message found"}, status_code=400)

    start_time = time.time()

    # Semantic cache check
    cached = cache_lookup(prompt)
    if cached:
        result = cached
    else:
        # Route: complexity analysis → local or cloud
        result = await route(prompt)
        # Store in cache
        cache_store(
            prompt=prompt,
            response=result["response"],
            model_used=result["model_used"],
            complexity_score=result.get("complexity_score", 0),
        )

    latency_ms = round((time.time() - start_time) * 1000)

    # Log for dashboard
    request_log.append({
        "prompt_preview":   prompt[:80] + ("..." if len(prompt) > 80 else ""),
        "model_used":       result["model_used"],
        "complexity_score": result.get("complexity_score", 0),
        "cache_hit":        result.get("cache_hit", False),
        "routed_to_cloud":  result.get("routed_to_cloud", False),
        "latency_ms":       latency_ms,
        "timestamp":        time.time(),
    })

    if want_stream:
        return StreamingResponse(
            stream_response(result, prompt),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",       # prevents nginx buffering if behind proxy
                "X-Cascade-Model": result["model_used"],
                "X-Cascade-Complexity": str(result.get("complexity_score", 0)),
                "X-Cascade-Cache-Hit": str(result.get("cache_hit", False)),
            },
        )

    fingerprint = (
        "cache_hit"
        if result.get("cache_hit")
        else f"{'cloud' if result.get('routed_to_cloud') else 'local'}"
             f"|complexity:{result.get('complexity_score', 0)}"
             f"|{result.get('routing_reason', 'unknown')}"
    )
    return {
        "id": f"cascade-{int(time.time())}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": "cascade",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": result["response"],
                },
                "finish_reason": "stop",
                "logprobs": None,
            }
        ],
        "usage": {
            "prompt_tokens":      len(prompt.split()),
            "completion_tokens":  len(result["response"].split()),
            "total_tokens":       len(prompt.split()) + len(result["response"].split()),
        },
        "system_fingerprint": fingerprint,
    }


@app.get("/last")
async def last_requests(n: int = 5):
    logs = list(request_log)
    return {"requests": logs[-n:][::-1]}


@app.get("/dashboard/data")
async def dashboard_data():
    logs = list(request_log)
    total = len(logs)
    local_count = sum(1 for r in logs if not r["routed_to_cloud"] and not r["cache_hit"])
    cloud_count = sum(1 for r in logs if r["routed_to_cloud"])
    cache_count = sum(1 for r in logs if r["cache_hit"])
    avg_latency = round(sum(r["latency_ms"] for r in logs) / total) if total else 0
    local_pct   = round(local_count / total * 100) if total else 0

    return {
        "total_requests":   total,
        "local_count":      local_count,
        "cloud_count":      cloud_count,
        "cache_count":      cache_count,
        "local_percentage": local_pct,
        "avg_latency_ms":   avg_latency,
        "cache_stats":      cache_stats(),
        "recent_log":       logs[-20:][::-1],
    }


@app.get("/health")
async def health():
    return {"status": "ok"}