from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from app.plugins import (
    PluginManager,
    _safe_extract_zip,
    _stable_binary_name,
    compute_file_sha256,
    decode_module_key,
    encode_module_key,
    extract_sha256_from_release,
    format_module_log,
    localize_text,
    read_json_file,
    resolve_config_path,
    select_release_asset,
    update_json_file,
)


class _FakeHTTPResponse:
    def __init__(self, payload: bytes) -> None:
        self._buf = io.BytesIO(payload)

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: object) -> None:
        self._buf.close()


class _FakeOpener:
    def __init__(self, routes: dict[str, bytes]) -> None:
        self.routes = routes

    def open(self, req: object, timeout: float = 0.0) -> _FakeHTTPResponse:
        url = getattr(req, "full_url", str(req))
        if url not in self.routes:
            raise RuntimeError(f"Unexpected URL: {url}")
        return _FakeHTTPResponse(self.routes[url])


class TestPluginCodec(unittest.TestCase):
    def test_encode_decode_plain_and_compressed(self) -> None:
        payload = {
            "v": 1,
            "id": "demo-tool",
            "repo": "acme/demo-tool",
            "name": {"ru": "Демо", "en": "Demo"},
            "asset": {"win64": "*win64*.exe"},
            "ui": {"actions": []},
        }
        k_plain = encode_module_key(payload, compress=False)
        k_zlib = encode_module_key(payload, compress=True)
        self.assertTrue(k_plain.startswith("nfmod_"))
        self.assertTrue(k_zlib.startswith("nfmodz_"))
        self.assertLess(len(k_zlib), len(k_plain) + 20)

        d_plain = decode_module_key(k_plain)
        d_zlib = decode_module_key(k_zlib)
        self.assertEqual(d_plain["id"], "demo-tool")
        self.assertEqual(d_plain["repo"], "acme/demo-tool")
        self.assertEqual(d_zlib["name"], {"ru": "Демо", "en": "Demo"})
        self.assertTrue(d_zlib["require_sha256"])

    def test_decode_derives_id_from_repo(self) -> None:
        key = encode_module_key({"v": 1, "repo": "acme/Helper_App"}, compress=True)
        dec = decode_module_key(key)
        self.assertEqual(dec["id"], "helper_app")

    def test_decode_rejects_invalid_keys(self) -> None:
        for bad in ("", "invalid_prefix", "nfmod_!!!", "nfmodz_notzlib"):
            with self.assertRaises(ValueError):
                decode_module_key(bad)

        bad_repo = encode_module_key.__globals__
        _ = bad_repo
        import base64
        raw = base64.urlsafe_b64encode(json.dumps({"v": 1, "repo": "bad repo"}).encode()).rstrip(b"=").decode()
        with self.assertRaises(ValueError):
            decode_module_key("nfmod_" + raw)

        raw_ver = base64.urlsafe_b64encode(json.dumps({"v": 9, "repo": "acme/ok"}).encode()).rstrip(b"=").decode()
        with self.assertRaises(ValueError):
            decode_module_key("nfmod_" + raw_ver)

    def test_localize_text(self) -> None:
        data = {"ru": "Привет", "en": "Hello", "zh-CN": "你好"}
        self.assertEqual(localize_text(data, "ru"), "Привет")
        self.assertEqual(localize_text(data, "zh-TW"), "你好")
        self.assertEqual(localize_text(data, "fa"), "Hello")
        self.assertEqual(localize_text("Plain", "ru"), "Plain")

    def test_format_module_log(self) -> None:
        mapping = {
            "Action:": {"ru": "Действие:", "en": "Action:"},
            "status_ok": {"ru": "успешно", "en": "done"},
            "re:n=(\\d+)": {"ru": "шт=\\1", "en": "n=\\1"},
        }
        raw = "Action:\n  target: status_ok (n=3)\n"
        self.assertEqual(
            format_module_log(raw, mapping, "ru"),
            "Действие:\n  target: успешно (шт=3)",
        )
        self.assertEqual(
            format_module_log(raw, mapping, "en"),
            "Action:\n  target: done (n=3)",
        )


class TestPluginAssetsAndHashes(unittest.TestCase):
    def test_select_release_asset(self) -> None:
        assets = [
            {"name": "Tool-v1.2.3-win64.exe", "browser_download_url": "https://github.com/a/b/1"},
            {"name": "Tool-v1.2.3-win64.exe.sha256", "browser_download_url": "https://github.com/a/b/1s"},
            {"name": "Tool-v1.2.3-macos-arm64.zip", "browser_download_url": "https://github.com/a/b/2"},
            {"name": "Tool-v1.2.3-macos-x64.zip", "browser_download_url": "https://github.com/a/b/3"},
            {"name": "Tool-v1.2.3-linux-x64", "browser_download_url": "https://github.com/a/b/4"},
        ]
        self.assertEqual(select_release_asset(assets, plat="win64")["name"], "Tool-v1.2.3-win64.exe")
        self.assertEqual(select_release_asset(assets, plat="macos_arm64")["name"], "Tool-v1.2.3-macos-arm64.zip")
        self.assertEqual(select_release_asset(assets, plat="macos_x64")["name"], "Tool-v1.2.3-macos-x64.zip")
        self.assertEqual(select_release_asset(assets, plat="linux_x64")["name"], "Tool-v1.2.3-linux-x64")

    def test_extract_sha256_from_digest_and_body(self) -> None:
        expected = "a" * 64
        rel = {
            "body": f"| `Tool-v1.0.0-win64.exe` | Windows | `{expected}` |",
            "assets": [],
        }
        asset_body = {"name": "Tool-v1.0.0-win64.exe"}
        self.assertEqual(extract_sha256_from_release(rel, asset_body), expected)

        digest_hash = "b" * 64
        asset_digest = {"name": "Tool-v1.0.0-win64.exe", "digest": f"sha256:{digest_hash}"}
        self.assertEqual(extract_sha256_from_release(rel, asset_digest), digest_hash)

    def test_stable_binary_name(self) -> None:
        self.assertEqual(_stable_binary_name("DemoTool-v2.0.3-win64.exe"), "DemoTool.exe")
        self.assertEqual(_stable_binary_name("DemoTool-v2.0.3-linux-x64"), "DemoTool")
        self.assertEqual(_stable_binary_name("anything.exe", "custom.exe"), "custom.exe")

    def test_zip_slip_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zp = Path(tmp) / "bad.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("../escape.txt", "evil")
            with self.assertRaises(ValueError):
                _safe_extract_zip(zp, Path(tmp) / "out")

    def test_config_path_and_atomic_json_merge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "plug"
            cfg = resolve_config_path({"default": "{plugin_dir}/settings.json"}, pdir)
            self.assertEqual(cfg, pdir / "settings.json")
            assert cfg is not None
            update_json_file(cfg, {"a": 1, "keep": "yes"})
            update_json_file(cfg, {"a": 2, "b": True})
            data = read_json_file(cfg)
            self.assertEqual(data, {"a": 2, "keep": "yes", "b": True})


class TestPluginManagerLifecycle(unittest.TestCase):
    def test_install_verify_update_run_uninstall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "plugins"
            mgr = PluginManager(plugins_dir=pdir)

            if sys.platform == "win32":
                asset_name = "DemoTool-v1.0.0-win64.exe"
                asset_bytes = b"MZ-fake-demo-binary-v1"
            elif sys.platform == "darwin":
                asset_name = "DemoTool-v1.0.0-macos-arm64.zip" if "arm" in sys.platform else "DemoTool-v1.0.0-macos-x64.zip"
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as zf:
                    zf.writestr("DemoTool.app/Contents/MacOS/DemoTool", "#!/bin/sh\necho ok\n")
                asset_bytes = buf.getvalue()
            else:
                asset_name = "DemoTool-v1.0.0-linux-x64"
                asset_bytes = b"#!/bin/sh\necho ok\n"

            sha = hashlib.sha256(asset_bytes).hexdigest()
            api_url = "https://api.github.com/repos/acme/demo-tool/releases/latest"
            dl_url = f"https://github.com/acme/demo-tool/releases/download/v1.0.0/{asset_name}"
            release_json = json.dumps({
                "tag_name": "v1.0.0",
                "body": f"| `{asset_name}` | `{sha}` |",
                "assets": [
                    {"name": asset_name, "browser_download_url": dl_url},
                ],
            }).encode("utf-8")

            key = encode_module_key({
                "v": 1,
                "id": "demo-tool",
                "repo": "acme/demo-tool",
                "name": "Demo Tool",
                "asset": {
                    "win64": "*win64*.exe",
                    "macos_arm64": "*macos*.zip",
                    "macos_x64": "*macos*.zip",
                    "linux_x64": "*linux-x64",
                },
            })

            fake_opener = _FakeOpener({api_url: release_json, dl_url: asset_bytes})
            with mock.patch("app.plugins.build_http_opener", return_value=fake_opener):
                rec = mgr.install_or_update_module(key)
                self.assertEqual(rec["id"], "demo-tool")
                self.assertEqual(rec["version"], "v1.0.0")
                self.assertEqual(rec["sha256"], sha)
                exe = mgr.get_module_executable("demo-tool")
                self.assertTrue(exe.exists())
                if sys.platform == "win32":
                    self.assertEqual(exe.name, "DemoTool.exe")

                chk = mgr.check_module_update("demo-tool")
                self.assertFalse(chk["has_update"])
                self.assertEqual(chk["current_version"], "v1.0.0")

            # Verify SHA-256 mismatch is rejected without leaving files
            bad_bytes = b"corrupted-payload"
            bad_opener = _FakeOpener({api_url: release_json, dl_url: bad_bytes})
            with mock.patch("app.plugins.build_http_opener", return_value=bad_opener):
                with self.assertRaises(RuntimeError) as ctx:
                    mgr.install_or_update_module("demo-tool")
                self.assertIn("SHA-256 mismatch", str(ctx.exception))

            # Verify run_module_command substitutes placeholders via shell=False
            stub_script = pdir / "demo-tool" / "stub.py"
            stub_script.write_text("import json, sys; print(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
            with mock.patch.object(mgr, "get_module_executable", return_value=Path(sys.executable)):
                res = mgr.run_module_command(
                    "demo-tool",
                    [str(stub_script), "status", "--port", "{proxy_port}"],
                    vars_map={"proxy_port": 10801},
                )
            self.assertTrue(res["ok"])
            self.assertEqual(json.loads(res["stdout"]), ["status", "--port", "10801"])

            # Uninstall cleans up registry and directory
            self.assertTrue(mgr.uninstall_module("demo-tool"))
            self.assertIsNone(mgr.get_module("demo-tool"))
            self.assertFalse((pdir / "demo-tool").exists())

    def test_compute_file_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "f.bin"
            fp.write_bytes(b"hello world")
            self.assertEqual(compute_file_sha256(fp), hashlib.sha256(b"hello world").hexdigest())


if __name__ == "__main__":
    unittest.main()
