"""Real models behind a record-and-replay cache.

`gqlab record` calls the models once and appends every response and embedding to committed JSONL
files under `cache/`, with the model name, its digest where the server reports one, the request
parameters and the date. `gqlab run` reads only the cache: a request that is not in it is an
error, never a silent live call. So the benchmark, the tests and CI stay offline and
deterministic, and anyone can audit exactly what each model returned.

Chat models are reached through the OpenAI-compatible chat-completions API, so a local Ollama
model and a hosted model are interchangeable (`--base-url`, and an API key in the environment
variable named by `--api-key-env` when the endpoint needs one). Embeddings come from a learned
model run locally on CPU through fastembed (ONNX).
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

CACHE_DIR = Path("cache")
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
GEN_MODEL = "qwen2.5:3b-instruct"
JUDGE_MODEL = "llama3.2:3b"
DEFAULT_BASE_URL = "http://localhost:11434/v1"  # the Ollama default; any OpenAI-compatible URL


class CacheMiss(KeyError):
    """A request was not recorded. Run `gqlab record` (needs the models) to add it."""


def _sha(obj) -> str:
    raw = obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _today() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]


def _append_jsonl(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")


# Chat -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ChatParams:
    temperature: float = 0.0
    seed: int = 0
    max_tokens: int = 256
    json_mode: bool = True

    def to_dict(self) -> dict:
        return {
            "temperature": self.temperature,
            "seed": self.seed,
            "max_tokens": self.max_tokens,
            "json_mode": self.json_mode,
        }


class ChatClient:
    """Minimal OpenAI-compatible chat-completions client (standard library only)."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, api_key_env: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = os.environ.get(api_key_env, "") if api_key_env else ""

    def complete(self, model: str, messages: list[dict], params: ChatParams) -> dict:
        body = {
            "model": model,
            "messages": messages,
            "temperature": params.temperature,
            "seed": params.seed,
            "max_tokens": params.max_tokens,
        }
        if params.json_mode:
            body["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}
            | ({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        return {
            "content": out["choices"][0]["message"]["content"],
            "served_model": out.get("model"),
            "system_fingerprint": out.get("system_fingerprint"),
            "usage": out.get("usage"),
        }

    def digest(self, model: str) -> str | None:
        """Model digest when the server is Ollama (its native tags endpoint); else None."""
        root = self.base_url.removesuffix("/v1")
        try:
            with urllib.request.urlopen(f"{root}/api/tags", timeout=10) as resp:
                tags = json.loads(resp.read().decode("utf-8"))
        except OSError:
            return None
        for m in tags.get("models", []):
            if m.get("name") == model or m.get("model") == model:
                return m.get("digest")
        return None


class ChatCache:
    """Responses keyed by a hash of (model, messages, parameters).

    In replay mode (no client) a miss raises `CacheMiss`. In record mode a miss calls the client
    and appends the response to the cache file.
    """

    def __init__(self, path: Path, client: ChatClient | None = None, purpose: str = ""):
        self.path = path
        self.client = client
        self.purpose = purpose
        self.entries = {r["key"]: r for r in _read_jsonl(path)}
        self._digests: dict[str, str | None] = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(model: str, messages: list[dict], params: ChatParams) -> str:
        return _sha({"model": model, "messages": messages, "params": params.to_dict()})

    def complete(self, model: str, messages: list[dict], params: ChatParams) -> str:
        k = self.key(model, messages, params)
        if k in self.entries:
            self.hits += 1
            return self.entries[k]["content"]
        if self.client is None:
            raise CacheMiss(f"{self.path.name}: no recorded response for request {k[:12]}")
        self.misses += 1
        if model not in self._digests:
            self._digests[model] = self.client.digest(model)
        out = self.client.complete(model, messages, params)
        row = {
            "key": k,
            "purpose": self.purpose,
            "model": model,
            "model_digest": self._digests[model],
            "served_model": out["served_model"],
            "system_fingerprint": out["system_fingerprint"],
            "params": params.to_dict(),
            "usage": out["usage"],
            "content": out["content"],
            "recorded": _today(),
        }
        self.entries[k] = row
        _append_jsonl(self.path, [row])
        return out["content"]


# Embeddings -------------------------------------------------------------------------------------


def _encode(v: np.ndarray) -> str:
    return base64.b64encode(np.asarray(v, dtype="<f4").tobytes()).decode("ascii")


def _decode(s: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(s), dtype="<f4").astype(np.float64)


class LiveEmbedder:
    """BAAI/bge-small-en-v1.5 through fastembed (ONNX, CPU). Imported only when recording."""

    def __init__(self, model: str = EMBED_MODEL):
        from fastembed import TextEmbedding  # optional dependency: `--extra record`

        self.model = model
        self._m = TextEmbedding(model_name=model)

    def passages(self, texts: list[str]) -> list[np.ndarray]:
        return list(self._m.passage_embed(texts))

    def queries(self, texts: list[str]) -> list[np.ndarray]:
        return list(self._m.query_embed(texts))

    def describe(self) -> dict:
        import fastembed

        return {"model": self.model, "library": f"fastembed {fastembed.__version__}"}


class EmbeddingCache:
    """Unit-normalised float32 vectors keyed by (kind, sha256 of the text).

    `kind` is "passage" or "query": bge models embed queries with an instruction prefix, so the
    same text has two different vectors.
    """

    def __init__(self, path: Path, live: LiveEmbedder | None = None):
        self.path = path
        self.live = live
        self.vectors: dict[tuple[str, str], np.ndarray] = {}
        self.meta: dict | None = None
        for r in _read_jsonl(path):
            if "meta" in r:
                self.meta = r["meta"]
            else:
                self.vectors[(r["kind"], r["sha256"])] = _decode(r["vec"])
        self.misses = 0

    def _fill(self, kind: str, texts: list[str]) -> None:
        todo = list(dict.fromkeys(t for t in texts if (kind, _sha(t)) not in self.vectors))
        if not todo:
            return
        if self.live is None:
            raise CacheMiss(f"{self.path.name}: {len(todo)} {kind} text(s) not embedded")
        vecs = self.live.passages(todo) if kind == "passage" else self.live.queries(todo)
        rows = []
        if self.meta is None:
            self.meta = self.live.describe() | {"recorded": _today(), "normalised": True}
            rows.append({"meta": self.meta})
        for t, v in zip(todo, vecs, strict=True):
            v = np.asarray(v, dtype=np.float64)
            v = v / (np.linalg.norm(v) or 1.0)
            self.vectors[(kind, _sha(t))] = _decode(_encode(v))  # what replay will see
            rows.append({"kind": kind, "sha256": _sha(t), "vec": _encode(v)})
        self.misses += len(todo)
        _append_jsonl(self.path, rows)

    def passages(self, texts: list[str]) -> np.ndarray:
        self._fill("passage", texts)
        return np.vstack([self.vectors[("passage", _sha(t))] for t in texts])

    def query(self, text: str) -> np.ndarray:
        self._fill("query", [text])
        return self.vectors[("query", _sha(text))]


@dataclass
class Models:
    """Everything the model-backed arms need, in replay or record mode."""

    embeddings: EmbeddingCache
    generations: ChatCache
    judgements: ChatCache
    gen_model: str = GEN_MODEL
    judge_model: str = JUDGE_MODEL

    @classmethod
    def open(
        cls, cache_dir: Path, record: bool = False, base_url: str = DEFAULT_BASE_URL,
        api_key_env: str | None = None,
    ) -> Models:  # fmt: skip
        client = ChatClient(base_url, api_key_env) if record else None
        live = LiveEmbedder() if record else None
        return cls(
            EmbeddingCache(cache_dir / "embeddings.jsonl", live),
            ChatCache(cache_dir / "generations.jsonl", client, "generate"),
            ChatCache(cache_dir / "judgements.jsonl", client, "judge"),
        )

    @staticmethod
    def available(cache_dir: Path) -> bool:
        return (cache_dir / "embeddings.jsonl").exists()


def recorded_splits(cache_dir: Path) -> list[str]:
    """Splits whose model calls have all been recorded (written by `gqlab record`)."""
    path = cache_dir / "manifest.json"
    if not path.exists():
        return []
    return json.loads(path.read_text("utf-8"))["splits_recorded"]


def mark_recorded(cache_dir: Path, split: str, models: Models) -> None:
    path = cache_dir / "manifest.json"
    man = json.loads(path.read_text("utf-8")) if path.exists() else {"splits_recorded": []}
    if split not in man["splits_recorded"]:
        man["splits_recorded"].append(split)
    man["models"] = {
        "generator": models.gen_model,
        "judge": models.judge_model,
        "embedding": models.embeddings.meta,
    }
    man.setdefault("recordings", []).append(
        {
            "split": split,
            "date": _today(),
            "added": {
                "embeddings": models.embeddings.misses,
                "generations": models.generations.misses,
                "judgements": models.judgements.misses,
            },
        }
    )
    path.write_text(json.dumps(man, indent=1, sort_keys=True) + "\n", "utf-8", newline="\n")
