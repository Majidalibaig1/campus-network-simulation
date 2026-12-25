import json
import unittest

from check_network import ROOT, Network, load

POLICY = json.loads((ROOT / "policy.json").read_text(encoding="utf-8"))


class DesignTests(unittest.TestCase):
    def test_no_configuration_problems(self):
        self.assertEqual(Network(*load()).problems, [])

    def test_traffic_policy(self):
        network = Network(*load())
        for source, target, service, expected, _ in POLICY:
            with self.subTest(source=source, target=target, service=service):
                ok, detail = network.trace(source, target, service)
                self.assertEqual(ok, expected == "allow", detail)


class FaultTests(unittest.TestCase):
    """Break one thing at a time; the checker must notice."""

    def broken(self, device, old, new):
        configs, topology = load()
        self.assertIn(old, configs[device])
        configs[device] = configs[device].replace(old, new, 1)
        return Network(configs, topology)

    def assert_problem(self, network, text):
        self.assertTrue(any(text in p for p in network.problems), network.problems)

    def assert_blocked(self, network, source, target, service, reason):
        ok, detail = network.trace(source, target, service)
        self.assertFalse(ok)
        self.assertIn(reason, detail)

    def test_vlan_missing_from_trunk(self):
        network = self.broken("CORE", "allowed vlan 10,20,99", "allowed vlan 20,99")
        self.assert_problem(network, "allowed VLANs differ")
        self.assert_problem(network, "PC-STUDENT: gets no address")

    def test_native_vlan_mismatch(self):
        network = self.broken("ASW-ADMIN", "native vlan 999", "native vlan 1")
        self.assert_problem(network, "native VLANs differ")

    def test_vlan_not_created(self):
        network = self.broken("ASW-ADMIN", "vlan 40\n name SERVERS\n", "")
        self.assert_problem(network, "VLAN [40] not created")

    def test_wrong_tag_on_router_on_a_stick(self):
        network = self.broken("HOSTEL-R", "dot1Q 50", "dot1Q 51")
        self.assert_problem(network, "router VLANs do not match")

    def test_wrong_subnet_on_link(self):
        network = self.broken("HOSTEL-R", "10.0.0.6 ", "10.0.0.10 ")
        self.assert_problem(network, "different subnets")

    def test_duplicate_address(self):
        network = self.broken("ASW-ADMIN", "10.10.99.12", "10.10.99.11")
        self.assert_problem(network, "also used by")

    def test_misspelled_command(self):
        network = self.broken("EDGE", "ip nat outside", "ip nat outsde")
        self.assert_problem(network, "unrecognised command")

    def test_shut_down_link(self):
        network = self.broken("EDGE", " no shutdown", " shutdown")
        self.assert_problem(network, "shut down")

    def test_ospf_not_running_on_link(self):
        network = self.broken("HOSTEL-R", " no passive-interface GigabitEthernet0/1\n", "")
        self.assertEqual(network.problems, [])
        self.assert_blocked(network, "PC-RESIDENT", "SRV-CAMPUS", "http", "no route")

    def test_no_default_route_shared(self):
        network = self.broken("EDGE", " default-information originate\n", "")
        self.assert_blocked(network, "PC-STUDENT", "SRV-INTERNET", "http", "no route")

    def test_nat_list_missing_the_hostel(self):
        network = self.broken("EDGE", "access-list 1 permit 10.20.0.0 0.0.255.255\n", "")
        self.assert_blocked(network, "PC-RESIDENT", "SRV-INTERNET", "http", "reply lost")

    def test_missing_ip_routing(self):
        network = self.broken("CORE", "ip routing\n", "")
        self.assertFalse(network.trace("PC-STUDENT", "PC-FACULTY", "ping")[0])

    def test_access_list_not_applied(self):
        network = self.broken("CORE", " ip access-group STUDENTS-IN in\n", "")
        self.assertTrue(network.trace("PC-STUDENT", "PC-ADMIN", "ping")[0])

    def test_replies_not_allowed_back(self):
        network = self.broken("CORE", " permit icmp any any echo-reply\n", "")
        self.assert_blocked(network, "PC-ADMIN", "PC-STUDENT", "ping", "reply lost")


if __name__ == "__main__":
    unittest.main()
