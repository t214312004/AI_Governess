"""Antigravity CLI installation and Google AI Pro setup boundaries."""
import asyncio
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.settings_schema import SettingsError, field_spec, validate_field
from llm import antigravity_runtime as runtime
from llm.acp_stdio_client import ACPStdioClient
from llm.model_catalog import CliCatalog


def test_subscription_environment_strips_billing_routes_without_mutating_parent():
    original = {
        "PATH": "safe", "AI_GOVERNESS_APP_DIR": "app", "GEMINI_HOME": "personal-home",
        "GEMINI_API_KEY": "private", "Google_Api_Key": "private",
        "GOOGLE_APPLICATION_CREDENTIALS": "cloud.json", "GOOGLE_CLOUD_PROJECT": "paid",
        "GOOGLE_GENAI_USE_VERTEXAI": "1", "CLOUDSDK_AUTH_ACCESS_TOKEN": "private",
        "AGY_API_URL": "provider-override", "ANTIGRAVITY_AUTH": "api",
    }
    before = original.copy()
    assert runtime.subscription_environment(original) == {
        "PATH": "safe", "AI_GOVERNESS_APP_DIR": "app", "GEMINI_HOME": "personal-home",
    }
    assert original == before


@pytest.mark.skipif(os.name != "nt", reason="Windows Authenticode")
def test_signature_verifier_requires_valid_google_and_keeps_paths_out_of_script(tmp_path, monkeypatch):
    runtime._verify_binary.cache_clear()
    binary = tmp_path / "家人's folder" / runtime.CLI_NAME
    binary.parent.mkdir()
    binary.write_bytes(b"binary")
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, json.dumps({
            "status": "Valid", "subject": "CN=Another Company, O=Another Company",
        }).encode(), b"")

    monkeypatch.setattr(runtime.subprocess, "run", run)
    with pytest.raises(ValueError, match="Google LLC"):
        runtime._verify_binary(str(binary), 6, 1, 1, None)
    command, kwargs = calls[0]
    assert str(binary) not in command[-1]
    assert kwargs["env"]["AI_GOVERNESS_VERIFY_BINARY"] == str(binary)
    assert kwargs["env"]["PSModulePath"].endswith(r"WindowsPowerShell\v1.0\Modules")


class Download(io.BytesIO):
    def __init__(self, url, data):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


@pytest.fixture
def serve_registry(monkeypatch, tmp_path):
    if os.name != "nt":
        pytest.skip("Windows Antigravity CLI")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(runtime.platform, "machine", lambda: "AMD64")
    monkeypatch.setattr(runtime.shutil, "which", lambda _: None)
    requests = []

    def verify_signature(path, size, modified, created, checksum):
        if checksum and runtime._sha256(path) != checksum:
            raise ValueError("release SHA256 mismatch")

    monkeypatch.setattr(runtime, "_verify_binary", verify_signature)

    def serve(version="1.6.2", data=b"native-cli", *, entry_changes=None, cancel_on_read=None):
        url = f"{runtime._CLI_GCS_ROOT}/{version}-123456/windows-x64/cli_windows_x64.exe"
        release = runtime.CliRelease(version, url, hashlib.sha256(data).hexdigest())
        entry = {
            "archive": url, "cmd": "./cli_windows_x64.exe",
            "args": ["acp", "--process-per-session"], "sha256": release.sha256,
        }
        entry.update(entry_changes or {})
        manifest = {
            "id": "antigravity-acp", "authors": ["Google LLC"], "version": version,
            "distribution": {"binary": {"windows-x86_64": entry}},
        }

        class BinaryDownload(Download):
            def read(self, count):
                if cancel_on_read:
                    cancel_on_read.set()
                return super().read(count)

        def fetch(requested_url, **_kwargs):
            requests.append(requested_url)
            if requested_url == runtime.REGISTRY_URL:
                return Download(requested_url, json.dumps(manifest).encode())
            assert requested_url == url
            return BinaryDownload(requested_url, data)

        monkeypatch.setattr(runtime, "urlopen", fetch)
        return release, requests

    return serve


def install(cancel=None):
    return runtime.install_cli(cancel=cancel or threading.Event(), deadline=time.monotonic() + 10)


def test_registry_native_binary_is_verified_and_discovered_offline(serve_registry, monkeypatch):
    release, requests = serve_registry()
    executable = install()
    assert Path(executable) == runtime._release_binary(release)
    assert Path(executable).read_bytes() == b"native-cli"
    assert requests == [runtime.REGISTRY_URL, release.url]
    assert runtime._active_release() == release
    monkeypatch.setattr(runtime, "urlopen", lambda *a, **k: pytest.fail("startup must stay offline"))
    assert runtime.resolve_cli_executable() == executable


def test_discovery_uses_the_official_local_install_dir_if_path_is_empty(serve_registry, tmp_path):
    binary = tmp_path / "agy" / "bin" / runtime.CLI_NAME
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"locally-installed-cli")
    assert runtime.resolve_cli_executable() == str(binary)


def test_local_cli_is_verified_before_use(serve_registry, tmp_path, monkeypatch):
    binary = tmp_path / runtime.CLI_NAME
    binary.write_bytes(b"unsigned")
    monkeypatch.setattr(runtime.shutil, "which", lambda _: str(binary))

    def reject_signature(*args):
        raise ValueError("untrusted signer")

    monkeypatch.setattr(runtime, "_verify_binary", reject_signature)
    with pytest.raises(ValueError, match="無法驗證"):
        runtime.resolve_cli_executable()


def test_installed_cli_is_reused_and_missing_or_corrupt_cli_is_repaired(serve_registry):
    release, requests = serve_registry()
    executable = install()
    assert install() == executable
    assert requests.count(release.url) == 1
    Path(executable).write_bytes(b"damaged")
    assert install() == executable
    assert Path(executable).read_bytes() == b"native-cli"
    assert requests.count(release.url) == 2


@pytest.mark.parametrize("changes", [
    {"archive": "https://attacker.example/cli_windows_x64.exe"},
    {"archive": f"{runtime._CLI_GCS_ROOT}/1.6.2-123456/windows-arm/cli_windows_arm64.exe"},
    {"cmd": "./unexpected.exe"},
    {"args": []},
    {"env": {"GEMINI_API_KEY": "invalid"}},
    {"sha256": "invalid"},
])
def test_registry_refuses_untrusted_or_unexpected_release_entries(serve_registry, changes):
    _, requests = serve_registry(entry_changes=changes)
    with pytest.raises(ValueError):
        install()
    assert requests == [runtime.REGISTRY_URL]
    assert runtime._active_release() is None


def test_update_never_downgrades_an_available_managed_cli(serve_registry):
    newer, _ = serve_registry("1.6.2")
    executable = install()
    older, requests = serve_registry("1.5.29", b"older")
    assert install() == executable
    assert older.url not in requests
    assert runtime._active_release() == newer


def test_verification_failure_keeps_the_active_cli(serve_registry):
    previous, _ = serve_registry()
    executable = install()
    serve_registry("1.6.3", b"unverified-bytes", entry_changes={"sha256": "0" * 64})
    with pytest.raises(ValueError, match="SHA256"):
        install()
    assert runtime._active_release() == previous
    assert runtime.resolve_cli_executable() == executable


def test_activation_failure_keeps_the_active_cli(serve_registry, monkeypatch):
    previous, _ = serve_registry()
    executable = install()
    serve_registry("1.6.3", b"new-cli")

    def fail_activation(_release):
        raise OSError("failed to write activation")

    monkeypatch.setattr(runtime, "_activate", fail_activation)
    with pytest.raises(OSError, match="failed to write"):
        install()
    assert runtime._active_release() == previous
    assert runtime.resolve_cli_executable() == executable


def test_cancelled_download_keeps_the_active_cli(serve_registry):
    previous, _ = serve_registry()
    executable = install()
    cancel = threading.Event()
    new, _ = serve_registry("1.6.3", b"new-cli", cancel_on_read=cancel)
    with pytest.raises(ValueError, match="取消"):
        install(cancel)
    assert not runtime._release_binary(new).exists()
    assert runtime._active_release() == previous
    assert runtime.resolve_cli_executable() == executable


def test_missing_cli_is_reported_by_model_catalog(monkeypatch):
    monkeypatch.setattr(runtime, "resolve_cli_executable", lambda: None)
    with pytest.raises(ValueError, match="尚未安裝 Antigravity CLI"):
        CliCatalog._executable("antigravity_cli", {"llm": {"antigravity_cli": {}}})



def test_catalog_login_is_explicit_and_excludes_private_mcp_context(monkeypatch):
    client = MagicMock()
    client.ensure_ready = AsyncMock()
    client.authenticate_personal = AsyncMock(return_value=True)
    client.aclose = AsyncMock()
    client._find_config_option = ACPStdioClient._find_config_option
    client._config_option_values = ACPStdioClient._config_option_values
    client._set_config_option = AsyncMock()
    client._session_config_options = [
        {'id': 'model', 'category': 'model', 'options': [
            {'value': 'gemini-current'}, {'value': 'third-party-model'}]},
        {'id': 'thinking_level', 'category': 'thought_level', 'options': [{'value': 'low'}]},
    ]
    settings = {'llm': {'antigravity_cli': {'effort': 'private-selection',
        'mcp_servers': [{'name': 'private', 'command': 'do-not-run'}]}}}
    original = deepcopy(settings)
    def factory(backend, **options):
        assert backend == 'antigravity_cli'
        assert not options['load_private_context'] and options['mcp_servers'] == []
        assert options['effort'] == '' and options['mode'] == ''
        for name in options['required_context_files']:
            assert Path(options['project_dir'], name).read_text() == ''
        return client
    monkeypatch.setattr('llm.client_factory.create_llm_client', factory)
    catalog = CliCatalog(lambda: settings)
    for explicit in (False, True):
        models = asyncio.run(catalog._query_protocol('antigravity_cli', settings,
            threading.Event(), time.monotonic()+5, authenticate=explicit))
        assert [(model.id, model.efforts) for model in models] == [('gemini-current', ('low',))]
    client.authenticate_personal.assert_awaited_once()
    assert client._catalog_only is True
    assert client.aclose.await_count == 2
    assert settings == original


def test_catalog_update_installs_the_cli_before_querying_without_mutating_settings(monkeypatch):
    from llm.model_catalog import ModelInfo
    settings = {'llm': {'antigravity_cli': {'mode': 'plan'}}}
    original = deepcopy(settings)
    seen = []

    def install(**_kwargs):
        seen.append('install')

    def executable(backend, options):
        seen.append('discover')
        return runtime.CLI_NAME

    async def query(backend, options, *args, **kwargs):
        seen.append('query')
        assert options == original
        return (ModelInfo('gemini-current', ('low',)),)

    catalog = CliCatalog(lambda: settings)
    monkeypatch.setattr(runtime, 'install_cli', install)
    monkeypatch.setattr(catalog, '_executable', executable)
    monkeypatch.setattr(catalog, '_query_protocol', query)
    models = catalog.query('antigravity_cli', True, cancel=threading.Event())
    assert models[0].id == 'gemini-current'
    assert seen == ['install', 'discover', 'query']
    assert settings == original


@pytest.mark.skipif(os.environ.get('AI_GOVERNESS_NATIVE_TESTS') != '1', reason='Opt-in native Tk setup')
def test_native_update_button_requests_cli_install_and_model_query(monkeypatch):
    import customtkinter as ctk
    from core.settings_schema import public_defaults
    from llm.model_catalog import ModelInfo
    from ui.startup import StartupView
    monkeypatch.setattr(CliCatalog, '_executable', lambda *args: runtime.CLI_NAME)
    settings = deepcopy(public_defaults())
    settings['llm']['active_backend'] = 'antigravity_cli'
    catalog = CliCatalog(lambda: {})
    query = MagicMock(return_value=(ModelInfo('gemini-current', ('low',)),))
    monkeypatch.setattr(catalog, 'query', query)
    root = ctk.CTk()
    root.withdraw()
    view = StartupView(root, settings, lambda *args: None, catalog=catalog)
    try:
        assert view.update_button.cget('text') == '安裝／更新 Antigravity CLI 並查詢模型'
        view.update_button.invoke()
        view.query_thread.join(timeout=2)
        view.poll_query()
        assert view.ready
        assert query.call_args.args == ('antigravity_cli', True)
        assert 'executable' not in view.draft_snapshot()['llm']['antigravity_cli']
    finally:
        view.destroy()
        for job in root.tk.call('after', 'info'):
            root.after_cancel(job)
        root.destroy()


@pytest.mark.parametrize('key,value', [('auth_method', 'api-key'), ('subscription_only', False)])
def test_antigravity_schema_rejects_non_subscription_route(key, value):
    with pytest.raises(SettingsError):
        validate_field(('llm', 'antigravity_cli', key), value)
    assert field_spec(('llm', 'antigravity_cli', 'mcp_servers'), []).kind == 'json_list'


@pytest.mark.parametrize('value', ['C:/task', [None], [42], [''], ['   ']])
def test_filesystem_scope_schema_rejects_invalid_path_lists(value):
    with pytest.raises(SettingsError):
        validate_field(('llm', 'antigravity_cli', 'filesystem_roots'), value)


@pytest.mark.parametrize('backend,model,effort,expected', [
    ('antigravity_cli', 'gemini-4-argon-low', '', ('gemini-4-argon', 'low')),
    ('antigravity_cli', 'gemini-3.8-flash-medium', 'medium', ('gemini-3.8-flash', 'medium')),
    ('antigravity_cli', 'gemini-4-argon-low', 'high', ('gemini-4-argon-low', 'high')),
    ('antigravity_cli', 'claude-legacy', '', ('claude-legacy', '')),
    ('opencode_cli', 'gemini-4-argon-low', '', ('gemini-4-argon-low', '')),
])
def test_startup_preserves_legacy_model_variant_selection(backend, model, effort, expected):
    from ui.startup import preferred_selection
    assert preferred_selection(backend, model, effort) == expected


@pytest.mark.skipif(os.environ.get('AI_GOVERNESS_NATIVE_TESTS') != '1', reason='Opt-in native Tk setup')
@pytest.mark.parametrize('old_model,old_effort,requires_choice', [
    ('gemini-4-argon-low', '', False),
    ('claude-legacy', '', True),
    ('gemini-4-argon-low', 'high', True),
    ('gemini-4-argon', 'retired-effort', True),
])
def test_native_catalog_migration_never_silently_changes_model_or_effort(monkeypatch, old_model, old_effort, requires_choice):
    import customtkinter as ctk
    from core.settings_schema import public_defaults
    from llm.model_catalog import ModelInfo
    from ui.startup import StartupView
    monkeypatch.setattr(CliCatalog, '_executable', lambda *args: runtime.CLI_NAME)
    settings = deepcopy(public_defaults())
    settings['llm']['active_backend'] = 'antigravity_cli'
    settings['llm']['antigravity_cli'].update(model=old_model, effort=old_effort)
    catalog = MagicMock()
    catalog.query.return_value = (ModelInfo('gemini-3.8-flash', ('low', 'high')),
                                  ModelInfo('gemini-4-argon', ('low', 'high')))
    root = ctk.CTk()
    root.withdraw()
    view = StartupView(root, settings, lambda *args: None, catalog=catalog)
    try:
        view.query(advance_after=True)
        view.query_thread.join(timeout=2)
        view.poll_query()
        assert view.ready
        if requires_choice:
            assert view.step == 0
            assert view.model.get() == '請選擇模型'
            assert view.model_menu.cget('state') == 'readonly'
            assert '重新選擇' in view.status.full_text
            assert view.draft_snapshot()['llm']['antigravity_cli']['model'] == old_model
            view.advance()
            assert view.step == 0
            view.model.set('gemini-4-argon')
            view.select_model('gemini-4-argon')
            view.advance()
            assert view.step == 1
        else:
            assert view.step == 1
            assert (view.model.get(), view.effort.get()) == ('gemini-4-argon', 'low')
    finally:
        view.destroy()
        for job in root.tk.call('after', 'info'):
            root.after_cancel(job)
        root.destroy()


@pytest.mark.skipif(os.environ.get('AI_GOVERNESS_NATIVE_TESTS') != '1', reason='Opt-in native Tk setup')
def test_native_startup_login_button_requests_only_explicit_personal_login(monkeypatch):
    import customtkinter as ctk
    from core.settings_schema import public_defaults
    from llm.model_catalog import ModelInfo
    from ui.startup import StartupView
    monkeypatch.setattr(CliCatalog, '_executable', lambda *args: runtime.CLI_NAME)
    calls = []
    catalog = CliCatalog(lambda: {})
    def query(*args, **kwargs):
        calls.append((args, kwargs))
        return (ModelInfo('gemini-current', ('low',)),)
    monkeypatch.setattr(catalog, 'query', query)
    root = ctk.CTk()
    root.withdraw()
    view = StartupView(root, deepcopy(public_defaults()), lambda *args: None, catalog=catalog)
    try:
        assert view.auth_button.cget('text') == '登入 Google AI Pro 並查詢模型'
        assert 'Antigravity CLI' in view.update_button.cget('text')
        view.auth_button.invoke()
        view.query_thread.join(timeout=2)
        view.poll_query()
        assert view.ready
        assert calls[0][0] == ('antigravity_cli', False)
        assert calls[0][1]['authenticate'] is True
        assert calls[0][1]['timeout'] == 480
    finally:
        view.destroy()
        for job in root.tk.call('after', 'info'):
            root.after_cancel(job)
        root.destroy()
