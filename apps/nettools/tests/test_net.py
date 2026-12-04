import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from flipnet import net  # noqa: E402


class Parsers(unittest.TestCase):
    def test_ports(self):
        self.assertEqual(net.parse_ports("22, 80,8000-8002"), [22, 80, 8000, 8001, 8002])
        self.assertEqual(net.parse_ports("common"), net.COMMON_PORTS)
        self.assertEqual(net.parse_ports(""), net.COMMON_PORTS)
        for bad in ("http", "0", "70000", "1-500", "5-"):
            with self.assertRaises(ValueError):
                net.parse_ports(bad)

    def test_terse(self):
        self.assertEqual(net.split_terse(r"*:My\:Net:2E\:74:2"), ["*", "My:Net", "2E:74", "2"])

    def test_security(self):
        self.assertEqual(net.short_security("WPA2 WPA3"), "WPA3")
        self.assertEqual(net.short_security(""), "OPEN")
        self.assertEqual(net.short_security("WPA1 WPA2 802.1X"), "ENT")
        self.assertEqual(net.short_security("WEP"), "WEP")

    def test_home(self):
        lans = [{"net": "192.168.1.0/24", "gw_mac": "28:74:F5:1D:50:7F"}]
        self.assertEqual(net.home_status(lans, "192.168.1.0/24", "28:74:f5:1d:50:7f"), "home")
        self.assertEqual(net.home_status(lans, "192.168.1.0/24", "AA:BB:CC:DD:EE:FF"), "other")
        self.assertEqual(net.home_status(lans, "192.168.1.0/24", None), "other")
        self.assertEqual(net.home_status(lans, "10.0.0.0/24", "28:74:F5:1D:50:7F"), "other")
        self.assertEqual(net.home_status([{"net": "192.168.1.0/24"}], "192.168.1.0/24", "X"), "pin")

    def test_sweep_range(self):
        net_, hosts = net.sweep_hosts("10.1.0.0/16", "10.1.5.9")
        self.assertEqual(net_, "10.1.5.0/24")
        self.assertEqual(len(hosts), 254)

    def test_echo(self):
        p = net.echo_packet(7)
        self.assertEqual(net._csum(p), 0)
        self.assertEqual(net.parse_reply(b"\0\0" + p[2:]), (0, 7))


if __name__ == "__main__":
    unittest.main()
