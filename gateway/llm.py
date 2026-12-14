import httpx

from .config import ModelConfig
from .local_gguf import LocalGGUF

ROUTER_PROMPT = (
    "You are a request router. Choose the single best model id for the user's "
    "request from the list below. Reply with the model id only.\n\nModels:\n{listing}"
)


async def openai_compat_chat(cfg: ModelConfig, upstream_model: str, body: dict) -> dict:
    headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
    payload = {**body, "model": upstream_model}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(f"{cfg.base_url.rstrip('/')}/chat/completions",
                              json=payload, headers=headers)
        r.raise_for_status()
        return r.json()


async def route(last_user_text: str, candidates: dict[str, ModelConfig],
                local: LocalGGUF | None, default_model: str) -> str:
    """Pick a model id for model="auto". Falls back to the default on any problem."""
    fallback = default_model if default_model in candidates else next(iter(candidates), default_model)
    if local is None or not candidates:
        return fallback

    listing = "\n".join(f"- {mid}: {c.description or 'no description'}"
                        for mid, c in candidates.items())
    messages = [
        {"role": "system", "content": ROUTER_PROMPT.format(listing=listing)},
        {"role": "user", "content": last_user_text},
    ]
    try:
        out = await local.chat(messages, max_tokens=16, temperature=0.0)
        reply = out["choices"][0]["message"]["content"].strip().strip("`'\" ")
    except Exception:
        return fallback

    if reply in candidates:
        return reply
    hits = [mid for mid in candidates if mid in reply]  # tolerate chatty replies
    return hits[0] if hits else fallback
