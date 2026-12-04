from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from app import firewall


class FirewallTests(unittest.TestCase):
    def test_validate_port_bounds(self) -> None:
        self.assertEqual(firewall._validate_port(10879), 10879)
        self.assertEqual(firewall._validate_port("1"), 1)
        self.assertEqual(firewall._validate_port(65535), 65535)
        for bad in (0, -1, 65536, "abc", None):
            with self.assertRaises(ValueError):
                firewall._validate_port(bad)

    def test_windows_firewall_ps_script_contains_tcp_udp_private(self) -> None:
        ps = firewall._build_windows_firewall_ps(10879)
        self.assertIn("$p = 10879", ps)
        self.assertIn("NodeFlowPC LAN $p $proto", ps)
        self.assertIn("-Direction Inbound", ps)
        self.assertIn("-Profile Private", ps)
        self.assertIn("'TCP','UDP'", ps)

    def test_open_lan_port_windows_mocked(self) -> None:
        with patch.object(firewall.sys, "platform", "win32"), patch.object(
            firewall, "_run_windows_elevated_ps", return_value={"ok": True}
        ) as mock_run:
            res = firewall.open_lan_port_in_firewall(10879)
        self.assertTrue(res["ok"])
        self.assertEqual(res["platform"], "windows")
        self.assertEqual(res["port"], 10879)
        mock_run.assert_called_once()

        with patch.object(firewall.sys, "platform", "win32"), patch.object(
            firewall, "_run_windows_elevated_ps", return_value={"ok": False, "cancelled": True, "error": "UAC cancelled"}
        ):
            res_cancel = firewall.open_lan_port_in_firewall(10879)
        self.assertFalse(res_cancel["ok"])
        self.assertTrue(res_cancel["cancelled"])

    def test_open_lan_port_macos_disabled_and_enabled_mocked(self) -> None:
        disabled_proc = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="Firewall is disabled. (State = 0)\n", stderr=""
        )
        with patch.object(firewall.sys, "platform", "darwin"), patch.object(
            firewall.subprocess, "run", return_value=disabled_proc
        ) as mock_run:
            res = firewall.open_lan_port_in_firewall(10879)
        self.assertTrue(res["ok"])
        self.assertTrue(res["already_open"])
        self.assertEqual(res["platform"], "macos")
        mock_run.assert_called_once()

        enabled_proc = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="Firewall is enabled. (State = 1)\n", stderr=""
        )
        osa_ok = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with patch.object(firewall.sys, "platform", "darwin"), patch.object(
            firewall, "_macos_firewall_targets", return_value=[Path("/Applications/NodeFlowPC.app")]
        ), patch.object(firewall.subprocess, "run", side_effect=[enabled_proc, osa_ok]) as mock_run2:
            res2 = firewall.open_lan_port_in_firewall(10879)
        self.assertTrue(res2["ok"])
        self.assertFalse(res2["already_open"])
        self.assertEqual(mock_run2.call_count, 2)
        self.assertEqual(mock_run2.call_args_list[1].args[0][0], "osascript")


if __name__ == "__main__":
    unittest.main()
