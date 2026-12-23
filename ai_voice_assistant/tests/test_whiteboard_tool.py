from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from PIL import Image


def load_whiteboard_tool(monkeypatch, tmp_path):
    app_dir = tmp_path / "app"
    payload_dir = app_dir / "agent_workspace" / "tool_payloads" / "whiteboard"
    payload_dir.mkdir(parents=True)
    monkeypatch.setenv("AI_GOVERNESS_APP_DIR", str(app_dir))
    monkeypatch.chdir(app_dir / "agent_workspace")
    tool_path = (
        Path(__file__).resolve().parents[1]
        / "agent_workspace_template"
        / "tools"
        / "whiteboard_tool.py"
    )
    spec = importlib.util.spec_from_file_location("whiteboard_tool_test_module", tool_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, payload_dir


def write_payload(payload_dir, name, payload):
    path = payload_dir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_whiteboard_tool_show_markdown_status_get_and_close(monkeypatch, tmp_path):
    module, payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    write_payload(payload_dir, "payload.json", {"title": "白板", "markdown": "# 白板\n\n- A"})

    shown = module.run(["show-markdown", "--payload", "tool_payloads/whiteboard/payload.json"])
    status = module.run(["status"])
    content = module.run(["get-content", "--max-chars", "20"])
    closed = module.run(["close", "--content-id", shown["content_id"]])

    assert shown["status"] == "shown"
    assert status["status"] == "active"
    assert content["status"] == "ok"
    assert content["markdown"].startswith("# 白板")
    assert closed["status"] == "closed"
    assert module.run(["status"])["status"] == "empty"


def test_whiteboard_tool_hide_restore_and_quota_even_without_content(monkeypatch, tmp_path):
    module, payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    assert "remaining_seconds" in module.run(["status"])["html_quota"]
    assert module.run(["hide"])["status"] == "empty"
    assert module.run(["restore"])["status"] == "empty"
    write_payload(payload_dir, "note.json", {"markdown": "# Keep"})
    shown = module.run(["show-markdown", "--payload", "tool_payloads/whiteboard/note.json"])
    content_id = shown["content_id"]
    assert module.run(["hide", "--content-id", content_id])["status"] == "hidden"
    status = module.run(["status"])
    assert status["active"] is True and status["hidden"] is True
    assert status["html_quota"]["available"] is True
    assert module.run(["get-content", "--content-id", content_id])["markdown"].strip() == "# Keep"
    assert module.run(["restore", "--content-id", content_id])["status"] == "restored"
    assert module.run(["status"])["hidden"] is False
    assert module.run(["hide", "--content-id", "stale"])["status"] == "blocked"


def test_whiteboard_tool_accepts_utf8_bom_payload(monkeypatch, tmp_path):
    module, payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    payload_path = payload_dir / "bom_payload.json"
    payload_path.write_bytes(
        b"\xef\xbb\xbf"
        + json.dumps({"title": "BOM", "markdown": "# BOM"}, ensure_ascii=False).encode("utf-8")
    )

    shown = module.run(["show-markdown", "--payload", "tool_payloads/whiteboard/bom_payload.json"])

    assert shown["status"] == "shown"


def test_whiteboard_tool_show_image(monkeypatch, tmp_path):
    module, payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    image_dir = payload_dir / "assets"
    image_dir.mkdir()
    Image.new("RGB", (32, 24), color="white").save(image_dir / "sample.png")
    write_payload(
        payload_dir,
        "image.json",
        {
            "title": "圖片",
            "image_path": "tool_payloads/whiteboard/assets/sample.png",
            "alt_text": "sample",
        },
    )

    shown = module.run(["show-image", "--payload", "tool_payloads/whiteboard/image.json"])
    content = module.run(["get-content"])

    assert shown["status"] == "shown"
    assert shown["content_type"] == "image"
    assert content["width"] == 32
    assert content["height"] == 24
    assert content["alt_text"] == "sample"
    returned_path = Path(content["image_path"])
    assert returned_path.is_absolute()
    assert returned_path.is_file()
    assert returned_path.suffix == ".png"


def test_whiteboard_tool_show_html_and_reload(monkeypatch, tmp_path):
    module, payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    html_path = module.APP_DIR / "agent_workspace" / "apps" / "rolling_ball" / "index.html"
    html_path.parent.mkdir(parents=True)
    html_path.write_text("<!doctype html><canvas></canvas>", encoding="utf-8")
    write_payload(
        payload_dir,
        "html.json",
        {"title": "滾球遊戲", "html_path": "apps/rolling_ball/index.html"},
    )

    shown = module.run(["show-html", "--payload", "tool_payloads/whiteboard/html.json"])
    reloaded = module.run(["reload", "--content-id", shown["content_id"]])
    content = module.run(["get-content"])

    assert shown["content_type"] == "html"
    assert reloaded["status"] == "reloaded"
    assert content["html_path"] == str(html_path.resolve())


def test_whiteboard_tool_reads_html_size_limit_from_config(monkeypatch, tmp_path):
    module, payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    html_path = module.APP_DIR / "agent_workspace" / "apps" / "large" / "index.html"
    html_path.parent.mkdir(parents=True)
    html_path.write_text("<!doctype html>" + "x" * 100, encoding="utf-8")
    write_payload(payload_dir, "html.json", {"html_path": "apps/large/index.html"})

    def fake_get(*parts, default=None):
        if parts == ("whiteboard", "max_html_bytes"):
            return 32
        return default

    monkeypatch.setattr(module.config, "get", fake_get)

    result = module.run(["show-html", "--payload", "tool_payloads/whiteboard/html.json"])

    assert result["status"] == "needs_clarification"
    assert "size is invalid" in result["errors"][0]


def test_whiteboard_tool_rejects_payload_outside_payload_root(monkeypatch, tmp_path):
    module, _payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"title": "Bad", "markdown": "# Bad"}), encoding="utf-8")

    result = module.run(["show-markdown", "--payload", str(outside)])

    assert result["status"] == "needs_clarification"
    assert "Payload must be under" in result["errors"][0]


def test_whiteboard_tool_rejects_nested_markdown_outside_payload_root(monkeypatch, tmp_path):
    module, payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text("# Bad", encoding="utf-8")
    write_payload(payload_dir, "payload.json", {"title": "Bad", "markdown_path": str(outside)})

    result = module.run(["show-markdown", "--payload", "tool_payloads/whiteboard/payload.json"])

    assert result["status"] == "needs_clarification"
    assert "must be under" in result["errors"][0]


def test_whiteboard_tool_dedicated_payload_dir_override(monkeypatch, tmp_path):
    module, _payload_dir = load_whiteboard_tool(monkeypatch, tmp_path)
    custom_payload_dir = tmp_path / "custom_whiteboard_payloads"
    custom_payload_dir.mkdir()
    monkeypatch.setenv("AI_GOVERNESS_WHITEBOARD_PAYLOAD_DIR", str(custom_payload_dir))
    payload = custom_payload_dir / "payload.json"
    payload.write_text(json.dumps({"title": "Custom", "markdown": "# Custom"}), encoding="utf-8")

    result = module.run(["show-markdown", "--payload", str(payload)])

    assert result["status"] == "shown"


def test_whiteboard_guidance_documents_tool_and_boundaries():
    template_dir = Path(__file__).resolve().parents[1] / "agent_workspace_template"
    tools_text = (template_dir / "TOOLS.md").read_text(encoding="utf-8")
    agents_text = (template_dir / "AGENTS.md").read_text(encoding="utf-8")

    assert "..\\venv\\Scripts\\python.exe tools\\whiteboard_tool.py show-markdown" in tools_text
    assert "不要直接改 `whiteboard_state/`" in tools_text
    assert "Image/Markdown 只供顯示" in tools_text
    assert "不放 raw HTML" in tools_text
    assert "Markdown 圖片" in tools_text
    assert "不依賴可點連結" in tools_text
    assert "有內容仍在討論就保持" in tools_text
    assert "短暫唯讀副本" in tools_text
    assert "修改後另存 assets，再 `show-image`" in tools_text
    assert "白板只能用 `tools/whiteboard_tool.py`" in agents_text
    assert "需要格式化內容時依 `TOOLS.md` 使用專案白板" in agents_text


def test_whiteboard_tool_cli_disables_app_logging_by_default(tmp_path):
    import os
    import subprocess
    import sys

    app_dir = Path(__file__).resolve().parents[1]
    state_dir = tmp_path / "whiteboard_state"
    payload_dir = tmp_path / "whiteboard_payloads"
    payload_dir.mkdir()
    log_dir = tmp_path / "cli_logs"
    tool_path = app_dir / "agent_workspace_template" / "tools" / "whiteboard_tool.py"
    env = os.environ.copy()
    env.pop("AI_GOVERNESS_DISABLE_LOGGING", None)
    env["AI_GOVERNESS_APP_DIR"] = str(app_dir)
    env["AI_GOVERNESS_WHITEBOARD_STATE_DIR"] = str(state_dir)
    env["AI_GOVERNESS_WHITEBOARD_PAYLOAD_DIR"] = str(payload_dir)
    env["AI_GOVERNESS_LOG_DIR"] = str(log_dir)
    result = subprocess.run(
        [sys.executable, str(tool_path), "status"],
        cwd=str(app_dir),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(result.stdout)["status"] == "empty"
    assert not list(log_dir.glob("*.log")) if log_dir.exists() else True
