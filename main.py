import time
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from collections import deque

load_dotenv()

from router import route
from cache import cache_lookup, cache_store, cache_stats

app = FastAPI(title="LLM Cascade Router")

from dashboard import mount_dashboard
mount_dashboard(app)

from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# limit of 200 for now
request_log = deque(maxlen=200)

@app.delete("/cache")
async def clear_cache():
    import os
    if os.path.exists("cache.db"):
        os.remove("cache.db")
    return {"status": "cache cleared"}

@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    """
    OpenAI-compatible endpoint. Continue sends requests here.
    We extract the last user message and route it.
    """
    body = await request.json()
    messages = body.get("messages", [])

    # Extract the prompt — take the last user message
    prompt = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            prompt = msg.get("content", "")
            break

    if not prompt:
        return JSONResponse({"error": "No user message found"}, status_code=400)

    start_time = time.time()

    # Check semantic cache
    cached = cache_lookup(prompt)
    if cached:
        result = cached
    else:
        # Route: complexity analysis → local Qwen or cloud Gemini
        result = await route(prompt)
        # Store result in cache
        cache_store(
            prompt=prompt,
            response=result["response"],
            model_used=result["model_used"],
            complexity_score=result.get("complexity_score", 0),
        )

    latency_ms = round((time.time() - start_time) * 1000)

    # Log for dashboard
    request_log.append({
        "prompt_preview":  prompt[:80] + ("..." if len(prompt) > 80 else ""),
        "model_used":      result["model_used"],
        "complexity_score": result.get("complexity_score", 0),
        "cache_hit":       result.get("cache_hit", False),
        "routed_to_cloud": result.get("routed_to_cloud", False),
        "latency_ms":      latency_ms,
        "timestamp":       time.time(),
    })

    return {
        "id": f"cascade-{int(time.time())}",
        "object": "chat.completion",
        "model": result["model_used"],
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": result["response"]},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "_meta": {
            "complexity_score":   result.get("complexity_score", 0),
            "routing_decision":   "cloud" if result.get("routed_to_cloud") else "local",
            "routing_reason":     result.get("routing_reason", "cache_hit" if result.get("cache_hit") else "unknown"),
            "complexity_signals": result.get("complexity_signals", {}),
            "cache_hit":          result.get("cache_hit", False),
            "latency_ms":         latency_ms,
        }
    }

@app.get("/dashboard/data")
async def dashboard_data():
    """JSON endpoint for the live dashboard."""
    logs = list(request_log)
    total = len(logs)
    local_count = sum(1 for r in logs if not r["routed_to_cloud"] and not r["cache_hit"])
    cloud_count = sum(1 for r in logs if r["routed_to_cloud"])
    cache_count = sum(1 for r in logs if r["cache_hit"])
    avg_latency = round(sum(r["latency_ms"] for r in logs) / total) if total else 0
    local_pct   = round(local_count / total * 100) if total else 0

    return {
        "total_requests":  total,
        "local_count":     local_count,
        "cloud_count":     cloud_count,
        "cache_count":     cache_count,
        "local_percentage": local_pct,
        "avg_latency_ms":  avg_latency,
        "cache_stats":     cache_stats(),
        "recent_log":      logs[-20:][::-1],
    }

@app.get("/health")
async def health():
    return {"status": "ok"}