from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from app.cloud_sync import (
    DEFAULT_GITHUB_CLIENT_ID,
    SYNC_GIST_FILENAME,
    SYNC_SCHEMA_VERSION,
    CloudSyncError,
    GitHubGistProvider,
    SyncAuthError,
    SyncConflictError,
    SyncEncryptionError,
    build_sync_envelope,
    decrypt_sync_payload,
    encrypt_sync_payload,
    parse_sync_envelope,
    poll_github_device_flow,
    start_github_device_flow,
)
from app.lite_i18n import LANGUAGES, STRINGS
from app.state import StateStore


class TestCloudSyncCrypto(unittest.TestCase):
    def test_encrypt_decrypt_roundtrip(self) -> None:
        payload = {
            "subscriptions": [{"id": "sub_1", "name": "MySub", "url": "https://example.com/sub"}],
            "profiles": [{"id": "p_1", "name": "🇩🇪 Germany", "server": "1.2.3.4", "server_port": 443}],
            "ports": [{"id": "slot_1", "port": 10801, "label": "DE", "enabled": True, "profile_id": "p_1"}],
            "settings": {"core_engine": "xray"},
        }
        enc = encrypt_sync_payload(payload, "super-secret-pass")
        self.assertEqual(enc["kdf"], "pbkdf2-hmac-sha256")
        self.assertIn("ciphertext_b64", enc)
        self.assertIn("mac_b64", enc)

        dec = decrypt_sync_payload(enc, "super-secret-pass")
        self.assertEqual(dec, payload)

    def test_decrypt_wrong_passphrase_fails(self) -> None:
        enc = encrypt_sync_payload({"ports": []}, "correct-pass")
        with self.assertRaises(SyncEncryptionError) as ctx:
            decrypt_sync_payload(enc, "wrong-pass")
        self.assertEqual(ctx.exception.code, "wrong_passphrase")

    def test_decrypt_empty_passphrase_fails(self) -> None:
        enc = encrypt_sync_payload({"ports": []}, "correct-pass")
        with self.assertRaises(SyncEncryptionError) as ctx:
            decrypt_sync_payload(enc, "")
        self.assertEqual(ctx.exception.code, "passphrase_required")

    def test_decrypt_tampered_mac_fails(self) -> None:
        enc = encrypt_sync_payload({"ports": [1, 2, 3]}, "correct-pass")
        enc["mac_b64"] = "A" * 43 + "="
        with self.assertRaises(SyncEncryptionError) as ctx:
            decrypt_sync_payload(enc, "correct-pass")
        self.assertEqual(ctx.exception.code, "wrong_passphrase")

    def test_envelope_plain_and_encrypted(self) -> None:
        payload = {"subscriptions": [], "profiles": [], "ports": [], "settings": {}}
        plain_env = build_sync_envelope(payload, revision=2, device_name="TestPC")
        self.assertEqual(plain_env["schema"], SYNC_SCHEMA_VERSION)
        self.assertFalse(plain_env["encrypted"])
        meta, parsed = parse_sync_envelope(json.dumps(plain_env))
        self.assertEqual(meta["revision"], 2)
        self.assertEqual(meta["device_name"], "TestPC")
        self.assertEqual(parsed, payload)

        enc_env = build_sync_envelope(payload, revision=5, encryption_passphrase="pw123", device_name="MacBook")
        self.assertTrue(enc_env["encrypted"])
        self.assertNotIn("payload", enc_env)
        meta2, parsed2 = parse_sync_envelope(json.dumps(enc_env), encryption_passphrase="pw123")
        self.assertEqual(meta2["revision"], 5)
        self.assertTrue(meta2["encrypted"])
        self.assertEqual(parsed2, payload)


class TestGitHubDeviceFlow(unittest.TestCase):
    def test_default_client_id_is_set(self) -> None:
        self.assertEqual(DEFAULT_GITHUB_CLIENT_ID, "Ov23lioc4xIOcprjRCqV")

    @mock.patch("app.cloud_sync._http_json_request")
    def test_start_device_flow_success(self, mock_req: mock.MagicMock) -> None:
        mock_req.return_value = (
            200,
            {},
            {
                "device_code": "dev_abc",
                "user_code": "ABCD-1234",
                "verification_uri": "https://github.com/login/device",
                "expires_in": 900,
                "interval": 5,
            },
        )
        res = start_github_device_flow()
        self.assertEqual(res.device_code, "dev_abc")
        self.assertEqual(res.user_code, "ABCD-1234")
        self.assertEqual(res.verification_uri, "https://github.com/login/device")

    @mock.patch("app.cloud_sync._http_json_request")
    def test_poll_device_flow_pending_slowdown_then_token(self, mock_req: mock.MagicMock) -> None:
        mock_req.side_effect = [
            (200, {}, {"error": "authorization_pending"}),
            (200, {}, {"error": "slow_down", "interval": 10}),
            (200, {}, {"access_token": "gho_test_token_123", "token_type": "bearer", "scope": "gist"}),
        ]
        tok = poll_github_device_flow("dev_abc", interval=5, expires_in=60, sleep_fn=lambda _s: None)
        self.assertEqual(tok, "gho_test_token_123")
        self.assertEqual(mock_req.call_count, 3)

    @mock.patch("app.cloud_sync._http_json_request")
    def test_poll_device_flow_cancelled(self, mock_req: mock.MagicMock) -> None:
        ev = threading.Event()
        ev.set()
        with self.assertRaises(SyncAuthError) as ctx:
            poll_github_device_flow("dev_abc", stop_event=ev, sleep_fn=lambda _s: None)
        self.assertEqual(ctx.exception.code, "cancelled")
        mock_req.assert_not_called()

    @mock.patch("app.cloud_sync._http_json_request")
    def test_poll_device_flow_access_denied(self, mock_req: mock.MagicMock) -> None:
        mock_req.return_value = (200, {}, {"error": "access_denied"})
        with self.assertRaises(SyncAuthError) as ctx:
            poll_github_device_flow("dev_abc", sleep_fn=lambda _s: None)
        self.assertEqual(ctx.exception.code, "access_denied")


class TestGitHubGistProvider(unittest.TestCase):
    @mock.patch("app.cloud_sync._http_json_request")
    def test_verify_auth_success_and_missing_scope(self, mock_req: mock.MagicMock) -> None:
        mock_req.return_value = (
            200,
            {"x-oauth-scopes": "gist, read:user"},
            {"login": "gryuser", "name": "Gry", "avatar_url": "https://avatars.example/1"},
        )
        prov = GitHubGistProvider("gho_valid")
        acc = prov.verify_auth()
        self.assertEqual(acc.login, "gryuser")
        self.assertEqual(acc.provider, "github")

        mock_req.return_value = (
            200,
            {"x-oauth-scopes": "read:user"},
            {"login": "gryuser"},
        )
        with self.assertRaises(SyncAuthError) as ctx:
            prov.verify_auth()
        self.assertEqual(ctx.exception.code, "missing_gist_scope")

    @mock.patch("app.cloud_sync._http_json_request")
    def test_push_creates_private_gist_and_pull_reads_it(self, mock_req: mock.MagicMock) -> None:
        stored_content: dict[str, str] = {}

        def fake_http(url: str, *, method: str = "GET", headers=None, body_bytes=None, timeout=15.0, proxy_port=None):
            if method == "GET" and "/gists?per_page=100" in url:
                if not stored_content:
                    return 200, {}, []
                return 200, {}, [
                    {
                        "id": "gist_123",
                        "public": False,
                        "updated_at": "2026-12-26T10:00:00Z",
                        "files": {SYNC_GIST_FILENAME: {"content": stored_content["text"], "truncated": False}},
                    }
                ]
            if method == "GET" and url.endswith("/gists/gist_123"):
                return 200, {}, {
                    "id": "gist_123",
                    "public": False,
                    "updated_at": "2026-12-26T10:00:00Z",
                    "files": {SYNC_GIST_FILENAME: {"content": stored_content["text"], "truncated": False}},
                }
            if method == "POST" and url.endswith("/gists"):
                body = json.loads(body_bytes.decode("utf-8"))
                self.assertFalse(body["public"])
                stored_content["text"] = body["files"][SYNC_GIST_FILENAME]["content"]
                return 201, {}, {"id": "gist_123", "updated_at": "2026-12-26T10:00:00Z"}
            raise AssertionError(f"Unexpected HTTP {method} {url}")

        mock_req.side_effect = fake_http
        prov = GitHubGistProvider("gho_valid")
        payload = {"subscriptions": [], "profiles": [], "ports": [], "settings": {"core_engine": "xray"}}
        push_res = prov.push(payload, encryption_passphrase="secret")
        self.assertEqual(push_res.gist_id, "gist_123")
        self.assertEqual(push_res.revision, 1)
        self.assertTrue(push_res.encrypted)

        pull_res = prov.pull(encryption_passphrase="secret")
        self.assertEqual(pull_res.gist_id, "gist_123")
        self.assertEqual(pull_res.payload, payload)

    @mock.patch("app.cloud_sync._http_json_request")
    def test_push_detects_conflict_unless_forced(self, mock_req: mock.MagicMock) -> None:
        remote_env = build_sync_envelope(
            {"subscriptions": [], "profiles": [], "ports": [], "settings": {}},
            revision=4,
            device_name="OtherPC",
            updated_at="2026-12-26T12:00:00Z",
        )
        remote_gist = {
            "id": "gist_999",
            "public": False,
            "updated_at": "2026-12-26T12:00:00Z",
            "files": {SYNC_GIST_FILENAME: {"content": json.dumps(remote_env), "truncated": False}},
        }

        def fake_http(url: str, *, method: str = "GET", headers=None, body_bytes=None, timeout=15.0, proxy_port=None):
            if method == "GET" and url.endswith("/gists/gist_999"):
                return 200, {}, remote_gist
            if method == "PATCH" and url.endswith("/gists/gist_999"):
                return 200, {}, {"id": "gist_999", "updated_at": "2026-12-26T12:05:00Z"}
            raise AssertionError(f"Unexpected HTTP {method} {url}")

        mock_req.side_effect = fake_http
        prov = GitHubGistProvider("gho_valid", gist_id="gist_999")
        with self.assertRaises(SyncConflictError) as ctx:
            prov.push(
                {"subscriptions": [], "profiles": [], "ports": [], "settings": {}},
                last_known_remote_updated_at="2026-12-26T11:00:00Z",
                last_known_revision=2,
                force=False,
            )
        self.assertEqual(ctx.exception.remote_revision, 4)
        self.assertEqual(ctx.exception.remote_device, "OtherPC")

        forced = prov.push(
            {"subscriptions": [], "profiles": [], "ports": [], "settings": {}},
            last_known_remote_updated_at="2026-12-26T11:00:00Z",
            last_known_revision=2,
            force=True,
        )
        self.assertEqual(forced.revision, 5)


class TestStateStoreCloudSync(unittest.TestCase):
    def test_export_import_preserves_local_secrets_and_masks_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "state.json"
            store = StateStore(state_path=st_path)
            store.update_settings(
                {
                    "theme": "light",
                    "language": "en",
                    "core_engine": "sing-box",
                    "cloud_github_token": "gho_very_secret_token_123456",
                    "cloud_github_user": "gryuser",
                }
            )
            pub = store.get_public_settings()
            self.assertNotIn("cloud_github_token", pub)
            self.assertTrue(pub["has_cloud_token"])
            self.assertEqual(pub["cloud_github_user"], "gryuser")

            local_hwid = store.get_settings()["device_hwid"]
            exported = store.export_sync_payload()
            self.assertNotIn("cloud_github_token", exported["settings"])
            self.assertNotIn("device_hwid", exported["settings"])
            self.assertNotIn("theme", exported["settings"])
            self.assertEqual(exported["settings"]["core_engine"], "sing-box")

            # Import payload from another device
            incoming = {
                "subscriptions": [{"id": "sub_a", "name": "VPNUS", "url": "https://sub.example/1"}],
                "profiles": [
                    {
                        "id": "p_a",
                        "name": "DE",
                        "protocol": "vless",
                        "server": "10.0.0.1",
                        "server_port": 443,
                        "source_type": "subscription",
                        "source_id": "sub_a",
                    }
                ],
                "ports": [
                    {
                        "id": "slot_a",
                        "port": 10879,
                        "label": "Germany",
                        "enabled": True,
                        "profile_id": "p_a",
                    }
                ],
                "settings": {"core_engine": "xray", "base_port": 10820},
            }
            stats = store.import_sync_payload(incoming)
            self.assertEqual(stats, {"subscriptions": 1, "profiles": 1, "ports": 1})

            # Local-only settings must remain intact
            after = store.get_settings()
            self.assertEqual(after["theme"], "light")
            self.assertEqual(after["language"], "en")
            self.assertEqual(after["device_hwid"], local_hwid)
            self.assertEqual(after["cloud_github_token"], "gho_very_secret_token_123456")
            self.assertEqual(after["core_engine"], "xray")
            self.assertEqual(after["base_port"], 10820)

    def test_import_without_ports_preserves_local_sockets_and_rebinds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "state.json"
            store = StateStore(state_path=st_path)
            # Local MacBook setup: 1 local port (20846, allow_lan=False) bound to a Germany server
            store.import_sync_payload(
                {
                    "subscriptions": [{"id": "sub_old", "name": "Old", "url": "https://old.example/sub"}],
                    "profiles": [
                        {
                            "id": "p_mac_de",
                            "name": "Germany",
                            "protocol": "vless",
                            "server": "10.0.0.1",
                            "server_port": 443,
                            "match_key": "germany",
                            "source_type": "subscription",
                            "source_id": "sub_old",
                        }
                    ],
                    "ports": [
                        {
                            "id": "slot_mac",
                            "port": 20846,
                            "label": "Mac Browser",
                            "enabled": True,
                            "allow_lan": False,
                            "profile_id": "p_mac_de",
                        }
                    ],
                    "settings": {"allow_lan": False},
                },
                include_ports=True,
            )

            # Incoming Windows cloud backup has 2 ports including LAN 0.0.0.0 port 10879
            stats = store.import_sync_payload(
                {
                    "subscriptions": [{"id": "sub_win", "name": "VPNUS", "url": "https://vpnus.example/sub"}],
                    "profiles": [
                        {
                            "id": "p_win_de",
                            "name": "🇩🇪 Germany",
                            "protocol": "vless",
                            "server": "10.0.0.2",
                            "server_port": 443,
                            "match_key": "germany",
                            "source_type": "subscription",
                            "source_id": "sub_win",
                        },
                        {
                            "id": "p_win_us",
                            "name": "🇺🇸 USA",
                            "protocol": "vless",
                            "server": "10.0.0.3",
                            "server_port": 443,
                            "match_key": "usa",
                            "source_type": "subscription",
                            "source_id": "sub_win",
                        },
                    ],
                    "ports": [
                        {"id": "slot_home", "port": 10879, "label": "Home LAN", "enabled": True, "allow_lan": True, "profile_id": "p_win_de"},
                        {"id": "slot_pc", "port": 10801, "label": "PC", "enabled": True, "allow_lan": False, "profile_id": "p_win_us"},
                    ],
                    "settings": {"allow_lan": True, "core_engine": "xray"},
                },
                include_ports=False,
            )
            self.assertEqual(stats, {"subscriptions": 1, "profiles": 2, "ports": 1})
            snap = store.get_public_snapshot({}, [])
            self.assertEqual(len(snap["ports"]), 1)
            self.assertEqual(snap["ports"][0]["port"], 20846)
            self.assertEqual(snap["ports"][0]["label"], "Mac Browser")
            self.assertFalse(snap["ports"][0]["allow_lan"])
            self.assertEqual(snap["ports"][0]["profile_id"], "p_win_de")
            self.assertFalse(snap["settings"]["allow_lan"])

    def test_all_cloud_i18n_keys_exist_in_all_languages(self) -> None:
        cloud_keys = [k for k in STRINGS["ru"] if k.startswith("cloud_")]
        self.assertGreaterEqual(len(cloud_keys), 25)
        for lang_code, _label in LANGUAGES:
            for key in cloud_keys:
                self.assertIn(key, STRINGS[lang_code], f"Missing {key} in {lang_code}")
                self.assertTrue(STRINGS[lang_code][key].strip(), f"Empty {key} in {lang_code}")


if __name__ == "__main__":
    unittest.main()
