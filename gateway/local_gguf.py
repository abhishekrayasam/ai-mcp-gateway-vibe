import asyncio
from pathlib import Path

from .config import LocalGGUFConfig


class LocalGGUF:
    """In-process llama.cpp model. llama_cpp is imported lazily so the gateway
    runs without it when local_gguf.enabled is false."""

    def __init__(self, cfg: LocalGGUFConfig):
        from llama_cpp import Llama

        path = Path(cfg.model_path)
        if not path.is_file():
            raise FileNotFoundError(f"GGUF model not found: {path}")
        self.cfg = cfg
        self._llm = Llama(
            model_path=str(path),
            n_ctx=cfg.n_ctx,
            n_gpu_layers=cfg.n_gpu_layers,
            n_threads=cfg.n_threads,
            verbose=False,
        )
        self._lock = asyncio.Lock()  # a llama.cpp context is not thread-safe

    async def chat(self, messages: list[dict], max_tokens: int = 512,
                   temperature: float | None = None) -> dict:
        temp = self.cfg.temperature if temperature is None else temperature
        async with self._lock:
            # Returns an OpenAI-shaped dict (choices, usage, ...)
            return await asyncio.to_thread(
                self._llm.create_chat_completion,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temp,
            )
