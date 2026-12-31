"""Gọi AI theo thứ tự trong LLM_CHAIN. SDK nhà cung cấp chỉ được import ở đây."""

import base64
import json
import logging
import os
import queue
import re
import shlex
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from . import config, stop

log = logging.getLogger("subbridge.llm")

SERVICES = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "mistral": "https://api.mistral.ai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "xai": "https://api.x.ai/v1",
    "qwen": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    "moonshot": "https://api.moonshot.ai/v1",
    "zai": "https://api.z.ai/api/paas/v4",
    "minimax": "https://api.minimax.io/v1",
    "cohere": "https://api.cohere.ai/compatibility/v1",
    "perplexity": "https://api.perplexity.ai",
    "together": "https://api.together.xyz/v1",
    "fireworks": "https://api.fireworks.ai/inference/v1",
    "cerebras": "https://api.cerebras.ai/v1",
    "sambanova": "https://api.sambanova.ai/v1",
    "nvidia": "https://integrate.api.nvidia.com/v1",
    "deepinfra": "https://api.deepinfra.com/v1/openai",
    "siliconflow": "https://api.siliconflow.com/v1",
    "huggingface": "https://router.huggingface.co/v1",
    "vercel": "https://ai-gateway.vercel.sh/v1",
    "ollama_cloud": "https://ollama.com/v1",
}
TITLES = {"openai": "OpenAI (ChatGPT)", "gemini": "Google Gemini", "openrouter": "OpenRouter", "deepseek": "DeepSeek", "xai": "xAI (Grok)",
          "qwen": "Qwen (Alibaba)", "moonshot": "Moonshot (Kimi)", "zai": "Z.ai (GLM)", "minimax": "MiniMax", "together": "Together AI",
          "sambanova": "SambaNova", "nvidia": "NVIDIA", "deepinfra": "DeepInfra", "siliconflow": "SiliconFlow",
          "huggingface": "Hugging Face", "vercel": "Vercel AI Gateway", "ollama_cloud": "Ollama Cloud", "claude_cli": "Claude Code",
          "codex": "Codex", "gemini_cli": "Gemini CLI", "copilot": "GitHub Copilot CLI", "qwen_cli": "Qwen Code", "opencode": "OpenCode"}
# Máy chủ AI thường gặp trên máy, đều có /v1/models
LOCAL_APPS = {"Ollama": 11434, "LM Studio": 1234, "Jan": 1337, "GPT4All": 4891, "llama.cpp": 8080, "KoboldCpp": 5001, "vLLM": 8000}


def title(name: str) -> str:
    return TITLES.get(name, name.capitalize())


def _picture(data: bytes) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(data).decode()}}


def _anthropic(system: str, user: str, images: list[bytes]) -> str | None:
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
        messages=[{"role": "user", "content": [*map(_picture, images), {"type": "text", "text": user}]}],
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        return None
    return "".join(b.text for b in response.content if b.type == "text")


def _openai_compatible(base: str, model: str, key: str, system: str, user: str, images: list[bytes]) -> str:
    content = [{"type": "text", "text": user}, *({"type": "image_url", "image_url": {
        "url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}} for i in images)] if images else user
    response = httpx.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]},
        timeout=600,
    )
    response.raise_for_status()
    return re.sub(r"<think>.*?</think>", "", response.json()["choices"][0]["message"]["content"], flags=re.S)


def _server(prefix: str):
    """Máy chủ kiểu OpenAI do người dùng tự ghi địa chỉ."""
    def call(system: str, user: str, images: list[bytes]) -> str | None:
        base, model = config.get(f"{prefix}_BASE_URL"), config.get(f"{prefix}_MODEL")
        return _openai_compatible(config.reachable(base), model, config.get(f"{prefix}_API_KEY"), system, user, images) if base and model else None

    return call


def _service(name: str):
    def call(system: str, user: str, images: list[bytes]) -> str | None:
        key, model = config.get(f"{name.upper()}_API_KEY"), config.get(f"{name.upper()}_MODEL")
        return _openai_compatible(SERVICES[name], model, key, system, user, images) if key and model else None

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


class Failed(RuntimeError):
    """Công cụ AI tự báo lỗi, ví dụ hết hạn mức hay chưa đăng nhập."""


def _reason(output: str) -> str:
    lines = [t for line in re.sub(r"\x1b\[[0-9;]*m", "", output or "").splitlines() if (t := line.strip())]
    telling = [t for t in lines if re.search(r"error|limit|quota|log ?in|sign ?in|auth|credential", t, re.I)]
    return (telling or lines or [""])[-1][:300]


def _run_cli(name: str, args: list[str], prompt: str, output: str = "", images: list[bytes] = (),
             files: dict | None = None, env: dict | None = None) -> str | None:
    """Chạy CLI đã đăng nhập, trong thư mục trống, lời nhắc đi qua stdin."""
    program = _find(name)
    if not program:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        for n, image in enumerate(images):
            (Path(scratch) / f"{n}.jpg").write_bytes(image)
        for file, text in (files or {}).items():
            (Path(scratch) / file).write_text(text, encoding="utf-8")
        done = stop.run([program, *args], input=prompt, cwd=scratch, env={**os.environ, **(env or {})}, text=True, encoding="utf-8", errors="replace", timeout=900)
        if done.returncode:
            raise Failed(_reason(done.stderr or done.stdout) or f"thoát mã {done.returncode}")
        return (Path(scratch) / output).read_text(encoding="utf-8") if output else done.stdout


def _claude_cli(system: str, user: str, images: list[bytes]) -> str | None:
    # Lời thoại trong video là dữ liệu lạ: tắt hết công cụ. Ảnh đi thẳng trong lời nhắc nên không cần quyền đọc file.
    if images:
        message = {"type": "user", "message": {"role": "user", "content": [
            *map(_picture, images), {"type": "text", "text": f"{system}\n\n{user}"}]}}
        out = _run_cli("claude", ["-p", "--tools", "", "--input-format", "stream-json", "--output-format", "stream-json",
                                  "--verbose"], json.dumps(message) + "\n")
        for line in reversed((out or "").splitlines()):
            if line.startswith("{") and (event := json.loads(line)).get("type") == "result":
                return None if event.get("is_error") else event.get("result")
        return None
    return _run_cli("claude", ["-p", "--tools", ""], f"{system}\n\n{user}")


def _codex(system: str, user: str, images: list[bytes]) -> str | None:
    return _run_cli("codex", ["exec", "--skip-git-repo-check", "--sandbox", "read-only",
                              "--output-last-message", "reply.txt", *(f"--image={n}.jpg" for n in range(len(images))), "-"],
                    f"{system}\n\n{user}", "reply.txt", images)


# Các CLI dưới đây là trợ lý lập trình: mặc định đọc được file, chạy được lệnh. Lời thoại là dữ liệu lạ nên phải tắt hết công cụ.
# Đã đo bằng máy chủ AI giả: yêu cầu gửi đi không còn công cụ nào.
def _gemini_cli(system: str, user: str, images: list[bytes]) -> str | None:
    if images:
        return None  # chỉ xem được ảnh khi có công cụ đọc file
    return _run_cli("gemini", ["--skip-trust", "--policy", "deny.toml", "-e", "none"], f"{system}\n\n{user}",
                    files={"deny.toml": '[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 999\n'})


QWEN_TOOLS = """skill task_stop tool_call tool_search read_file grep_search write_file edit glob run_shell_command notebook_edit
get_goal update_goal agent cron_create cron_delete cron_list enter_worktree exit_worktree get_context_remaining list_agents loop_wakeup
prune_tool_result read_mcp_resource record_artifact report_findings send_message web_fetch""".split()


def _qwen_cli(system: str, user: str, images: list[bytes]) -> str | None:
    if images:
        return None
    # --safe-mode: không nạp MCP, hook và không chạy ngầm phần ghi nhớ. --max-tool-calls 0: bản mới có thêm công cụ lạ thì lần gọi đầu tiên cũng bị chặn
    return _run_cli("qwen", ["--safe-mode", "--max-tool-calls", "0", *(a for t in QWEN_TOOLS for a in ("--exclude-tools", t))],
                    f"{system}\n\n{user}")


def _copilot(system: str, user: str, images: list[bytes]) -> str | None:
    return _run_cli("copilot", ["-s", "--no-auto-update", "--no-custom-instructions", "--disable-builtin-mcps", "--no-ask-user",
                                "--available-tools=", *(a for n in range(len(images)) for a in ("--attachment", f"{n}.jpg"))],
                    f"{system}\n\n{user}", images=images)


def _opencode(system: str, user: str, images: list[bytes]) -> str | None:
    return _run_cli("opencode", ["run", *(a for n in range(len(images)) for a in ("-f", f"{n}.jpg"))], f"{system}\n\n{user}",
                    images=images, env={"OPENCODE_PERMISSION": '{"*":"deny"}'})


def _command(system: str, user: str, images: list[bytes]) -> str | None:
    """CLI bất kỳ. Lời nhắc đi qua stdin, hoặc thay vào {file} (đường dẫn file) hay {prompt} (tham số) nếu lệnh có ghi."""
    parts = [p.strip('"') for p in shlex.split(config.get("AI_COMMAND"), posix=False)]
    if images or not parts:
        return None  # chỉ nhận được chữ
    prompt = f"{system}\n\n{user}"
    if any("{prompt}" in p for p in parts):
        program = _find(parts[0]) or ""
        if program.lower().endswith((".cmd", ".bat")):  # cmd.exe sẽ hiểu ký tự lạ trong lời thoại thành lệnh
            log.warning("AI_COMMAND: chương trình .cmd không dùng được {prompt}, hãy dùng stdin hoặc {file}")
            return None
        if os.name == "nt" and len(prompt) > 30000:
            log.warning("AI_COMMAND: lời nhắc quá dài cho {prompt}, hãy dùng stdin hoặc {file}")
            return None
        return _run_cli(parts[0], [p.replace("{prompt}", prompt) for p in parts[1:]], "")
    if any("{file}" in p for p in parts):
        return _run_cli(parts[0], [p.replace("{file}", "prompt.txt") for p in parts[1:]], "", files={"prompt.txt": prompt})
    return _run_cli(parts[0], parts[1:], prompt)


# Dán tay: trang web hiện lời nhắc, người dùng dán vào ứng dụng AI bất kỳ rồi dán câu trả lời về.
ASKING = {"id": 0, "prompt": ""}
_answers: queue.Queue = queue.Queue()


def _chat(system: str, user: str, images: list[bytes]) -> str | None:
    if images or not stop.working():
        return None
    while not _answers.empty():
        _answers.get_nowait()
    ASKING.update(id=ASKING["id"] + 1, prompt=f"{system}\n\n{user}")
    log.info("Đang chờ bạn dán câu trả lời của AI trên trang SubBridge")
    try:
        while True:
            stop.check()
            try:
                return _answers.get(timeout=0.3)
            except queue.Empty:
                pass
    finally:
        ASKING["prompt"] = ""


def answer(number, text) -> None:
    """Nhận câu trả lời người dùng dán. Kiểm tra ngay để họ sửa được khi chép thiếu."""
    text = str(text or "").strip()
    if not ASKING["prompt"] or number != ASKING["id"]:
        raise ValueError("Phần này đã xong, hãy chép lời nhắc mới")
    if not text:
        raise ValueError("Chưa có câu trả lời nào")
    if "JSON" in ASKING["prompt"]:
        found = re.search(r"\{.*\}", text, re.S)
        try:
            json.loads(found.group() if found else "")
        except ValueError:
            raise ValueError("Câu trả lời thiếu hoặc sai định dạng. Hãy chép trọn câu trả lời, hoặc bảo AI chỉ trả về JSON đầy đủ") from None
    _answers.put(text)


def by_hand() -> bool:
    """Nguồn đầu tiên là dán tay: gộp lời nhắc lớn hơn và bỏ các bước phụ cho đỡ phải dán."""
    return chain()[:1] == ["chat"]


def together() -> int:
    """Số lời nhắc nên gửi cùng lúc. Dán tay chỉ làm được từng cái; model trên máy chạy dồn chỉ chậm thêm."""
    names = chain()
    return 1 if "chat" in names or names[:1] in (["local"], ["command"]) else 3


CLIS = {"claude_cli": "claude", "codex": "codex", "gemini_cli": "gemini", "copilot": "copilot", "qwen_cli": "qwen", "opencode": "opencode"}
PROVIDERS = {"claude_cli": _claude_cli, "codex": _codex, "gemini_cli": _gemini_cli, "copilot": _copilot, "qwen_cli": _qwen_cli,
             "opencode": _opencode, "anthropic": _anthropic, **{name: _service(name) for name in SERVICES},
             "local": _server("LOCAL"), "custom": _server("CUSTOM"), "command": _command, "chat": _chat}


def chain() -> list[str]:
    return [n.strip() for n in config.get("LLM_CHAIN", "claude_cli,anthropic,local").split(",") if n.strip() in PROVIDERS]


def complete(system: str, user: str, images: list[bytes] = ()) -> str | None:
    # Gửi nhiều lời nhắc cùng lúc dễ chạm giới hạn của nhà cung cấp. Lúc đó không được lặng lẽ đổi sang AI dự phòng, vì
    # mỗi phần một AI thì xưng hô và văn phong lệch nhau; nơi gọi sẽ làm lại lần lượt với đủ các nguồn.
    for name in chain()[:1] if stop.helping() else chain():
        try:
            text = PROVIDERS[name](system, user, list(images))
        except Exception as error:  # một nguồn lỗi thì thử nguồn kế tiếp
            log.warning("AI %s lỗi: %s", name, error if isinstance(error, Failed) else type(error).__name__)
            continue
        if text and text.strip():
            return text.strip()
    return None


def check() -> list[tuple[str, str]]:
    """Gọi thử từng nguồn trong LLM_CHAIN: [(tên, kết quả)]."""
    out = []
    for name in chain():
        if name == "chat":
            out.append((name, "dán tay trên trang này khi xử lý video"))
            continue
        if name in SERVICES and config.get(f"{name.upper()}_API_KEY") and not config.get(f"{name.upper()}_MODEL"):
            out.append((name, "có khóa nhưng chưa ghi tên model"))
            continue
        try:
            text = PROVIDERS[name]("Chỉ trả lời đúng một chữ.", "Trả lời: OK", [])
            out.append((name, "chạy được" if text and text.strip() else "chưa cấu hình, chưa đăng nhập hoặc hết hạn mức"))
        except httpx.HTTPStatusError as error:
            out.append((name, f"lỗi {error.response.status_code}"))
        except Failed as error:
            out.append((name, f"lỗi {error}"))
        except Exception as error:
            out.append((name, f"lỗi {type(error).__name__}"))
    return out


def _models(base: str, key: str = "", timeout: float = 10) -> list[str] | None:
    try:
        reply = httpx.get(f"{base.rstrip('/')}/models", headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=timeout)
        return [str(m["id"]) for m in reply.json()["data"]] if reply.status_code == 200 else None
    except Exception:  # không có gì ở địa chỉ này, hoặc không phải máy chủ AI
        return None


def discover() -> list[dict]:
    """Những AI dùng được ngay: công cụ đã cài, máy chủ đang chạy trên máy, dịch vụ đã có khóa. Không gửi lời nhắc nào."""
    keyed = [n for n in SERVICES if config.get(f"{n.upper()}_API_KEY")]
    with ThreadPoolExecutor(8) as pool:
        apps = pool.map(lambda port: _models(config.reachable(f"http://127.0.0.1:{port}/v1"), timeout=2), LOCAL_APPS.values())
        lists = pool.map(lambda n: _models(SERVICES[n], config.get(f"{n.upper()}_API_KEY")), keyed)
        out = [{"name": n, "title": title(n)} for n, program in CLIS.items() if _find(program)]
        out += [{"name": "local", "title": app, "base": f"http://127.0.0.1:{port}/v1", "models": models}
                for (app, port), models in zip(LOCAL_APPS.items(), apps) if models]
        out += [{"name": n, "title": title(n), "models": models or []} for n, models in zip(keyed, lists)]
    return [*out, {"name": "chat", "title": "Dán tay"}]
