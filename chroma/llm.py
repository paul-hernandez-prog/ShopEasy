"""LLM used by the RAG assistant. Provider is chosen with LLM_PROVIDER:
  anthropic     -> Anthropic API (needs ANTHROPIC_API_KEY)
  ollama        -> local Ollama server, no key (default URL http://localhost:11434)
  openai_compat -> any OpenAI-compatible API (Groq, Gemini, OpenRouter...) with
                   LLM_BASE_URL and LLM_API_KEY; optional LLM_FALLBACK_MODEL
Leave LLM_PROVIDER empty to run without an LLM (retrieval only)."""
import os
import time

import httpx

# Force IPv4: on some networks IPv6 connection attempts hang for minutes
# before falling back. One shared client also reuses the connection.
_client = httpx.Client(
    transport=httpx.HTTPTransport(local_address="0.0.0.0"),
    timeout=httpx.Timeout(120, connect=10),
)

RETRY_STATUS = {429, 500, 502, 503, 504}


def _provider() -> str:
    return os.getenv("LLM_PROVIDER", "").strip().lower()


def _ollama_url() -> str:
    return os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")


def llm_available() -> bool:
    p = _provider()
    if p == "anthropic":
        return bool(os.getenv("ANTHROPIC_API_KEY"))
    if p == "ollama":
        try:
            return _client.get(_ollama_url() + "/api/tags", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False
    if p == "openai_compat":
        return bool(os.getenv("LLM_BASE_URL") and os.getenv("LLM_API_KEY"))
    return False


def _check(r: httpx.Response) -> None:
    if r.status_code >= 400:
        raise RuntimeError(f"LLM error {r.status_code}: {r.text[:500]}")


def _post_retry(url: str, headers: dict, body: dict, attempts: int = 4) -> httpx.Response:
    """POST with exponential backoff on temporary errors (overload, rate limit)."""
    r = None
    for i in range(attempts):
        r = _client.post(url, headers=headers, json=body)
        if r.status_code not in RETRY_STATUS:
            return r
        time.sleep(2 ** (i + 1))  # 2, 4, 8, 16 seconds
    return r


def _openai_compat(system: str, user: str, max_tokens: int, model: str) -> httpx.Response:
    base = os.environ["LLM_BASE_URL"].rstrip("/")
    body = {"model": model, "max_tokens": max(max_tokens, 1500), "temperature": 0,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    if "generativelanguage.googleapis.com" in base:
        body["reasoning_effort"] = "low"
    headers = {"Authorization": "Bearer " + os.environ["LLM_API_KEY"]}
    return _post_retry(base + "/chat/completions", headers, body)


def generate(system: str, user: str, max_tokens: int = 400) -> str:
    p = _provider()
    model = os.getenv("LLM_MODEL", "")
    if p == "anthropic":
        import anthropic
        client = anthropic.Anthropic()
        msg = client.messages.create(model=model or "claude-haiku-5-5", max_tokens=max_tokens,
                                     system=system, messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in msg.content if b.type == "text").strip()
    if p == "ollama":
        r = _client.post(_ollama_url() + "/api/chat", timeout=180, json={
            "model": model or "llama3.2:3b", "stream": False,
            "options": {"temperature": 0, "num_predict": max_tokens},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]})
        _check(r)
        return r.json()["message"]["content"].strip()
    if p == "openai_compat":
        r = _openai_compat(system, user, max_tokens, model)
        fallback = os.getenv("LLM_FALLBACK_MODEL", "").strip()
        if r.status_code in RETRY_STATUS and fallback:
            r = _openai_compat(system, user, max_tokens, fallback)
        _check(r)
        return r.json()["choices"][0]["message"]["content"].strip()
    raise RuntimeError("No LLM configured: set LLM_PROVIDER in .env")