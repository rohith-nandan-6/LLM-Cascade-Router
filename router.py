import os, httpx, json, asyncio, re
from dotenv import load_dotenv
load_dotenv()

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
COMPLEXITY_THRESHOLD = int(os.getenv("COMPLEXITY_THRESHOLD", "65"))

# ─────────────────────────────────────────────
# Complexity analysis (separate prompt)
# The model never sees its own answer here.
# Its only job is to score the INPUT prompt.
# ─────────────────────────────────────────────

COMPLEXITY_PROMPT = """You are a prompt complexity classifier. Analyze the INPUT prompt below and return ONLY a JSON object — no explanation, no markdown, no extra text.

Scoring rules:
- "requires_deep_reasoning": true if the task needs multi-step reasoning, system design, trade-off analysis, or architectural decisions
- "domain_breadth": number of distinct technical domains involved (e.g. databases + networking + security = 3)
- "ambiguity": true if the prompt is vague, underspecified, or has multiple valid interpretations
- "is_generative": true if answering requires generating novel ideas rather than recalling facts
- "complexity_score": integer 0-100 summarizing overall complexity

Low complexity examples (score 0-40): "how do I reverse a list", "what is a for loop", "fix this syntax error"
High complexity examples (score 70-100): "design a distributed system", "architect a microservices platform", "compare CQRS vs event sourcing trade-offs"

Return exactly this shape:
{
  "requires_deep_reasoning": <true|false>,
  "domain_breadth": <integer>,
  "ambiguity": <true|false>,
  "is_generative": <true|false>,
  "complexity_score": <integer 0-100>
}

INPUT PROMPT:
"""

async def analyze_complexity(prompt: str) -> dict:
    """
    Separate call to Qwen — only analyzes the prompt's complexity.
    Returns a dict with complexity_score (0-100) and raw signals.
    High score = complex prompt = route to cloud.
    Low score  = simple prompt = handle locally.
    """
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": COMPLEXITY_PROMPT + prompt,
        "stream": False,
        "options": {"temperature": 0.0}  # deterministic — consistent classification
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(f"{OLLAMA_HOST}/api/generate", json=payload)
            resp.raise_for_status()
            raw = resp.json()["response"].strip()

        raw = re.sub(r"^```json\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()

        parsed = json.loads(raw)

        score        = int(parsed.get("complexity_score", 50))
        domain_breadth = int(parsed.get("domain_breadth", 1))
        deep         = bool(parsed.get("requires_deep_reasoning", False))
        generative   = bool(parsed.get("is_generative", False))
        ambiguous    = bool(parsed.get("ambiguity", False))

        # Boost score based on individual signals.
        if deep:             score = min(100, score + 15)
        if generative:       score = min(100, score + 10)
        if ambiguous:        score = min(100, score + 5)
        if domain_breadth >= 3: score = min(100, score + 10)

        return {
            "complexity_score": score,
            "signals": {
                "requires_deep_reasoning": deep,
                "domain_breadth": domain_breadth,
                "ambiguity": ambiguous,
                "is_generative": generative,
                "raw_model_score": int(parsed.get("complexity_score", 50)),
                "final_score": score,
            },
            "parse_error": False,
        }

    except (json.JSONDecodeError, KeyError, ValueError) as e:
        print(f"[complexity] parse error: {e} — defaulting to score 50")
        return {
            "complexity_score": 50,
            "signals": {},
            "parse_error": True,
        }


# ─────────────────────────────────────────────
# Actual answer from local model
# ─────────────────────────────────────────────

ANSWER_PROMPT = """You are a coding assistant. Answer the user's question clearly and concisely.

USER QUESTION:
"""

async def query_local(prompt: str) -> dict:
    """Get the actual answer from Qwen — plain answer, no JSON wrapping."""
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": ANSWER_PROMPT + prompt,
        "stream": False,
        "options": {"temperature": 0.2}
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(f"{OLLAMA_HOST}/api/generate", json=payload)
        resp.raise_for_status()
        answer = resp.json()["response"].strip()

    return {"answer": answer}


# ─────────────────────────────────────────────
# Cloud fallback
# ─────────────────────────────────────────────

async def query_gemini(prompt: str) -> dict:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta"
        f"/models/gemini-2.0-flash-lite:generateContent?key={GEMINI_API_KEY}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2}
    }

    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, json=payload)

            if resp.status_code == 429:
                wait = 2 ** attempt  # 1s, 2s, 4s
                print(f"[gemini] rate limited, retrying in {wait}s (attempt {attempt+1}/3)...")
                await asyncio.sleep(wait)
                continue

            resp.raise_for_status()
            data = resp.json()
            answer = data["candidates"][0]["content"]["parts"][0]["text"]
            return {"answer": answer}

        except httpx.HTTPStatusError as e:
            print(f"[gemini] HTTP error {e.response.status_code} on attempt {attempt+1}")
            if attempt == 2:
                return {"answer": f"[Cloud unavailable after 3 attempts: HTTP {e.response.status_code}]"}
            await asyncio.sleep(2 ** attempt)

        except httpx.ReadTimeout:
            print(f"[gemini] timeout on attempt {attempt+1}")
            if attempt == 2:
                return {"answer": "[Cloud unavailable: request timed out]"}
            await asyncio.sleep(2 ** attempt)

    return {"answer": "[Cloud request failed after 3 attempts]"}


# ─────────────────────────────────────────────
# ROUTER
#
# WHY SEQUENTIAL (not parallel):
# Ollama runs one request at a time on a single
# GPU/CPU. Firing two concurrent requests causes
# the second to queue and hit the timeout.
# Sequential is: complexity check (~2s) → if
# simple, run local (~5s). If complex, skip
# local entirely and go straight to cloud.
# Total overhead for complex prompts = 0 extra
# time (we saved the local inference call).
# ─────────────────────────────────────────────

async def route(prompt: str) -> dict:
    """
    Routing logic:
    1. Run complexity analysis first (fast, ~2s)
    2. complexity_score >= COMPLEXITY_THRESHOLD → skip local, go to cloud
    3. complexity_score <  COMPLEXITY_THRESHOLD → run local model
    """

    complexity_result = await analyze_complexity(prompt)
    complexity_score  = complexity_result["complexity_score"]

    print(f"[router] complexity_score={complexity_score} threshold={COMPLEXITY_THRESHOLD} signals={complexity_result['signals']}")

    if complexity_score >= COMPLEXITY_THRESHOLD:
        # Complex — skip local, go straight to cloud
        print(f"[router] routing to CLOUD (score {complexity_score} >= {COMPLEXITY_THRESHOLD})")
        cloud_result = await query_gemini(prompt)
        return {
            "response":          cloud_result["answer"],
            "model_used":        "cloud:gemini-2.0-flash-lite",
            "complexity_score":  complexity_score,
            "cache_hit":         False,
            "routed_to_cloud":   True,
            "routing_reason":    "complexity_analysis",
            "complexity_signals": complexity_result["signals"],
        }
    else:
        # Simple — run local
        print(f"[router] routing to LOCAL (score {complexity_score} < {COMPLEXITY_THRESHOLD})")
        local_result = await query_local(prompt)
        return {
            "response":          local_result["answer"],
            "model_used":        f"local:{OLLAMA_MODEL}",
            "complexity_score":  complexity_score,
            "cache_hit":         False,
            "routed_to_cloud":   False,
            "routing_reason":    "complexity_analysis",
            "complexity_signals": complexity_result["signals"],
        }