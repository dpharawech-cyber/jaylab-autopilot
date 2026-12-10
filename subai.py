#!/usr/bin/env python3
"""
subai - Lightweight multi-provider CLI for delegating tasks to external AI workers
(GLM / Z.ai, DeepSeek, OpenRouter, Groq, Ollama) using OpenAI-compatible APIs.
Zero third-party dependencies (Python 3.10+ stdlib only).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

ROOT_DIR = pathlib.Path(__file__).resolve().parent
CONFIG_PATH = ROOT_DIR / "workers.json"
DOTENV_PATH = ROOT_DIR / ".env"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def load_dotenv(path: pathlib.Path) -> None:
    """Load KEY=VALUE pairs from .env without overriding existing environment variables."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


def load_config(path: pathlib.Path = CONFIG_PATH) -> dict[str, Any]:
    """Load providers and worker presets from workers.json."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def get_api_key(provider_cfg: dict[str, Any]) -> str:
    """Resolve the API key for a provider from environment variables or default_key."""
    env_key = provider_cfg.get("env_key", "")
    if env_key and os.environ.get(env_key):
        return os.environ[env_key]
    return provider_cfg.get("default_key", "")


def http_json(
    url: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 120,
    retries: int = 3,
    extra_headers: dict[str, str] | None = None,
    use_bearer: bool = True,
) -> dict[str, Any]:
    """Perform a GET or POST JSON request with automatic retry on transient 429/5xx."""
    import time

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "subai-cli/1.0",
    }
    if api_key and use_bearer:
        headers["Authorization"] = f"Bearer {api_key}"
    if extra_headers:
        headers.update(extra_headers)
    if "openrouter.ai" in url:
        headers["HTTP-Referer"] = "https://localhost/subai-cli"
        headers["X-Title"] = "subai-cli"

    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code in (429, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc
        except urllib.error.URLError as exc:
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"Connection error to {url}: {exc.reason}") from exc
    raise RuntimeError(f"Failed request to {url} after {retries} attempts")


def _fetch_image_b64(url: str) -> tuple[str, str] | None:
    """Download an image URL (with size cap) and return (media_type, base64_str)."""
    import base64

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            ct = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip().lower()
            raw = resp.read(3 * 1024 * 1024)
        if not raw:
            return None
        if ct not in ("image/jpeg", "image/png", "image/gif", "image/webp"):
            ct = "image/jpeg"
        return ct, base64.b64encode(raw).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


def run_worker_task(
    cfg: dict[str, Any],
    worker_name: str,
    prompt: str,
    model_override: str | None = None,
    system_override: str | None = None,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    image_urls: list[str] | None = None,
) -> dict[str, Any]:
    """Execute a single chat completion request for a named worker."""
    workers = cfg.get("workers", {})
    providers = cfg.get("providers", {})
    if worker_name not in workers:
        raise ValueError(f"Unknown worker '{worker_name}'. Available: {', '.join(workers)}")

    w = workers[worker_name]
    provider_name = w["provider"]
    if provider_name not in providers:
        raise ValueError(f"Unknown provider '{provider_name}' for worker '{worker_name}'.")

    p_cfg = providers[provider_name]
    api_key = get_api_key(p_cfg)
    if not api_key:
        env_key = p_cfg.get("env_key", "API_KEY")
        signup = p_cfg.get("signup_url", "")
        raise RuntimeError(
            f"Missing {env_key} for provider '{provider_name}'. "
            f"Set it in .env or environment (signup: {signup})."
        )

    model = model_override or w["model"]
    system_msg = system_override if system_override is not None else w.get("system", "")

    if p_cfg.get("api_type") == "anthropic":
        user_content: Any = prompt
        if image_urls:
            blocks_in: list[dict[str, Any]] = []
            for img_u in image_urls[:2]:
                fetched = _fetch_image_b64(img_u)
                if fetched:
                    mt, b64 = fetched
                    blocks_in.append({
                        "type": "image",
                        "source": {"type": "base64", "media_type": mt, "data": b64},
                    })
            if blocks_in:
                blocks_in.append({"type": "text", "text": prompt})
                user_content = blocks_in
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens or 1500,
            "messages": [{"role": "user", "content": user_content}],
        }
        if system_msg:
            payload["system"] = system_msg
        url = p_cfg["base_url"].rstrip("/") + "/messages"
        res = http_json(
            url,
            api_key,
            payload=payload,
            use_bearer=False,
            extra_headers={
                "x-api-key": api_key,
                "anthropic-version": p_cfg.get("anthropic_version", "2026-10-21"),
            },
        )
        blocks = res.get("content") or []
        content = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return {
            "worker": worker_name,
            "provider": provider_name,
            "model": res.get("model", model),
            "content": content,
            "usage": res.get("usage", {}),
        }

    messages = []
    if system_msg:
        messages.append({"role": "system", "content": system_msg})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    url = p_cfg["base_url"].rstrip("/") + "/chat/completions"
    res = http_json(url, api_key, payload=payload)
    choices = res.get("choices") or []
    content = choices[0].get("message", {}).get("content", "") if choices else ""
    return {
        "worker": worker_name,
        "provider": provider_name,
        "model": res.get("model", model),
        "content": content,
        "usage": res.get("usage", {}),
    }


def cmd_workers(cfg: dict[str, Any], _args: argparse.Namespace) -> int:
    """Print configured workers and key readiness."""
    providers = cfg.get("providers", {})
    print("Configured Workers:")
    for name, w in cfg.get("workers", {}).items():
        p_cfg = providers.get(w["provider"], {})
        ready = "READY" if get_api_key(p_cfg) else f"NEEDS {p_cfg.get('env_key', 'KEY')}"
        print(f"  - {name:18s} | {w['provider']:10s} | {w['model']:26s} | {ready}")
        if w.get("description"):
            print(f"    {w['description']}")
    return 0


def cmd_models(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """List available models from a provider's /models endpoint."""
    providers = cfg.get("providers", {})
    if args.provider not in providers:
        print(f"Unknown provider '{args.provider}'. Choices: {', '.join(providers)}", file=sys.stderr)
        return 1
    p_cfg = providers[args.provider]
    api_key = get_api_key(p_cfg)
    if not api_key and args.provider != "openrouter":
        print(f"Missing {p_cfg.get('env_key')} for '{args.provider}'.", file=sys.stderr)
        return 1

    url = p_cfg["base_url"].rstrip("/") + "/models"
    if p_cfg.get("api_type") == "anthropic":
        data = http_json(
            url,
            api_key,
            payload=None,
            use_bearer=False,
            extra_headers={
                "x-api-key": api_key,
                "anthropic-version": p_cfg.get("anthropic_version", "2026-10-21"),
            },
        )
    else:
        data = http_json(url, api_key, payload=None)
    models = data.get("data", [])
    if args.free:
        models = [
            m for m in models
            if ":free" in m.get("id", "")
            or (
                str(m.get("pricing", {}).get("prompt", "")) == "0"
                and str(m.get("pricing", {}).get("completion", "")) == "0"
            )
        ]
    for m in sorted(models, key=lambda x: x.get("id", ""))[: args.limit]:
        print(m.get("id", ""))
    print(f"Total shown: {min(len(models), args.limit)} / {len(models)}", file=sys.stderr)
    return 0


def cmd_run(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """Run a single prompt on a chosen worker."""
    if args.file:
        prompt = pathlib.Path(args.file).read_text(encoding="utf-8-sig")
    elif args.stdin:
        prompt = sys.stdin.read()
    elif args.prompt:
        prompt = args.prompt
    else:
        print("Provide a prompt string, --file, or --stdin.", file=sys.stderr)
        return 1

    result = run_worker_task(
        cfg,
        worker_name=args.worker,
        prompt=prompt,
        model_override=args.model,
        system_override=args.system,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
    )
    output_text = json.dumps(result, ensure_ascii=False, indent=2) if args.json else result["content"]
    if args.out:
        pathlib.Path(args.out).write_text(output_text, encoding="utf-8")
        print(f"Wrote output to {args.out}", file=sys.stderr)
    else:
        print(output_text)
    return 0


def cmd_batch(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    """Run multiple tasks from a JSON file in parallel."""
    tasks = json.loads(pathlib.Path(args.file).read_text(encoding="utf-8-sig"))
    if not isinstance(tasks, list):
        print("Batch JSON must be a list of task objects.", file=sys.stderr)
        return 1

    if args.dry_run:
        for i, t in enumerate(tasks):
            w = t.get("worker", "openrouter-free")
            print(f"[{i}] worker={w} | prompt_len={len(t.get('prompt', ''))}")
        return 0

    results: list[dict[str, Any]] = [None] * len(tasks)  # type: ignore[list-item]

    def _exec(idx: int, task: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        worker = task.get("worker", "openrouter-free")
        try:
            res = run_worker_task(
                cfg,
                worker_name=worker,
                prompt=task["prompt"],
                model_override=task.get("model"),
                system_override=task.get("system"),
                temperature=float(task.get("temperature", 0.7)),
                max_tokens=task.get("max_tokens"),
            )
            return idx, {"id": task.get("id", idx), "ok": True, **res}
        except Exception as exc:  # noqa: BLE001
            return idx, {"id": task.get("id", idx), "ok": False, "worker": worker, "error": str(exc)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [pool.submit(_exec, i, t) for i, t in enumerate(tasks)]
        for fut in concurrent.futures.as_completed(futures):
            idx, item = fut.result()
            results[idx] = item

    output_text = json.dumps(results, ensure_ascii=False, indent=2)
    if args.out:
        pathlib.Path(args.out).write_text(output_text, encoding="utf-8")
        print(f"Wrote {len(results)} batch results to {args.out}", file=sys.stderr)
    else:
        print(output_text)
    return 0 if all(r.get("ok") for r in results) else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="subai", description="Delegate tasks to external AI worker models.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_workers = sub.add_parser("workers", help="List configured workers and API key readiness")
    p_workers.set_defaults(func=cmd_workers)

    p_models = sub.add_parser("models", help="List models from a provider")
    p_models.add_argument("provider", help="Provider name (zai, openrouter, deepseek, groq, ollama)")
    p_models.add_argument("--free", action="store_true", help="Filter for free models")
    p_models.add_argument("--limit", type=int, default=40, help="Max models to display")
    p_models.set_defaults(func=cmd_models)

    p_run = sub.add_parser("run", help="Run a single task on a worker")
    p_run.add_argument("-w", "--worker", default="glm-writer", help="Worker preset name")
    p_run.add_argument("prompt", nargs="?", help="Prompt text")
    p_run.add_argument("-f", "--file", help="Read prompt from file")
    p_run.add_argument("--stdin", action="store_true", help="Read prompt from stdin")
    p_run.add_argument("-m", "--model", help="Override model ID")
    p_run.add_argument("-s", "--system", help="Override system prompt")
    p_run.add_argument("-t", "--temperature", type=float, default=0.7)
    p_run.add_argument("--max-tokens", type=int)
    p_run.add_argument("--json", action="store_true", help="Output structured JSON with usage")
    p_run.add_argument("-o", "--out", help="Write output to file")
    p_run.set_defaults(func=cmd_run)

    p_batch = sub.add_parser("batch", help="Run a JSON array of worker tasks in parallel")
    p_batch.add_argument("-f", "--file", required=True, help="Path to batch tasks JSON")
    p_batch.add_argument("-c", "--concurrency", type=int, default=4)
    p_batch.add_argument("-o", "--out", help="Write JSON results to file")
    p_batch.add_argument("--dry-run", action="store_true", help="Validate batch file without calling APIs")
    p_batch.set_defaults(func=cmd_batch)

    return parser


def main() -> int:
    load_dotenv(DOTENV_PATH)
    cfg = load_config()
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(cfg, args)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
