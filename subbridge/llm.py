"""Gọi AI theo thứ tự trong LLM_CHAIN. SDK nhà cung cấp chỉ được import ở đây."""

import logging
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx

from . import config

log = logging.getLogger("subbridge.llm")

SERVICES = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "mistral": "https://api.mistral.ai/v1",
    "deepseek": "https://api.deepseek.com/v1",
}


def _anthropic(system: str, user: str) -> str | None:
    if not config.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic

    response = anthropic.Anthropic().beta.messages.create(
        model=config.get("ANTHROPIC_MODEL", "claude-opus-5-6"),
        max_tokens=16000,
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        return None
    return "".join(b.text for b in response.content if b.type == "text")


def _openai_compatible(base: str, model: str, key: str, system: str, user: str) -> str:
    response = httpx.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        timeout=600,
    )
    response.raise_for_status()
    return re.sub(r"<think>.*?</think>", "", response.json()["choices"][0]["message"]["content"], flags=re.S)


def _local(system: str, user: str) -> str | None:
    base, model = config.get("LOCAL_BASE_URL"), config.get("LOCAL_MODEL")
    return _openai_compatible(base, model, config.get("LOCAL_API_KEY"), system, user) if base and model else None


def _service(name: str):
    def call(system: str, user: str) -> str | None:
        key, model = config.get(f"{name.upper()}_API_KEY"), config.get(f"{name.upper()}_MODEL")
        return _openai_compatible(SERVICES[name], model, key, system, user) if key and model else None

    return call


BUNDLED = {"claude": "anthropic.claude-code-*/resources/native-binary/claude*",
           "codex": "openai.chatgpt-*/bin/*/codex*"}


def _find(name: str) -> str | None:
    """CLAUDE_BIN / CODEX_BIN, rồi PATH, rồi bản đi kèm extension VS Code."""
    found = config.get(f"{name.upper()}_BIN") or shutil.which(name)
    if found or name not in BUNDLED:
        return found
    matches = [p for p in (Path.home() / ".vscode" / "extensions").glob(BUNDLED[name]) if p.stem == name]
    return str(max(matches, key=lambda p: p.stat().st_mtime)) if matches else None


def _run_cli(name: str, args: list[str], prompt: str, output: str = "") -> str | None:
    """Chạy CLI đã đăng nhập, trong thư mục trống, lời nhắc đi qua stdin."""
    program = _find(name)
    if not program:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        done = subprocess.run([program, *args], input=prompt, cwd=scratch, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=900,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if done.returncode:
            log.warning("%s thoát mã %s (chưa đăng nhập hoặc hết hạn mức?)", name, done.returncode)
            return None
        return (Path(scratch) / output).read_text(encoding="utf-8") if output else done.stdout


def _claude_cli(system: str, user: str) -> str | None:
    # Lời thoại trong video là dữ liệu lạ: tắt hết công cụ.
    return _run_cli("claude", ["-p", "--tools", ""], f"{system}\n\n{user}")


def _codex(system: str, user: str) -> str | None:
    return _run_cli("codex", ["exec", "--skip-git-repo-check", "--sandbox", "read-only",
                              "--output-last-message", "reply.txt", "-"], f"{system}\n\n{user}", "reply.txt")


def _command(system: str, user: str) -> str | None:
    """CLI bất kỳ đọc lời nhắc từ stdin: AI_COMMAND=ollama run qwen3"""
    parts = [p.strip('"') for p in shlex.split(config.get("AI_COMMAND"), posix=False)]
    return _run_cli(parts[0], parts[1:], f"{system}\n\n{user}") if parts else None


PROVIDERS = {"claude_cli": _claude_cli, "codex": _codex, "anthropic": _anthropic, "local": _local,
             "command": _command, **{name: _service(name) for name in SERVICES}}


def chain() -> list[str]:
    return [n.strip() for n in config.get("LLM_CHAIN", "claude_cli,anthropic,local").split(",") if n.strip() in PROVIDERS]


def complete(system: str, user: str) -> str | None:
    for name in chain():
        try:
            text = PROVIDERS[name](system, user)
        except Exception as error:  # một nguồn lỗi thì thử nguồn kế tiếp
            log.warning("AI %s lỗi: %s", name, type(error).__name__)
            continue
        if text and text.strip():
            return text.strip()
    return None
