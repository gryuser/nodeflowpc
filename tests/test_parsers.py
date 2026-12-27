from __future__ import annotations

import base64
import json
import socket
import subprocess
import sys
import tempfile
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
from pathlib import Path
from unittest import mock

from app.http_client import build_http_opener, format_local_proxy_url, get_ssl_context
from app.monitor import PortRouterController, measure_tcp_ping
from app.parsers import (
    build_singbox_config,
    build_singbox_config_from_ports,
    build_subscription_headers,
    build_xray_config,
    build_xray_config_from_ports,
    derive_ports_map_url,
    fetch_and_parse_subscription,
    fetch_url_text,
    is_placeholder_profiles,
    parse_proxy_link,
    parse_subscription_content,
)
from app.singbox import SingBoxManager
from app.state import StateStore, get_macos_autostart, set_macos_autostart
from app.updater import (
    check_github_release,
    launch_apply_update_script,
    parse_github_release_payload,
    safe_extract_zip,
    select_release_asset,
    write_apply_update_script,
    write_macos_apply_update_script,
)
from app.version import (
    APP_NAME,
    APP_TITLE,
    APP_VERSION,
    DEFAULT_UPDATE_REPO,
    get_app_platform,
    is_newer_version,
    parse_semver,
)


class ParserAndStateTests(unittest.TestCase):
    def test_vless_reality_and_empty_params(self) -> None:
        link = (
            "vless://11111111-2222-3333-4444-555555555555@203.0.113.10:443"
            "?security=reality&type=tcp&headerType=&path=&host=&flow=xtls-rprx-vision"
            "&sni=dl.google.com&fp=chrome&pbk=TEST_PBK_VALUE_123456&sid=a1b2c3d4e5f60718"
            "#%F0%9F%87%BA%F0%9F%87%B8%20USA%20mrgr"
        )
        p = parse_proxy_link(link)
        self.assertEqual(p["protocol"], "vless")
        self.assertEqual(p["server"], "203.0.113.10")
        self.assertEqual(p["match_key"], "usa")
        self.assertNotIn("headerType=&", p["raw_link"])
        out = p["outbound"]
        self.assertEqual(out["flow"], "xtls-rprx-vision")
        self.assertEqual(out["packet_encoding"], "xudp")
        self.assertTrue(out["tls"]["reality"]["enabled"])
        self.assertEqual(out["tls"]["utls"]["fingerprint"], "chrome")

    def test_vmess_ws_tls(self) -> None:
        vm_json = {
            "v": "2",
            "ps": "🇩🇪 Frankfurt WS",
            "add": "198.51.100.20",
            "port": "443",
            "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "aid": "0",
            "scy": "auto",
            "net": "ws",
            "host": "cdn.example.com",
            "path": "/ws?ed=2048",
            "tls": "tls",
            "sni": "cdn.example.com",
            "fp": "chrome",
        }
        link = "vmess://" + base64.b64encode(json.dumps(vm_json).encode()).decode()
        p = parse_proxy_link(link)
        self.assertEqual(p["protocol"], "vmess")
        self.assertEqual(p["match_key"], "germany")
        self.assertEqual(p["outbound"]["transport"]["type"], "ws")
        self.assertEqual(p["outbound"]["transport"]["path"], "/ws")
        self.assertEqual(p["outbound"]["transport"]["max_early_data"], 2048)

    def test_trojan_grpc(self) -> None:
        link = "trojan://secretpass@198.51.100.30:443?type=grpc&serviceName=mygrpc&sni=example.org#🇫🇮%20Finland"
        p = parse_proxy_link(link)
        self.assertEqual(p["protocol"], "trojan")
        self.assertEqual(p["match_key"], "finland")
        self.assertEqual(p["outbound"]["transport"]["service_name"], "mygrpc")
        self.assertTrue(p["outbound"]["tls"]["enabled"])

    def test_ss_sip002_and_legacy(self) -> None:
        cred_b64 = base64.urlsafe_b64encode(b"2022-blake3-aes-128-gcm:pass123").decode().rstrip("=")
        p1 = parse_proxy_link(f"ss://{cred_b64}@203.0.113.40:8388#🇯🇵%20Tokyo")
        self.assertEqual(p1["protocol"], "shadowsocks")
        self.assertEqual(p1["outbound"]["method"], "2022-blake3-aes-128-gcm")
        self.assertEqual(p1["match_key"], "japan")

        legacy_b64 = base64.b64encode(b"chacha20-ietf-poly1305:mypass@203.0.113.41:8389").decode()
        p2 = parse_proxy_link(f"ss://{legacy_b64}#🇸🇬%20Singapore")
        self.assertEqual(p2["outbound"]["server"], "203.0.113.41")
        self.assertEqual(p2["outbound"]["server_port"], 8389)
        self.assertEqual(p2["match_key"], "singapore")

    def test_base64_subscription_and_port_preservation_on_ip_rotation(self) -> None:
        v1 = (
            "vless://11111111-1111-1111-1111-111111111111@203.0.113.1:443?security=reality&pbk=PBK1&sid=1111&sni=dl.google.com#🇺🇸%20USA\n"
            "vless://22222222-2222-2222-2222-222222222222@203.0.113.2:443?security=reality&pbk=PBK2&sid=2222&sni=dl.google.com#🇸🇪%20Швеция\n"
        )
        b64_sub = base64.b64encode(v1.encode("utf-8")).decode("ascii")
        parsed1, errs1 = parse_subscription_content(b64_sub)
        self.assertEqual(len(errs1), 0)
        self.assertEqual(len(parsed1), 2)

        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            sub = store.add_subscription("TestGist", "https://gist.githubusercontent.com/user/abc/raw/config.txt")
            store.merge_subscription_profiles(sub["id"], parsed1)

            # Customize port & disable Sweden
            profs = store.get_profiles()
            usa = next(p for p in profs if p["match_key"] == "usa")
            swe = next(p for p in profs if p["match_key"] == "sweden")
            store.update_profile(usa["id"], port=19001, enabled=True)
            store.update_profile(swe["id"], port=19002, enabled=False)

            # Rotate IP on both servers in subscription feed!
            v2 = (
                "vless://11111111-1111-1111-1111-111111111111@198.51.100.99:443?security=reality&pbk=PBK1&sid=1111&sni=dl.google.com#🇺🇸%20USA\n"
                "vless://22222222-2222-2222-2222-222222222222@198.51.100.88:443?security=reality&pbk=PBK2&sid=2222&sni=dl.google.com#🇸🇪%20Швеция\n"
            )
            parsed2, _ = parse_subscription_content(v2)
            changed, count = store.merge_subscription_profiles(sub["id"], parsed2)
            self.assertTrue(changed)
            self.assertEqual(count, 2)

            after = store.get_profiles()
            usa_after = next(p for p in after if p["match_key"] == "usa")
            swe_after = next(p for p in after if p["match_key"] == "sweden")
            self.assertEqual(usa_after["server"], "198.51.100.99")
            self.assertEqual(usa_after["port"], 19001)
            self.assertTrue(usa_after["enabled"])
            self.assertEqual(swe_after["server"], "198.51.100.88")
            self.assertEqual(swe_after["port"], 19002)
            self.assertFalse(swe_after["enabled"])

    def test_duplicate_port_rejected_and_ports_map_url(self) -> None:
        p1 = parse_proxy_link("vless://11111111-1111-1111-1111-111111111111@203.0.113.1:443?security=reality&pbk=P1&sni=dl.google.com#USA")
        p2 = parse_proxy_link("vless://22222222-2222-2222-2222-222222222222@203.0.113.2:443?security=reality&pbk=P2&sni=dl.google.com#SE")
        p1.update(port=10801, enabled=True)
        p2.update(port=10801, enabled=True)
        with self.assertRaises(ValueError):
            build_singbox_config([p1, p2])

        self.assertEqual(
            derive_ports_map_url("https://gist.githubusercontent.com/alice/12345/raw/config.txt"),
            "https://gist.githubusercontent.com/alice/12345/raw/ports-map.json",
        )

    def test_build_xray_and_singbox_configs(self) -> None:
        p1 = parse_proxy_link("vless://11111111-1111-1111-1111-111111111111@203.0.113.1:443?security=reality&pbk=P1&sid=aa11&sni=dl.google.com&flow=xtls-rprx-vision#USA")
        p1.update(port=10801, enabled=True)
        sb = build_singbox_config([p1])
        xr = build_xray_config([p1], fp_override="ios")
        self.assertEqual(sb["inbounds"][0]["listen_port"], 10801)
        self.assertEqual(sb["route"]["final"], "direct")
        self.assertEqual(xr["inbounds"][0]["protocol"], "mixed")
        self.assertEqual(xr["inbounds"][0]["port"], 10801)
        self.assertEqual(xr["outbounds"][0]["streamSettings"]["realitySettings"]["fingerprint"], "ios")

    def test_measure_tcp_ping_loopback(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        port = srv.getsockname()[1]
        try:
            ms = measure_tcp_ping("127.0.0.1", port, attempts=2, timeout=2.0)
            self.assertIsNotNone(ms)
            self.assertGreaterEqual(ms, 1)
            self.assertLess(ms, 500)
        finally:
            srv.close()

    def test_reorder_profiles_and_preserve_order_after_subscription_sync(self) -> None:
        feed1 = (
            "vless://11111111-1111-1111-1111-111111111111@203.0.113.1:443?security=reality&pbk=PBK1&sid=1111&sni=dl.google.com#🇺🇸%20USA\n"
            "vless://22222222-2222-2222-2222-222222222222@203.0.113.2:443?security=reality&pbk=PBK2&sid=2222&sni=dl.google.com#🇸🇪%20Швеция\n"
            "vless://33333333-3333-3333-3333-333333333333@203.0.113.3:443?security=reality&pbk=PBK3&sid=3333&sni=dl.google.com#🇹🇼%20Тайвань\n"
        )
        parsed1, _ = parse_subscription_content(feed1)
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            sub = store.add_subscription("Sub", "https://gist.githubusercontent.com/u/1/raw/config.txt")
            store.merge_subscription_profiles(sub["id"], parsed1)

            profs = store.get_profiles()
            # Adding/syncing a subscription must populate Profiles ONLY and never auto-create Port sockets
            self.assertEqual(store.get_ports(), [])
            id_by_key = {p["match_key"]: p["id"] for p in profs}
            # Custom drag-and-drop order: taiwan -> usa -> sweden
            custom_ids = [id_by_key["taiwan"], id_by_key["usa"], id_by_key["sweden"]]
            store.reorder_profiles(custom_ids)
            self.assertEqual([p["match_key"] for p in store.get_profiles()], ["taiwan", "usa", "sweden"])

            # Re-sync subscription with rotated IP & new 4th country -> existing 3 keep exact order!
            feed2 = (
                "vless://11111111-1111-1111-1111-111111111111@198.51.100.10:443?security=reality&pbk=PBK1&sid=1111&sni=dl.google.com#🇺🇸%20USA\n"
                "vless://22222222-2222-2222-2222-222222222222@198.51.100.20:443?security=reality&pbk=PBK2&sid=2222&sni=dl.google.com#🇸🇪%20Швеция\n"
                "vless://33333333-3333-3333-3333-333333333333@198.51.100.30:443?security=reality&pbk=PBK3&sid=3333&sni=dl.google.com#🇹🇼%20Тайвань\n"
                "vless://44444444-4444-4444-4444-444444444444@198.51.100.40:443?security=reality&pbk=PBK4&sid=4444&sni=dl.google.com#🇫🇮%20Finland\n"
            )
            parsed2, _ = parse_subscription_content(feed2)
            store.merge_subscription_profiles(sub["id"], parsed2)
            self.assertEqual(
                [p["match_key"] for p in store.get_profiles()],
                ["taiwan", "usa", "sweden", "finland"],
            )

    def test_ports_map_order_sync_and_xray_info_sniffing(self) -> None:
        feed = (
            "vless://11111111-1111-1111-1111-111111111111@203.0.113.1:443?security=reality&pbk=PBK1&sid=1111&sni=dl.google.com#🇺🇸%20USA\n"
            "vless://22222222-2222-2222-2222-222222222222@203.0.113.2:443?security=reality&pbk=PBK2&sid=2222&sni=dl.google.com#🇸🇪%20Швеция\n"
            "vless://33333333-3333-3333-3333-333333333333@203.0.113.3:443?security=reality&pbk=PBK3&sid=3333&sni=dl.google.com#🇹🇼%20Тайвань\n"
        )
        parsed, _ = parse_subscription_content(feed)
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            # Add a manual profile too — must never be lost!
            manual = parse_proxy_link(
                "vless://99999999-9999-9999-9999-999999999999@203.0.113.9:443?security=reality&pbk=PBK9&sid=9999&sni=dl.google.com#🇩🇪%20Germany"
            )
            store.add_manual_profiles([manual], auto_assign=False, create_slots=False)
            self.assertEqual(store.get_ports(), [])
            sub = store.add_subscription("Sub", "https://gist.githubusercontent.com/u/1/raw/config.txt")
            store.merge_subscription_profiles(
                sub["id"],
                parsed,
                ports_map={
                    "ports": {"sweden": 10802, "usa": 20841, "taiwan": 10803},
                    "order": ["sweden", "usa", "taiwan"],
                },
            )
            profs = store.get_profiles()
            self.assertEqual(store.get_ports(), [])
            self.assertEqual([p["match_key"] for p in profs], ["sweden", "usa", "taiwan", "germany"])
            self.assertEqual(next(p for p in profs if p["match_key"] == "usa")["port"], 20841)

            xr = build_xray_config(profs, fp_override="ios")
            self.assertEqual(xr["log"]["loglevel"], "info")
            self.assertNotIn("access", xr["log"])
            for ib in xr["inbounds"]:
                self.assertEqual(ib["protocol"], "mixed")
                self.assertTrue(ib["sniffing"]["enabled"])
                self.assertIn("tls", ib["sniffing"]["destOverride"])

    def test_auto_migration_shared_profile_two_ports_and_reorder(self) -> None:
        dummy_pbk1 = base64.urlsafe_b64encode(b"\x11" * 32).decode().rstrip("=")
        dummy_pbk2 = base64.urlsafe_b64encode(b"\x22" * 32).decode().rstrip("=")
        # 1. Legacy state.json WITHOUT "ports" key must auto-migrate cleanly
        legacy_state = {
            "profiles": [
                {
                    "id": "p_se",
                    "name": "🇸🇪 Швеция",
                    "protocol": "vless",
                    "server": "203.0.113.2",
                    "server_port": 443,
                    "raw_link": f"vless://22222222-2222-2222-2222-222222222222@203.0.113.2:443?security=reality&pbk={dummy_pbk2}&sid=2222&sni=dl.google.com#🇸🇪%20Швеция",
                    "outbound": {},
                    "match_key": "sweden",
                    "credential_hash": "h_se",
                    "source_type": "subscription",
                    "source_id": "sub_1",
                    "port": 20840,
                    "enabled": True,
                    "last_check": None,
                },
                {
                    "id": "p_us",
                    "name": "🇺🇸 США",
                    "protocol": "vless",
                    "server": "203.0.113.1",
                    "server_port": 443,
                    "raw_link": f"vless://11111111-1111-1111-1111-111111111111@203.0.113.1:443?security=reality&pbk={dummy_pbk1}&sid=1111&sni=dl.google.com#🇺🇸%20США",
                    "outbound": {},
                    "match_key": "usa",
                    "credential_hash": "h_us",
                    "source_type": "subscription",
                    "source_id": "sub_1",
                    "port": 20841,
                    "enabled": True,
                    "last_check": None,
                },
            ],
            "subscriptions": [{"id": "sub_1", "name": "Gist", "url": "https://gist.githubusercontent.com/u/1/raw/config.txt"}],
            "settings": {},
        }
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "state.json"
            sp.write_text(json.dumps(legacy_state, ensure_ascii=False), encoding="utf-8")
            store = StateStore(sp)

            ports = store.get_ports()
            self.assertEqual([s["port"] for s in ports], [20840, 20841])
            self.assertEqual([s["label"] for s in ports], ["Швеция", "США"])
            self.assertEqual([s["profile_id"] for s in ports], ["p_se", "p_us"])

            # 2. Duplicate port among two enabled sockets must raise ValueError
            with self.assertRaises(ValueError):
                store.add_port(20840, label="Dup", profile_id="p_us", enabled=True)

            # 3. Switch 20840 -> p_us so BOTH 20840 and 20841 share the SAME profile_id!
            s20840 = ports[0]
            s20841 = ports[1]
            store.update_port(s20840["id"], profile_id="p_us")
            ports_now = store.get_ports()
            self.assertEqual([s["profile_id"] for s in ports_now], ["p_us", "p_us"])

            # Validate BOTH xray.exe run -test AND sing-box.exe check with shared profile!
            profs = store.get_profiles()
            eng = SingBoxManager()
            xr_cfg = build_xray_config_from_ports(ports_now, profs, fp_override="ios")
            xr_path = Path(td) / "xr_shared.json"
            xr_path.write_text(json.dumps(xr_cfg, indent=2), encoding="utf-8")
            xr_ok, xr_out = eng.check_config_file(xr_path, engine_kind="xray")
            self.assertTrue(xr_ok, f"xray -test failed: {xr_out}")

            sb_cfg = build_singbox_config_from_ports(ports_now, profs)
            sb_path = Path(td) / "sb_shared.json"
            sb_path.write_text(json.dumps(sb_cfg, indent=2), encoding="utf-8")
            sb_ok, sb_out = eng.check_config_file(sb_path, engine_kind="sing-box")
            self.assertTrue(sb_ok, f"sing-box check failed: {sb_out}")

            # 4. Reorder ports & verify socket binding survives Gist IP rotation!
            store.reorder_ports([s20841["id"], s20840["id"]])
            self.assertEqual([s["port"] for s in store.get_ports()], [20841, 20840])

            rotated_feed = (
                "vless://11111111-1111-1111-1111-111111111111@198.51.100.77:443?security=reality&pbk=PBK1&sid=1111&sni=dl.google.com#🇺🇸%20США\n"
                "vless://22222222-2222-2222-2222-222222222222@198.51.100.88:443?security=reality&pbk=PBK2&sid=2222&sni=dl.google.com#🇸🇪%20Швеция\n"
            )
            parsed_rot, _ = parse_subscription_content(rotated_feed)
            changed, _ = store.merge_subscription_profiles("sub_1", parsed_rot)
            self.assertTrue(changed)
            # Both sockets still point to p_us, and p_us now has the rotated IP!
            self.assertEqual([s["profile_id"] for s in store.get_ports()], ["p_us", "p_us"])
            us_prof = next(p for p in store.get_profiles() if p["id"] == "p_us")
            self.assertEqual(us_prof["server"], "198.51.100.77")


class UpdaterAndVersionTests(unittest.TestCase):
    def test_brand_constants_and_semver_comparison(self) -> None:
        self.assertEqual(APP_NAME, "NodeFlowPC")
        self.assertEqual(APP_TITLE, "NodeFlowPC — Proxy Client")
        self.assertEqual(APP_VERSION, "2.1.0")
        self.assertEqual(DEFAULT_UPDATE_REPO, "gryuser/nodeflowpc")

        self.assertEqual(parse_semver("v1.2.3"), (1, 2, 3))
        self.assertEqual(parse_semver("1.10.0-beta.1"), (1, 10, 0))
        self.assertTrue(is_newer_version("v1.0.1", "1.0.0"))
        self.assertTrue(is_newer_version("1.10.0", "1.2.0"))
        self.assertTrue(is_newer_version("2.0", "1.9.9"))
        self.assertFalse(is_newer_version("v1.0.0", "1.0.0"))
        self.assertFalse(is_newer_version("0.9.9", "1.0.0"))

    def test_github_release_parsing_and_404_not_published(self) -> None:
        payload = {
            "tag_name": "v1.2.0",
            "name": "NodeFlowPC v1.2.0",
            "body": "- Новые фичи\n- Исправлен баг",
            "html_url": "https://github.com/gryuser/nodeflowpc/releases/tag/v1.2.0",
            "assets": [
                {
                    "name": "source-extra.zip",
                    "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.2.0/source-extra.zip",
                    "size": 12000,
                },
                {
                    "name": "NodeFlowPC-1.2.0-win64.zip",
                    "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.2.0/NodeFlowPC-1.2.0-win64.zip",
                    "size": 31457280,
                },
                {
                    "name": "NodeFlowPC-1.2.0-macos-arm64.zip",
                    "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.2.0/NodeFlowPC-1.2.0-macos-arm64.zip",
                    "size": 31457280,
                },
                {
                    "name": "NodeFlowPC-1.2.0-macos-x64.zip",
                    "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.2.0/NodeFlowPC-1.2.0-macos-x64.zip",
                    "size": 31457280,
                },
            ],
        }
        picked_win = select_release_asset(payload["assets"], platform_name="win32", arch="AMD64")
        self.assertIsNotNone(picked_win)
        self.assertEqual(picked_win["name"], "NodeFlowPC-1.2.0-win64.zip")

        picked_cur = select_release_asset(payload["assets"])
        self.assertIsNotNone(picked_cur)
        self.assertIn("NodeFlowPC-1.2.0-", picked_cur["name"])

        parsed = parse_github_release_payload(payload, repo="gryuser/nodeflowpc", current_version="1.0.0")
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["status"], "update_available")
        self.assertEqual(parsed["latest_version"], "1.2.0")
        self.assertEqual(parsed["asset_size"], 31457280)
        self.assertIn("Новые фичи", parsed["changelog"])

        same = parse_github_release_payload(payload, repo="gryuser/nodeflowpc", current_version="1.2.0")
        self.assertEqual(same["status"], "up_to_date")

        with mock.patch("app.updater._open_url_with_fallback", return_value=(404, b'{"message":"Not Found"}')):
            res_404 = check_github_release("gryuser/nodeflowpc", current_version="1.0.0")
        self.assertTrue(res_404["ok"])
        self.assertEqual(res_404["status"], "not_published")

    def test_safe_extract_zip_blocks_zip_slip_and_allows_clean_zip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            evil_zip = root / "evil.zip"
            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../escape.txt", "pwned")
            with self.assertRaises(ValueError):
                safe_extract_zip(evil_zip, root / "out_evil")
            self.assertFalse((root / "escape.txt").exists())

            good_zip = root / "good.zip"
            with zipfile.ZipFile(good_zip, "w") as zf:
                zf.writestr("NodeFlowPC/NodeFlowPC.exe", b"MZ")
                zf.writestr("NodeFlowPC/ui/index.html", "<html>NodeFlowPC</html>")
            safe_extract_zip(good_zip, root / "out_good")
            self.assertTrue((root / "out_good" / "NodeFlowPC" / "NodeFlowPC.exe").is_file())

    def test_settings_languages_themes_and_empty_socket_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")

            # Verify all 5 languages and invalid fallback
            self.assertEqual(store.get_settings()["language"], "ru")
            for lang in ("en", "ru", "zh-CN", "zh-TW", "fa"):
                pub = store.update_settings({"language": lang})
                self.assertEqual(pub["language"], lang)
            pub_bad = store.update_settings({"language": "xx-INVALID"})
            self.assertEqual(pub_bad["language"], "fa")

            # Verify all 4 themes and invalid fallback
            for theme in ("neon", "light", "dark", "system"):
                pub = store.update_settings({"theme": theme})
                self.assertEqual(pub["theme"], theme)
            pub_bad_t = store.update_settings({"theme": "rainbow"})
            self.assertEqual(pub_bad_t["theme"], "system")

            # Create an empty port socket (profile_id=None) -> allowed, enabled=False
            empty_slot = store.add_port(21000, label="Empty Slot", profile_id=None, enabled=True)
            self.assertEqual(empty_slot["port"], 21000)
            self.assertIsNone(empty_slot["profile_id"])
            self.assertFalse(empty_slot["enabled"])

            # Add a server profile, bind to socket, then clear back to Empty (profile_id=None)
            p = parse_proxy_link(
                "vless://11111111-1111-1111-1111-111111111111@203.0.113.1:443?security=reality&pbk=PBK1&sid=1111&sni=dl.google.com#🇺🇸%20USA"
            )
            added = store.add_manual_profiles([p], auto_assign=False, create_slots=False)
            pid = added[0]["id"]
            bound = store.update_port(empty_slot["id"], profile_id=pid, enabled=True)
            self.assertEqual(bound["profile_id"], pid)
            self.assertTrue(bound["enabled"])
            store.set_port_check(empty_slot["id"], {"ok": True, "ip": "203.0.113.1", "ping_ms": 42})

            cleared = store.update_port(empty_slot["id"], profile_id=None)
            self.assertIsNone(cleared["profile_id"])
            self.assertFalse(cleared["enabled"])
            self.assertIsNone(cleared["last_check"])

    @unittest.skipUnless(sys.platform == "win32", "Windows-only PowerShell self-updater test")
    def test_silent_ps1_updater_kills_stuck_pid_and_preserves_state_json(self) -> None:
        # Use Cyrillic directory name to prove UTF-8 BOM handles paths like "Дашборд впн"
        with tempfile.TemporaryDirectory(prefix="nfpc_тест_") as td:
            root = Path(td)
            app_dir = root / "Папка Клиента"
            runtime_dir = app_dir / "runtime"
            data_dir = app_dir / "data"
            stage_root = runtime_dir / "update_stage"
            stage_src = stage_root / "NodeFlowPC"
            zip_path = runtime_dir / "update_pkg.zip"
            ps1_path = runtime_dir / "apply_update.ps1"
            log_path = runtime_dir / "update.log"

            data_dir.mkdir(parents=True)
            runtime_dir.mkdir(parents=True)
            (stage_src / "_internal" / "ui").mkdir(parents=True)
            (stage_src / "data").mkdir(parents=True)

            # User's sacred state.json vs decoy inside update archive
            sentinel_state = json.dumps({"ports": [{"port": 20846, "label": "Sweden"}], "keep": True})
            (data_dir / "state.json").write_text(sentinel_state, encoding="utf-8")
            (app_dir / "NodeFlowPC.exe").write_bytes(b"OLD_EXE_1_0_0")
            zip_path.write_bytes(b"FAKE_ZIP_BYTES")

            (stage_src / "NodeFlowPC.exe").write_bytes(b"NEW_EXE_1_0_2")
            (stage_src / "_internal" / "ui" / "index.html").write_text("<html>v1.0.5</html>", encoding="utf-8")
            (stage_src / "data" / "state.json").write_text('{"corrupted": true}', encoding="utf-8")

            # Spawn a dummy stuck child process simulating a hanging old NodeFlowPC.exe
            stuck = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            try:
                write_apply_update_script(
                    ps1_path,
                    old_pid=stuck.pid,
                    src_dir=stage_src,
                    app_dir=app_dir,
                    zip_path=zip_path,
                    stage_dir=stage_root,
                    log_path=log_path,
                    wait_iterations=2,  # 1s timeout in test so it exercises force-kill path quickly
                    launch_exe=False,
                )
                updater_proc = launch_apply_update_script(ps1_path)
                rc = updater_proc.wait(timeout=20)
                self.assertEqual(rc, 0)

                # 1. Stuck old PID must be terminated
                stuck_rc = stuck.wait(timeout=5)
                self.assertIsNotNone(stuck_rc)

                # 2. New files copied cleanly
                self.assertEqual((app_dir / "NodeFlowPC.exe").read_bytes(), b"NEW_EXE_1_0_2")
                self.assertEqual(
                    (app_dir / "_internal" / "ui" / "index.html").read_text(encoding="utf-8"),
                    "<html>v1.0.5</html>",
                )

                # 3. User's data/state.json strictly untouched
                self.assertEqual((data_dir / "state.json").read_text(encoding="utf-8"), sentinel_state)

                # 4. Temp artifacts cleaned & update.log recorded SUCCESS
                self.assertFalse(zip_path.exists())
                self.assertFalse(stage_root.exists())
                self.assertFalse(ps1_path.exists())
                log_txt = log_path.read_text(encoding="utf-8")
                self.assertIn("SUCCESS: Update applied cleanly.", log_txt)
            finally:
                if stuck.poll() is None:
                    stuck.kill()

    def test_cross_platform_asset_selection_and_macos_autostart_plist(self) -> None:
        assets = [
            {
                "name": "NodeFlowPC-v1.1.0-win64.zip",
                "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.1.0/NodeFlowPC-v1.1.0-win64.zip",
                "size": 30_000_000,
            },
            {
                "name": "NodeFlowPC-v1.1.0-macos-arm64.dmg",
                "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.1.0/NodeFlowPC-v1.1.0-macos-arm64.dmg",
                "size": 32_000_000,
            },
            {
                "name": "NodeFlowPC-v1.1.0-macos-arm64.zip",
                "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.1.0/NodeFlowPC-v1.1.0-macos-arm64.zip",
                "size": 31_000_000,
            },
            {
                "name": "NodeFlowPC-v1.1.0-macos-x64.dmg",
                "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.1.0/NodeFlowPC-v1.1.0-macos-x64.dmg",
                "size": 33_000_000,
            },
            {
                "name": "NodeFlowPC-v1.1.0-macos-x64.zip",
                "browser_download_url": "https://github.com/gryuser/nodeflowpc/releases/download/v1.1.0/NodeFlowPC-v1.1.0-macos-x64.zip",
                "size": 32_500_000,
            },
        ]

        win_pick = select_release_asset(assets, platform_name="win32", arch="AMD64")
        self.assertIsNotNone(win_pick)
        self.assertEqual(win_pick["name"], "NodeFlowPC-v1.1.0-win64.zip")

        mac_arm_pick = select_release_asset(assets, platform_name="darwin", arch="arm64")
        self.assertIsNotNone(mac_arm_pick)
        self.assertEqual(mac_arm_pick["name"], "NodeFlowPC-v1.1.0-macos-arm64.zip")

        mac_x64_pick = select_release_asset(assets, platform_name="darwin", arch="x86_64")
        self.assertIsNotNone(mac_x64_pick)
        self.assertEqual(mac_x64_pick["name"], "NodeFlowPC-v1.1.0-macos-x64.zip")

        # Fallback to .dmg if only .dmg assets exist on macOS
        dmg_only = [a for a in assets if a["name"].endswith(".dmg")]
        mac_dmg_pick = select_release_asset(dmg_only, platform_name="darwin", arch="arm64")
        self.assertIsNotNone(mac_dmg_pick)
        self.assertEqual(mac_dmg_pick["name"], "NodeFlowPC-v1.1.0-macos-arm64.dmg")

        self.assertTrue(get_app_platform().startswith("Python + Vue 3"))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plist_path = root / "LaunchAgents" / "com.nodeflowpc.app.plist"
            self.assertFalse(get_macos_autostart(plist_path))
            self.assertTrue(set_macos_autostart(True, plist_path))
            self.assertTrue(get_macos_autostart(plist_path))
            self.assertIn(b"com.nodeflowpc.app", plist_path.read_bytes())
            self.assertTrue(set_macos_autostart(False, plist_path))
            self.assertFalse(get_macos_autostart(plist_path))

            sh_path = write_macos_apply_update_script(
                root / "apply_update.sh",
                old_pid=999999,
                src_app=root / "stage" / "NodeFlowPC.app",
                dst_app=root / "Applications" / "NodeFlowPC.app",
                zip_path=root / "update.zip",
                stage_dir=root / "stage",
                log_path=root / "update.log",
                launch_app=False,
            )
            sh_txt = sh_path.read_text(encoding="utf-8")
            self.assertIn("ditto", sh_txt)
            self.assertIn("com.apple.quarantine", sh_txt)

        ctx = get_ssl_context()
        self.assertIsNotNone(ctx)
        self.assertIsNotNone(build_http_opener())
        self.assertIsNotNone(build_http_opener(10801))

    def test_auto_check_updates_default_migration_and_silent_error_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "state.json"

            # Fresh StateStore has auto_check_updates=True by default and hides internal migration flag
            fresh = StateStore(state_path)
            pub_fresh = fresh.get_public_settings()
            self.assertTrue(pub_fresh["auto_check_updates"])
            self.assertNotIn("auto_check_updates_migrated", pub_fresh)

            # Legacy state.json without auto_check_updates_migrated migrates auto_check_updates -> True once
            legacy_path = Path(td) / "legacy_state.json"
            legacy_path.write_text(
                json.dumps(
                    {
                        "ports": [],
                        "profiles": [],
                        "subscriptions": [],
                        "settings": {"auto_check_updates": False},
                    }
                ),
                encoding="utf-8",
            )
            migrated_store = StateStore(legacy_path)
            pub_mig = migrated_store.get_public_settings()
            self.assertTrue(pub_mig["auto_check_updates"])
            self.assertNotIn("auto_check_updates_migrated", pub_mig)

            # Explicit user opt-out after migration is preserved across reloads
            migrated_store.update_settings({"auto_check_updates": False})
            reloaded_store = StateStore(legacy_path)
            self.assertFalse(reloaded_store.get_settings()["auto_check_updates"])

            # Silent background error does not erase already-detected update_available info
            fake_engine = mock.MagicMock()
            fake_engine.status.return_value = {"running": False}
            ctrl = PortRouterController(fresh, fake_engine)

            avail_payload = {
                "ok": True,
                "status": "update_available",
                "latest_version": "1.2.0",
                "download_url": "https://example.invalid/update.zip",
            }
            err_payload = {
                "ok": False,
                "status": "error",
                "message": "Network timeout",
            }

            with mock.patch("app.monitor.check_github_release", return_value=avail_payload):
                res1 = ctrl.check_updates(silent=True)
            self.assertEqual(res1["status"], "update_available")
            self.assertEqual(ctrl.get_update_info()["latest_version"], "1.2.0")

            with mock.patch("app.monitor.check_github_release", return_value=err_payload):
                res2 = ctrl.check_updates(silent=True)
            self.assertEqual(res2["status"], "update_available")
            self.assertEqual(ctrl.get_update_info()["status"], "update_available")
            self.assertEqual(ctrl.get_update_info()["latest_version"], "1.2.0")

    def test_http_307_cookie_redirect_and_hwid_headers(self) -> None:
        captured_headers: list[dict[str, str]] = []
        sample_vless = (
            "vless://11111111-1111-1111-1111-111111111111@203.0.113.55:443"
            "?type=tcp&security=reality&pbk=PBK_COOKIE&sid=abcd&sni=example.com#🇩🇪%20Germany"
        )

        class CookieGateHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                pass

            def do_GET(self) -> None:
                captured_headers.append({k.lower(): v for k, v in self.headers.items()})
                cookie = self.headers.get("Cookie", "")
                if "gate=passed" not in cookie:
                    self.send_response(307)
                    self.send_header("Set-Cookie", "gate=passed; Path=/")
                    self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}{self.path}")
                    self.end_headers()
                    return
                body = sample_vless.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = HTTPServer(("127.0.0.1", 0), CookieGateHandler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            url = f"http://127.0.0.1:{srv.server_port}/sub"
            hwid = "0123456789abcdef0123456789abcdef"
            text = fetch_url_text(url, timeout=5, hwid=hwid)
            self.assertIn("203.0.113.55", text)
            self.assertEqual(len(captured_headers), 2)
            self.assertEqual(captured_headers[0].get("x-hwid"), hwid)
            self.assertTrue(captured_headers[0].get("x-device-os"))
            self.assertIn("gate=passed", captured_headers[1].get("cookie", ""))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_hwid_persistence_ua_fallback_happ_json_and_xhttp_transport(self) -> None:
        # 1. Persistent device_hwid generated once and preserved across reloads
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "state.json"
            st1 = StateStore(sp)
            hwid1 = st1.get_settings()["device_hwid"]
            self.assertEqual(len(hwid1), 32)
            st1.save()
            st2 = StateStore(sp)
            self.assertEqual(st2.get_settings()["device_hwid"], hwid1)

        # 2. VLESS xhttp URI compiles into Xray xhttpSettings
        xhttp_link = (
            "vless://22222222-2222-2222-2222-222222222222@198.51.100.20:443"
            "?type=xhttp&security=tls&sni=cdn.example.com&host=cdn.example.com"
            "&path=%2Fsplit&mode=auto&extra=%7B%22scMaxEachPostBytes%22%3A1000000%7D#🇳🇱%20NL%20XHTTP"
        )
        p_xh = parse_proxy_link(xhttp_link)
        p_xh["port"] = 10910
        p_xh["enabled"] = True
        xcfg = build_xray_config([p_xh])
        stream = xcfg["outbounds"][0]["streamSettings"]
        self.assertEqual(stream["network"], "xhttp")
        self.assertEqual(stream["xhttpSettings"]["path"], "/split")
        self.assertEqual(stream["xhttpSettings"]["host"], "cdn.example.com")
        self.assertEqual(stream["xhttpSettings"]["mode"], "auto")
        self.assertEqual(stream["xhttpSettings"]["extra"]["scMaxEachPostBytes"], 1000000)

        # 3. Fallback from HiddifyNext placeholder stubs (0.0.0.0:1) to Happ Xray JSON array
        stub_payload = (
            "vless://00000000-0000-0000-0000-000000000000@0.0.0.0:1?type=tcp#👿%20Приложение%20не%20поддерживается\n"
            "vless://00000000-0000-0000-0000-000000000000@0.0.0.0:1?type=tcp#Список%20клиентов%20в%20боте:\n"
        )
        happ_json_payload = json.dumps(
            [
                {
                    "remarks": "🇫🇮 Finland Happ",
                    "outbounds": [
                        {
                            "tag": "proxy",
                            "protocol": "vless",
                            "settings": {
                                "vnext": [
                                    {
                                        "address": "198.51.100.88",
                                        "port": 443,
                                        "users": [
                                            {
                                                "id": "33333333-3333-3333-3333-333333333333",
                                                "encryption": "none",
                                                "flow": "xtls-rprx-vision",
                                            }
                                        ],
                                    }
                                ]
                            },
                            "streamSettings": {
                                "network": "tcp",
                                "security": "reality",
                                "realitySettings": {
                                    "serverName": "yahoo.com",
                                    "fingerprint": "chrome",
                                    "publicKey": "HAPP_PBK_KEY",
                                    "shortId": "99aa",
                                },
                            },
                        },
                        {"tag": "direct", "protocol": "freedom"},
                    ],
                }
            ]
        )

        seen_uas: list[str] = []

        def fake_fetch(url: str, timeout: int = 12, proxy_ports=None, *, hwid=None, user_agent=None) -> str:
            seen_uas.append(str(user_agent))
            if "Happ/" in str(user_agent):
                return happ_json_payload
            return stub_payload

        with mock.patch("app.parsers.fetch_url_text", side_effect=fake_fetch):
            parsed, errs = fetch_and_parse_subscription(
                "https://sub.example.invalid/token",
                hwid="fedcba9876543210fedcba9876543210",
            )
        self.assertEqual(len(errs), 0)
        self.assertEqual(len(parsed), 1)
        self.assertFalse(is_placeholder_profiles(parsed))
        self.assertEqual(parsed[0]["name"], "🇫🇮 Finland Happ")
        self.assertEqual(parsed[0]["server"], "198.51.100.88")
        self.assertEqual(parsed[0]["match_key"], "finland")
        self.assertEqual(len(seen_uas), 2)
        self.assertTrue(seen_uas[0].startswith("HiddifyNext/"))
        self.assertTrue(seen_uas[1].startswith("Happ/"))

        # Happ JSON profile must compile cleanly into Xray config
        parsed[0]["port"] = 10911
        parsed[0]["enabled"] = True
        happ_xcfg = build_xray_config([parsed[0]])
        self.assertEqual(happ_xcfg["outbounds"][0]["streamSettings"]["security"], "reality")
        self.assertEqual(happ_xcfg["outbounds"][0]["streamSettings"]["realitySettings"]["publicKey"], "HAPP_PBK_KEY")

        # 4. If all User-Agents return only 0.0.0.0:1 stubs, sync_subscriptions reports clear error
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            sub = store.add_subscription("BotSub", "https://sub.example.invalid/only-stubs")
            fake_engine = mock.MagicMock()
            fake_engine.status.return_value = {"running": False}
            fake_engine.is_running.return_value = False
            ctrl = PortRouterController(store, fake_engine)

            with mock.patch("app.parsers.fetch_url_text", return_value=stub_payload):
                sync_res = ctrl.sync_subscriptions(sub["id"])
            self.assertFalse(sync_res["results"][0]["ok"])
            self.assertIn("Приложение не поддерживается", sync_res["results"][0]["error"])
            self.assertEqual(len(store.get_profiles()), 0)

        hdrs = build_subscription_headers(hwid="abcd1234", user_agent="Happ/3.3.0/windows")
        self.assertEqual(hdrs["User-Agent"], "Happ/3.3.0/windows")
        self.assertEqual(hdrs["x-hwid"], "abcd1234")

    def test_allow_lan_per_port_and_global_and_settings_validation(self) -> None:
        link = (
            "vless://11111111-2222-3333-4444-555555555555@203.0.113.10:443"
            "?security=reality&type=tcp&flow=xtls-rprx-vision"
            "&sni=dl.google.com&fp=chrome&pbk=TEST_PBK&sid=aabbccdd#🇸🇪%20Sweden"
        )
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            self.assertFalse(store.get_settings()["allow_lan"])

            profs = store.add_manual_profiles([parse_proxy_link(link)], auto_assign=False, create_slots=False)
            pid = profs[0]["id"]

            s_local = store.add_port(20846, label="Local", profile_id=pid, enabled=True, allow_lan=False)
            s_lan = store.add_port(10879, label="LAN", profile_id=pid, enabled=True, allow_lan=True)
            self.assertFalse(s_local["allow_lan"])
            self.assertTrue(s_lan["allow_lan"])

            # Per-port Allow LAN: only 10879 binds 0.0.0.0; 20846 stays 127.0.0.1
            xcfg = build_xray_config_from_ports(store.get_ports(), store.get_profiles(), allow_lan=False)
            x_listen = {ib["port"]: ib["listen"] for ib in xcfg["inbounds"]}
            self.assertEqual(x_listen[20846], "127.0.0.1")
            self.assertEqual(x_listen[10879], "0.0.0.0")

            sbcfg = build_singbox_config_from_ports(store.get_ports(), store.get_profiles(), allow_lan=False)
            sb_listen = {ib["listen_port"]: ib["listen"] for ib in sbcfg["inbounds"]}
            self.assertEqual(sb_listen[20846], "127.0.0.1")
            self.assertEqual(sb_listen[10879], "0.0.0.0")

            # Global Allow LAN: all enabled ports bind 0.0.0.0
            pub = store.update_settings({"allow_lan": True})
            self.assertTrue(pub["allow_lan"])
            xcfg_all = build_xray_config_from_ports(store.get_ports(), store.get_profiles(), allow_lan=True)
            self.assertTrue(all(ib["listen"] == "0.0.0.0" for ib in xcfg_all["inbounds"]))

            # Toggle per-port allow_lan off
            updated = store.update_port(s_lan["id"], allow_lan=False)
            self.assertFalse(updated["allow_lan"])

            # Snapshot exposes allow_lan on ports & lan_ip key in app_info
            snap = store.get_public_snapshot({"running": False}, [])
            self.assertIn("lan_ip", snap["app_info"])
            self.assertIn("allow_lan", snap["ports"][0])

            # Invalid empty numeric settings raise friendly ValueError
            with self.assertRaises(ValueError):
                store.update_settings({"base_port": ""})
            with self.assertRaises(ValueError):
                store.update_settings({"sync_interval_min": "abc"})

    def test_socks_and_http_proxy_link_parsing(self) -> None:
        # 1. Plain socks:// without auth + Cyrillic remark
        p1 = parse_proxy_link("socks://192.168.1.50:10879#%D0%94%D0%BE%D0%BC%D0%B0%D1%88%D0%BD%D0%B8%D0%B9%20%D0%9F%D0%9A")
        self.assertEqual(p1["protocol"], "socks")
        self.assertEqual(p1["name"], "Домашний ПК")
        self.assertEqual(p1["server"], "192.168.1.50")
        self.assertEqual(p1["server_port"], 10879)
        self.assertEqual(p1["outbound"]["type"], "socks")
        self.assertEqual(p1["outbound"]["version"], "5")
        self.assertNotIn("username", p1["outbound"])

        # 2. socks5:// with URL-encoded special chars in user:pass
        p2 = parse_proxy_link("socks5://u%401:p%3A%2F%3F%23@192.168.1.50:10879#Mac%20Link")
        self.assertEqual(p2["protocol"], "socks")
        self.assertEqual(p2["name"], "Mac Link")
        self.assertEqual(p2["outbound"]["username"], "u@1")
        self.assertEqual(p2["outbound"]["password"], "p:/?#")

        # 3. Shadowrocket/v2rayN Base64 userinfo socks://base64(user:pass)@host:port#Remark
        b64_up = base64.urlsafe_b64encode(b"nf_user:S3cr3t@Pass!").decode().rstrip("=")
        p3 = parse_proxy_link(f"socks://{b64_up}@proxy.local:10880#%D0%9C%D0%B0%D0%BA%D0%B1%D1%83%D0%BA")
        self.assertEqual(p3["name"], "Макбук")
        self.assertEqual(p3["server"], "proxy.local")
        self.assertEqual(p3["server_port"], 10880)
        self.assertEqual(p3["outbound"]["username"], "nf_user")
        self.assertEqual(p3["outbound"]["password"], "S3cr3t@Pass!")

        # 4. Full-base64 socks://base64(user:pass@host:port)#Remark
        b64_full = base64.b64encode(b"admin:pass123@10.0.0.5:1080").decode()
        p4 = parse_proxy_link(f"socks://{b64_full}#LAN%20Bridge")
        self.assertEqual(p4["server"], "10.0.0.5")
        self.assertEqual(p4["server_port"], 1080)
        self.assertEqual(p4["outbound"]["username"], "admin")
        self.assertEqual(p4["outbound"]["password"], "pass123")

        # 5. IPv6 socks5:// without auth
        p5 = parse_proxy_link("socks5://[2001:db8::1]:1080#IPv6%20Node")
        self.assertEqual(p5["server"], "2001:db8::1")
        self.assertEqual(p5["server_port"], 1080)

        # 6. http:// with and without auth, plus reject non-proxy web URL
        h1 = parse_proxy_link("http://192.168.1.50:10879#HTTP%20%D0%A8%D0%BB%D1%8E%D0%B7")
        self.assertEqual(h1["protocol"], "http")
        self.assertEqual(h1["name"], "HTTP Шлюз")
        self.assertNotIn("username", h1["outbound"])

        h2 = parse_proxy_link("http://alice:p%40ss%3A1@192.168.1.50:10879#AuthHTTP")
        self.assertEqual(h2["outbound"]["type"], "http")
        self.assertEqual(h2["outbound"]["username"], "alice")
        self.assertEqual(h2["outbound"]["password"], "p@ss:1")

        with self.assertRaises(ValueError):
            parse_proxy_link("http://example.com/about")

        # Subscription batch parsing accepts mixed socks5 + http links
        parsed_batch, errs = parse_subscription_content(
            "socks5://192.168.1.50:10879#WinPC\nhttp://user:pw@192.168.1.50:10880#WinHTTP\n"
        )
        self.assertEqual(len(errs), 0)
        self.assertEqual(len(parsed_batch), 2)

    def test_lan_auth_anti_ssrf_outbounds_and_internal_proxy_url(self) -> None:
        socks_noauth = parse_proxy_link("socks://192.168.1.50:10879#WinPC")
        socks_auth = parse_proxy_link("socks5://u1:p1@192.168.1.50:10880#WinPCAuth")
        http_auth = parse_proxy_link("http://huser:hpass@192.168.1.50:10881#WinHTTP")
        http_noauth = parse_proxy_link("http://192.168.1.50:10882#WinHTTPPlain")

        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            added = store.add_manual_profiles(
                [socks_noauth, socks_auth, http_auth, http_noauth],
                auto_assign=False,
                create_slots=False,
            )
            p_s0, p_s1, p_h1, p_h0 = [p["id"] for p in added]

            # 127.0.0.1 port WITH lan_auth fields filled: auth MUST NOT be emitted on localhost!
            slot_local = store.add_port(
                20846,
                label="LocalChrome",
                profile_id=p_s0,
                enabled=True,
                allow_lan=False,
                lan_auth_enabled=True,
                lan_user="ignored_user",
                lan_pass="ignored_pass",
            )
            # 0.0.0.0 port WITH auth enabled
            slot_lan_auth = store.add_port(
                10879,
                label="LANAuth",
                profile_id=p_s1,
                enabled=True,
                allow_lan=True,
                lan_auth_enabled=True,
                lan_user="mac@user",
                lan_pass="s3cr:et/1",
            )
            # 0.0.0.0 port WITHOUT auth
            slot_lan_open = store.add_port(
                10880,
                label="LANOpen",
                profile_id=p_h1,
                enabled=True,
                allow_lan=True,
                lan_auth_enabled=False,
            )
            # Local port with plain HTTP outbound
            store.add_port(20847, label="LocalHTTP", profile_id=p_h0, enabled=True, allow_lan=False)

            # Empty credentials on LAN port with auth enabled must fail validation
            with self.assertRaises(ValueError):
                store.add_port(10899, label="BadLAN", profile_id=p_s0, enabled=True, allow_lan=True, lan_auth_enabled=True)

            # Verify Xray config
            xcfg = build_xray_config_from_ports(store.get_ports(), store.get_profiles(), allow_lan=False)
            x_in_by_port = {ib["port"]: ib for ib in xcfg["inbounds"]}

            # 127.0.0.1 has NO auth/accounts even though lan_auth_enabled=True
            self.assertEqual(x_in_by_port[20846]["listen"], "127.0.0.1")
            self.assertNotIn("accounts", x_in_by_port[20846]["settings"])
            self.assertNotEqual(x_in_by_port[20846]["settings"].get("auth"), "password")

            # 0.0.0.0 with auth has auth=password and accounts
            self.assertEqual(x_in_by_port[10879]["listen"], "0.0.0.0")
            self.assertEqual(x_in_by_port[10879]["settings"]["auth"], "password")
            self.assertEqual(
                x_in_by_port[10879]["settings"]["accounts"],
                [{"user": "mac@user", "pass": "s3cr:et/1"}],
            )

            # 0.0.0.0 without auth has NO accounts
            self.assertEqual(x_in_by_port[10880]["listen"], "0.0.0.0")
            self.assertNotIn("accounts", x_in_by_port[10880]["settings"])

            # Anti-SSRF blackhole outbound + rules ABOVE main port routing rules
            x_out_by_tag = {ob["tag"]: ob for ob in xcfg["outbounds"]}
            self.assertIn("block", x_out_by_tag)
            self.assertEqual(x_out_by_tag["block"]["protocol"], "blackhole")
            rules = xcfg["routing"]["rules"]
            self.assertEqual(rules[0]["outboundTag"], "block")
            self.assertIn("127.0.0.0/8", rules[0]["ip"])
            self.assertIn("::1/128", rules[0]["ip"])
            self.assertEqual(set(rules[0]["inboundTag"]), {"in-10879", "in-10880"})
            self.assertEqual(rules[1]["outboundTag"], "block")
            self.assertIn("full:localhost", rules[1]["domain"])

            # Verify socks & http outbounds in Xray (with and without users)
            self.assertEqual(x_out_by_tag["out-20846"]["protocol"], "socks")
            self.assertNotIn("users", x_out_by_tag["out-20846"]["settings"]["servers"][0])
            self.assertEqual(x_out_by_tag["out-10879"]["protocol"], "socks")
            self.assertEqual(
                x_out_by_tag["out-10879"]["settings"]["servers"][0]["users"],
                [{"user": "u1", "pass": "p1"}],
            )
            self.assertEqual(x_out_by_tag["out-10880"]["protocol"], "http")
            self.assertEqual(
                x_out_by_tag["out-10880"]["settings"]["servers"][0]["users"],
                [{"user": "huser", "pass": "hpass"}],
            )
            self.assertEqual(x_out_by_tag["out-20847"]["protocol"], "http")
            self.assertNotIn("users", x_out_by_tag["out-20847"]["settings"]["servers"][0])

            # Verify sing-box config (users only on LAN auth inbound + anti-SSRF reject rules)
            sbcfg = build_singbox_config_from_ports(store.get_ports(), store.get_profiles(), allow_lan=False)
            sb_in_by_port = {ib["listen_port"]: ib for ib in sbcfg["inbounds"]}
            self.assertNotIn("users", sb_in_by_port[20846])
            self.assertEqual(
                sb_in_by_port[10879]["users"],
                [{"username": "mac@user", "password": "s3cr:et/1"}],
            )
            self.assertNotIn("users", sb_in_by_port[10880])
            sb_rules = sbcfg["route"]["rules"]
            self.assertEqual(sb_rules[1]["action"], "reject")
            self.assertIn("127.0.0.0/8", sb_rules[1]["ip_cidr"])
            self.assertIn("::1/128", sb_rules[1]["ip_cidr"])
            self.assertEqual(sb_rules[2]["action"], "reject")
            self.assertIn("localhost", sb_rules[2]["domain"])

            # Verify real core binaries accept the generated configs if present
            mgr = SingBoxManager()
            if mgr._xray_bin.exists():
                xp = Path(td) / "xray_lan_test.json"
                xp.write_text(json.dumps(xcfg, indent=2), encoding="utf-8")
                ok_x, out_x = mgr.check_config_file(xp, engine_kind="xray")
                self.assertTrue(ok_x, f"Xray config validation failed: {out_x}")
            if mgr._singbox_bin.exists():
                sp = Path(td) / "sb_lan_test.json"
                sp.write_text(json.dumps(sbcfg, indent=2), encoding="utf-8")
                ok_s, out_s = mgr.check_config_file(sp, engine_kind="sing-box")
                self.assertTrue(ok_s, f"sing-box config validation failed: {out_s}")

            # Verify internal monitoring proxy URL with URL-encoded credentials
            fake_engine = mock.MagicMock()
            fake_engine.status.return_value = {"running": True, "active_ports": [20846, 10879, 10880]}
            ctrl = PortRouterController(store, fake_engine)

            self.assertEqual(ctrl.get_proxy_url_for_port(20846), "http://127.0.0.1:20846")
            self.assertEqual(
                ctrl.get_proxy_url_for_port(10879),
                "http://mac%40user:s3cr%3Aet%2F1@127.0.0.1:10879",
            )
            self.assertEqual(ctrl.get_proxy_url_for_port(10880), "http://127.0.0.1:10880")
            self.assertEqual(
                format_local_proxy_url(10879, "mac@user", "s3cr:et/1"),
                "http://mac%40user:s3cr%3Aet%2F1@127.0.0.1:10879",
            )
            targets = ctrl.get_active_proxy_targets()
            self.assertEqual(targets[0], 20846)
            self.assertEqual(targets[1], (10879, "mac@user", "s3cr:et/1"))
            self.assertEqual(targets[2], 10880)
            self.assertIsNone(ctrl.get_slot_proxy_auth(slot_local, global_allow_lan=False))
            self.assertEqual(
                ctrl.get_slot_proxy_auth(slot_lan_auth, global_allow_lan=False),
                ("mac@user", "s3cr:et/1"),
            )
            self.assertIsNone(ctrl.get_slot_proxy_auth(slot_lan_open, global_allow_lan=False))

    def test_subscription_default_hostname_rename_and_slot_source_name(self) -> None:
        p1 = parse_proxy_link("socks5://192.168.1.50:10879#Sweden%20Node")
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            sub = store.add_subscription("", "https://www.my-vpn.example.com/sub/abc")
            self.assertEqual(sub["name"], "my-vpn.example.com")

            store.merge_subscription_profiles(sub["id"], [p1])
            profs = store.get_profiles()
            self.assertEqual(len(profs), 1)
            slot = store.add_port(20846, label="Main", profile_id=profs[0]["id"], enabled=True)

            snap1 = store.get_public_snapshot({"running": False}, [])
            self.assertEqual(snap1["profiles"][0]["source_name"], "my-vpn.example.com")
            self.assertEqual(snap1["ports"][0]["profile_source_type"], "subscription")
            self.assertEqual(snap1["ports"][0]["profile_source_name"], "my-vpn.example.com")

            renamed = store.rename_subscription(sub["id"], "My GCP")
            self.assertEqual(renamed["name"], "My GCP")

            snap2 = store.get_public_snapshot({"running": False}, [])
            self.assertEqual(snap2["profiles"][0]["source_name"], "My GCP")
            self.assertEqual(snap2["ports"][0]["profile_source_name"], "My GCP")
            self.assertEqual(snap2["ports"][0]["id"], slot["id"])

            with self.assertRaises(ValueError):
                store.rename_subscription(sub["id"], "   ")

            # Editing subscription URL & name in place preserves sub ID and rejects invalid/duplicate URLs
            sub2 = store.add_subscription("Other", "https://other.example.com/sub")
            updated = store.update_subscription(
                sub["id"],
                name="My GCP New",
                url="https://new-host.example.com/sub/v2",
            )
            self.assertEqual(updated["id"], sub["id"])
            self.assertEqual(updated["name"], "My GCP New")
            self.assertEqual(updated["url"], "https://new-host.example.com/sub/v2")
            with self.assertRaises(ValueError):
                store.update_subscription(sub["id"], url="ftp://invalid.example.com/sub")
            with self.assertRaises(ValueError):
                store.update_subscription(sub["id"], url=sub2["url"])

    def test_two_stage_update_download_does_not_restart_until_apply(self) -> None:
        from unittest.mock import patch
        from app import updater

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            app_dir = root / "app"
            runtime_dir = root / "runtime"
            app_dir.mkdir()
            runtime_dir.mkdir()

            buf_zip = root / "sample.zip"
            with zipfile.ZipFile(buf_zip, "w") as zf:
                zf.writestr("NodeFlowPC/NodeFlowPC.exe", b"MZ_NEW_BIN")
            zip_bytes = buf_zip.read_bytes()

            with patch.object(updater.sys, "frozen", True, create=True), patch.object(
                updater.sys, "platform", "win32"
            ), patch.object(
                updater, "_open_url_with_fallback", return_value=(200, zip_bytes)
            ), patch.object(updater, "launch_apply_update_script") as mock_launch:
                res_stage = updater.stage_update_from_zip(
                    "https://github.com/gryuser/nodeflowpc/releases/download/v1.1.9/NodeFlowPC-v1.1.9-win64.zip",
                    app_dir=app_dir,
                    runtime_dir=runtime_dir,
                    version="1.1.9",
                )
                self.assertTrue(res_stage["ok"])
                self.assertTrue(res_stage["staged"])
                mock_launch.assert_not_called()
                self.assertTrue((runtime_dir / "update_stage" / "NodeFlowPC" / "NodeFlowPC.exe").exists())

                res_apply = updater.apply_staged_update(app_dir=app_dir, runtime_dir=runtime_dir)
                self.assertTrue(res_apply["ok"])
                self.assertTrue(res_apply["restarting"])
                mock_launch.assert_called_once()

    def test_extract_subscription_title_and_auto_name_update(self) -> None:
        from app.parsers import extract_subscription_title

        b64_title = base64.b64encode("LiteVPN | Подписка".encode("utf-8")).decode("ascii")
        self.assertEqual(
            extract_subscription_title("https://sub.example.com/abc", {"Profile-Title": f"base64:{b64_title}"}, ""),
            "LiteVPN | Подписка",
        )
        self.assertEqual(
            extract_subscription_title("https://sub.example.com/abc", {}, f"#profile-title: base64:{b64_title}\nvless://..."),
            "LiteVPN | Подписка",
        )
        self.assertEqual(
            extract_subscription_title(
                "https://sub.example.com/abc",
                {"Content-Disposition": "attachment; filename*=UTF-8''My%20VPN.txt"},
                "",
            ),
            "My VPN",
        )
        self.assertEqual(
            extract_subscription_title("https://sub.example.com/abc#My%20Sub", {}, ""),
            "My Sub",
        )

        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            # Auto-named subscription gets updated by server profile-title
            sub = store.add_subscription("", "https://sub.example.com/abc")
            self.assertEqual(sub["name"], "sub.example.com")
            store.update_subscription_meta(sub["id"], last_count=5, auto_name="LiteVPN | Подписка")
            self.assertEqual(store.get_subscriptions()[0]["name"], "LiteVPN | Подписка")

            # Custom user rename is preserved on subsequent syncs
            store.rename_subscription(sub["id"], "Мой GCP")
            store.update_subscription_meta(sub["id"], last_count=5, auto_name="Other Title")
            self.assertEqual(store.get_subscriptions()[0]["name"], "Мой GCP")

    def test_per_folder_windows_instance_ipc_names(self) -> None:
        import main as app_main

        with tempfile.TemporaryDirectory() as td:
            dir_a = Path(td) / "copy_a"
            dir_b = Path(td) / "copy_b"
            dir_a.mkdir()
            dir_b.mkdir()
            m_a, ev_a = app_main.get_instance_ipc_names(dir_a)
            m_a2, ev_a2 = app_main.get_instance_ipc_names(dir_a)
            m_b, ev_b = app_main.get_instance_ipc_names(dir_b)
            self.assertEqual(m_a, m_a2)
            self.assertEqual(ev_a, ev_a2)
            self.assertNotEqual(m_a, m_b)
            self.assertNotEqual(ev_a, ev_b)

    def test_onefile_in_place_updater_preserves_custom_filename(self) -> None:
        from app.updater import launch_apply_update_script, write_onefile_apply_update_script

        if sys.platform != "win32":
            self.skipTest("Windows-only PowerShell onefile updater test")

        with tempfile.TemporaryDirectory(prefix="nfpc_onefile_") as td:
            root = Path(td)
            desktop = root / "Рабочий стол"
            runtime_dir = root / "runtime"
            stage_dir = runtime_dir / "update_stage"
            desktop.mkdir(parents=True)
            stage_dir.mkdir(parents=True)

            # User named their file with a custom name (e.g. NodeFlowPC-v1.0.0-win64.exe)
            current_exe = desktop / "NodeFlowPC-v1.0.0-win64.exe"
            current_exe.write_bytes(b"OLD_ONEFILE_BYTES")
            new_exe = stage_dir / "NodeFlowPC.exe"
            new_exe.write_bytes(b"NEW_ONEFILE_BYTES_V102")
            zip_path = runtime_dir / "update_pkg.zip"
            zip_path.write_bytes(b"ZIP")
            ps1_path = runtime_dir / "apply_update.ps1"
            log_path = runtime_dir / "update.log"

            write_onefile_apply_update_script(
                ps1_path,
                old_pid=99999999,
                new_exe=new_exe,
                current_exe=current_exe,
                zip_path=zip_path,
                stage_dir=stage_dir,
                log_path=log_path,
                wait_iterations=1,
                launch_exe=False,
            )
            proc = launch_apply_update_script(ps1_path)
            proc.wait(timeout=15)
            self.assertEqual(proc.returncode, 0)
            # Exact same filename updated in-place, no duplicate NodeFlowPC.exe created
            self.assertEqual(current_exe.read_bytes(), b"NEW_ONEFILE_BYTES_V102")
            self.assertFalse((desktop / "NodeFlowPC.exe").exists())
            self.assertFalse(Path(str(current_exe) + ".old").exists())

    def test_singbox_reader_captures_exit_code_and_watchdog_restarts(self) -> None:
        import time
        from app.monitor import PortRouterController
        from app.singbox import SingBoxManager

        # 1. Verify _reader_loop uses proc.wait() and captures real non-None exit code
        mgr = SingBoxManager()
        captured: list[tuple[str, int | None]] = []
        mgr.set_on_unexpected_exit(lambda kind, code: captured.append((kind, code)))

        proc = subprocess.Popen(
            [sys.executable, "-c", "import sys; print('boom'); sys.stdout.flush(); sys.exit(42)"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        mgr._proc = proc
        mgr._reader_loop(proc, "xray")

        self.assertEqual(captured, [("xray", 42)])
        self.assertIn("42", str(mgr._last_error or ""))
        self.assertIsNone(mgr._proc)

        # 2. Verify watchdog auto-restarts up to max_attempts and respects user stop_engine()
        with tempfile.TemporaryDirectory() as td:
            store = StateStore(Path(td) / "state.json")
            ctrl = PortRouterController(store, mgr)
            ctrl._watchdog_delay_sec = 0.05
            ctrl._watchdog_max_attempts = 2

            restarts: list[int] = []
            def fake_start() -> dict[str, Any]:
                restarts.append(1)
                return {"running": False}

            def _wait_count(expected: int, timeout: float = 2.0) -> None:
                deadline = time.monotonic() + timeout
                while len(restarts) < expected and time.monotonic() < deadline:
                    time.sleep(0.02)

            ctrl.start_engine = fake_start  # type: ignore[method-assign]
            ctrl._on_engine_unexpected_exit("xray", 42)
            _wait_count(1)
            self.assertEqual(len(restarts), 1)

            ctrl._on_engine_unexpected_exit("xray", 42)
            _wait_count(2)
            self.assertEqual(len(restarts), 2)

            # 3rd crash exceeds max_attempts (2) -> no more auto-restarts
            ctrl._on_engine_unexpected_exit("xray", 42)
            time.sleep(0.15)
            self.assertEqual(len(restarts), 2)

            # After manual stop_engine(), watchdog stays silent
            ctrl.stop_engine()
            ctrl._on_engine_unexpected_exit("xray", 42)
            time.sleep(0.15)
            self.assertEqual(len(restarts), 2)

    def test_updater_scripts_do_not_kill_foreign_mei_cores(self) -> None:
        from app.updater import write_apply_update_script, write_onefile_apply_update_script

        with tempfile.TemporaryDirectory(prefix="nfpc_mei_scope_") as td:
            root = Path(td)
            ps1_dir = root / "apply_dir.ps1"
            ps1_one = root / "apply_one.ps1"
            write_apply_update_script(
                ps1_dir,
                old_pid=12345,
                src_dir=root / "src",
                app_dir=root / "app",
                zip_path=root / "pkg.zip",
                stage_dir=root / "stage",
                log_path=root / "update.log",
                mei_dir=r"C:\Users\MRGR~1\AppData\Local\Temp\_MEI0000cafe2",
            )
            write_onefile_apply_update_script(
                ps1_one,
                old_pid=12345,
                new_exe=root / "new.exe",
                current_exe=root / "cur.exe",
                zip_path=root / "pkg.zip",
                stage_dir=root / "stage",
                log_path=root / "update.log",
                mei_dir=None,
            )
            dir_text = ps1_dir.read_text(encoding="utf-8-sig")
            one_text = ps1_one.read_text(encoding="utf-8-sig")
            # Must never use global _mei regex that kills other running NodeFlowPC instances
            self.assertNotIn("_mei[0-9a-f]+", dir_text)
            self.assertNotIn("_mei[0-9a-f]+", one_text)
            # Scoped leaf matcher is populated when mei_dir is given, empty otherwise
            self.assertIn("$OldMeiLeaf = '_mei0000cafe2'", dir_text)
            self.assertIn("$OldMeiLeaf = ''", one_text)


if __name__ == "__main__":
    unittest.main()
