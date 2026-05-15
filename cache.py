# cache.py
import json, sqlite3, time
import numpy as np
from sentence_transformers import SentenceTransformer
from pathlib import Path

DB_PATH = "cache.db"
SIMILARITY_THRESHOLD = float(__import__('os').getenv("CACHE_SIMILARITY_THRESHOLD", "0.92"))

_model = None

def _get_model():
    global _model
    if _model is None:
        # Small, fast model — runs entirely locally
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model

def _get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            prompt TEXT NOT NULL,
            embedding TEXT NOT NULL,
            response TEXT NOT NULL,
            model_used TEXT NOT NULL,
            confidence REAL,
            created_at REAL NOT NULL
        )
    """)
    conn.commit()
    return conn

def cosine_similarity(a, b):
    a, b = np.array(a), np.array(b)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

def cache_lookup(prompt: str) -> dict | None:
    """Return a cached response if a semantically similar prompt exists."""
    model = _get_model()
    query_embedding = model.encode(prompt).tolist()

    conn = _get_db()
    rows = conn.execute(
        "SELECT prompt, embedding, response, model_used, confidence FROM cache ORDER BY created_at DESC LIMIT 500"
    ).fetchall()
    conn.close()

    best_score = 0
    best_row = None
    for row in rows:
        stored_embedding = json.loads(row[1])
        score = cosine_similarity(query_embedding, stored_embedding)
        if score > best_score:
            best_score = score
            best_row = row

    if best_row and best_score >= SIMILARITY_THRESHOLD:
        return {
            "response": best_row[2],
            "model_used": best_row[3],
            "confidence": best_row[4],
            "cache_hit": True,
            "similarity": round(best_score, 4),
        }
    return None

def cache_store(prompt: str, response: str, model_used: str, complexity_score: float):
    """Store a prompt-response pair in the cache."""
    model = _get_model()
    embedding = model.encode(prompt).tolist()
    conn = _get_db()
    conn.execute(
        "INSERT INTO cache (prompt, embedding, response, model_used, confidence, created_at) VALUES (?,?,?,?,?,?)",
        (prompt, json.dumps(embedding), response, model_used, complexity_score, time.time())
    )
    conn.commit()
    conn.close()

def cache_stats() -> dict:
    conn = _get_db()
    total = conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
    by_model = conn.execute(
        "SELECT model_used, COUNT(*) FROM cache GROUP BY model_used"
    ).fetchall()
    conn.close()
    return {"total_cached": total, "by_model": dict(by_model)}