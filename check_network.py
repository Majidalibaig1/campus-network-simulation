"""Checks the device configurations without Packet Tracer.

Reads configs/, topology.json and policy.json, works out VLAN paths, DHCP, OSPF
routes, access lists and NAT, then traces each packet in the policy both ways.
It models only the features this project uses; it is not a full IOS emulator.
"""
import json
import re
import sys
from ipaddress import ip_address, ip_interface, ip_network
from pathlib import Path

ROOT = Path(__file__).parent
SERVICES = {"ping": ("icmp", None), "http": ("tcp", 80), "ssh": ("tcp", 22), "dns": ("udp", 53)}

# Commands that are valid but do not change where packets go.
IGNORED = re.compile(
    r"(enable|configure terminal|end|write memory|no ip domain-lookup|service password-encryption|"
    r"enable secret \S+|username \S+ secret \S+|ip domain-name \S+|ip ssh version 2|"
    r"crypto key generate rsa general-keys modulus \d+|banner motd #.*#|description .+|name \S+|"
    r"spanning-tree (mode rapid-pvst|vlan [\d,]+ root primary|portfast|bpduguard enable)|"
    r"switchport port-security( maximum \d+| violation restrict| mac-address sticky)?|"
    r"switchport trunk encapsulation dot1q|line console 0|login local|logging synchronous|"
    r"router-id \S+)$"
)


def numbers(text):
    return {int(n) for n in text.split(",")}


def wildcard(address, mask):
    return ip_network(f"{address}/{ip_address(int(ip_address(mask)) ^ 0xFFFFFFFF)}")


class Interface:
    def __init__(self, device, name):
        self.device, self.name = device, name
        self.ip = None
        self.mode = self.vlan = self.encapsulation = self.acl = self.nat = None
        self.allowed, self.native = set(), 1
        # Router ports start shut down; switch ports and VLAN interfaces start up.
        self.up = device.is_switch or "." in name

    @property
    def parent(self):
        return self.name.split(".")[0]


class Device:
    def __init__(self, name, model, text):
        self.name, self.is_switch = name, not model.startswith("29") or model.startswith("2960")
        self.interfaces, self.vlans, self.statics = {}, {1}, []
        self.routing = not self.is_switch
        self.ospf_networks, self.active = [], set()
        self.passive_default = self.originate = False
        self.acls, self.nat_list, self.pools, self.excluded = {}, None, {}, []
        self.gateway = self.vty_acl = None
        self.ssh_only = False
        self.unknown = []
        self.hostname = None
        self._parse(text)

    def _parse(self, text):
        block, target = None, None
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("!"):
                continue
            if not raw.startswith(" "):
                block, target = self._global(line)
            elif not self._nested(block, target, line) and not IGNORED.match(line):
                self.unknown.append(line)

    def _global(self, line):
        def match(pattern):
            return re.fullmatch(pattern, line)

        if m := match(r"interface range (\w+?)(\d+/)(\d+) - (\d+)"):
            names = [f"{m[1]}{m[2]}{n}" for n in range(int(m[3]), int(m[4]) + 1)]
            return "interface", [self._interface(n) for n in names]
        if m := match(r"interface (\S+)"):
            return "interface", [self._interface(m[1])]
        if m := match(r"vlan (\d+)"):
            self.vlans.add(int(m[1]))
            return "vlan", None
        if m := match(r"hostname (\S+)"):
            self.hostname = m[1]
        elif line == "ip routing":
            self.routing = True
        elif m := match(r"ip default-gateway (\S+)"):
            self.gateway = ip_address(m[1])
        elif m := match(r"ip route (\S+) (\S+) (\S+)"):
            self.statics.append((ip_network(f"{m[1]}/{m[2]}"), ip_address(m[3])))
        elif match(r"router ospf \d+"):
            return "ospf", None
        elif m := match(r"ip access-list extended (\S+)"):
            return "acl", self.acls.setdefault(m[1], [])
        elif m := match(r"access-list (\d+) (permit|deny) (\S+) (\S+)"):
            rule = (m[2], "ip", wildcard(m[3], m[4]), ip_network("0.0.0.0/0"), None)
            self.acls.setdefault(m[1], []).append(rule)
        elif m := match(r"ip nat inside source list (\d+) interface (\S+) overload"):
            self.nat_list = (m[1], m[2])
        elif m := match(r"ip dhcp excluded-address (\S+) (\S+)"):
            self.excluded.append((ip_address(m[1]), ip_address(m[2])))
        elif m := match(r"ip dhcp pool (\S+)"):
            return "dhcp", self.pools.setdefault(m[1], {})
        elif match(r"line vty 0 \d+"):
            return "vty", None
        elif not IGNORED.match(line):
            self.unknown.append(line)
        return "other", None

    def _interface(self, name):
        return self.interfaces.setdefault(name, Interface(self, name))

    def _nested(self, block, target, line):
        def match(pattern):
            return re.fullmatch(pattern, line)

        if block == "interface":
            for port in target:
                if m := match(r"ip address (\S+) (\S+)"):
                    port.ip = ip_interface(f"{m[1]}/{m[2]}")
                elif line in ("shutdown", "no shutdown"):
                    port.up = line.startswith("no")
                elif m := match(r"switchport mode (access|trunk)"):
                    port.mode = m[1]
                elif m := match(r"switchport access vlan (\d+)"):
                    port.vlan = int(m[1])
                elif m := match(r"switchport trunk allowed vlan ([\d,]+)"):
                    port.allowed = numbers(m[1])
                elif m := match(r"switchport trunk native vlan (\d+)"):
                    port.native = int(m[1])
                elif m := match(r"encapsulation dot1Q (\d+)"):
                    port.encapsulation = int(m[1])
                elif m := match(r"ip access-group (\S+) in"):
                    port.acl = m[1]
                elif m := match(r"ip nat (inside|outside)"):
                    port.nat = m[1]
                elif line not in ("no switchport", "no ip address"):
                    return False
            return True
        if block == "ospf":
            if m := match(r"network (\S+) (\S+) area (\d+)"):
                self.ospf_networks.append((wildcard(m[1], m[2]), int(m[3])))
            elif line == "passive-interface default":
                self.passive_default = True
            elif m := match(r"no passive-interface (\S+)"):
                self.active.add(m[1])
            elif line == "default-information originate":
                self.originate = True
            else:
                return False
            return True
        if block == "acl":
            target.append(parse_rule(line))
            return True
        if block == "dhcp":
            if m := match(r"network (\S+) (\S+)"):
                target["network"] = ip_network(f"{m[1]}/{m[2]}")
            elif m := match(r"(default-router|dns-server) (\S+)"):
                target[m[1]] = ip_address(m[2])
            else:
                return False
            return True
        if block == "vty":
            if m := match(r"access-class (\d+) in"):
                self.vty_acl = m[1]
                return True
            if line == "transport input ssh":
                self.ssh_only = True
                return True
        return False

    def ospf_area(self, interface):
        for network, area in self.ospf_networks:
            if interface.ip and interface.ip.ip in network:
                return area
        return None


def parse_rule(line):
    words = line.split()
    action, protocol, rest = words[0], words[1], words[2:]

    def address():
        first = rest.pop(0)
        if first == "any":
            return ip_network("0.0.0.0/0")
        if first == "host":
            return ip_network(rest.pop(0))
        return wildcard(first, rest.pop(0))

    source, destination = address(), address()
    option = " ".join(rest) or None
    if action not in ("permit", "deny") or not re.fullmatch(
            r"eq \d+|established|echo-reply", option or "eq 0"):
        raise ValueError(f"unsupported access rule: {line}")
    return action, protocol, source, destination, option


def permitted(rules, packet):
    for action, protocol, source, destination, option in rules:
        if protocol not in ("ip", packet["protocol"]):
            continue
        if packet["src"] not in source or packet["dst"] not in destination:
            continue
        if option in ("established", "echo-reply") and not packet["reply"]:
            continue
        if option and option.startswith("eq") and packet["port"] != int(option[3:]):
            continue
        return action == "permit"
    return False  # every access list ends with an unwritten "deny"


class Network:
    def __init__(self, configs, topology):
        self.devices = {
            name: Device(name, model, configs[name])
            for name, model in topology["devices"].items()
        }
        self.links = topology["links"]
        self.hosts = {name: dict(info) for name, info in topology["hosts"].items()}
        self.problems = []
        self._check_basics()
        self.peers = {}
        for a, port_a, b, port_b in self.links:
            self.peers[a, port_a], self.peers[b, port_b] = (b, port_b), (a, port_a)
        self._check_links()
        self._address_hosts()
        self.routes = {name: self._routes(device) for name, device in self.devices.items()}

    # ---------- configuration checks ----------
    def _check_basics(self):
        seen = {}
        for name, device in self.devices.items():
            self.problems += [f"{name}: unrecognised command: {line}" for line in device.unknown]
            if device.hostname != name:
                self.problems.append(f"{name}: hostname is {device.hostname}")
            for port in device.interfaces.values():
                where = f"{name} {port.name}"
                if port.ip:
                    if port.ip.ip in seen:
                        self.problems.append(f"{where}: {port.ip.ip} also used by {seen[port.ip.ip]}")
                    seen[port.ip.ip] = where
                if port.acl and port.acl not in device.acls:
                    self.problems.append(f"{where}: access list {port.acl} does not exist")
                used = port.allowed | ({port.vlan} if port.vlan else set())
                if device.is_switch and used - device.vlans:
                    self.problems.append(f"{where}: VLAN {sorted(used - device.vlans)} not created")
            if name != "ISP" and not (device.ssh_only and device.vty_acl in device.acls):
                self.problems.append(f"{name}: remote login is not limited to SSH from Admin")

    def _port(self, device, name):
        port = self.devices[device].interfaces.get(name)
        if port is None:
            raise ValueError(f"{device} has no configuration for {name}")
        return port

    def _check_links(self):
        for a, port_a, b, port_b in self.links:
            first, second = self._port(a, port_a), self._port(b, port_b)
            label = f"link {a} - {b}"
            if not (first.up and second.up):
                self.problems.append(f"{label}: an interface is shut down")
            if first.ip and second.ip:
                if first.ip.network != second.ip.network:
                    self.problems.append(f"{label}: addresses are in different subnets")
            elif first.mode == second.mode == "trunk":
                if first.native != second.native:
                    self.problems.append(f"{label}: native VLANs differ")
                if first.allowed != second.allowed:
                    self.problems.append(f"{label}: allowed VLANs differ")
            else:
                router, switch = (first, second) if second.mode == "trunk" else (second, first)
                tags = {p.encapsulation for p in router.device.interfaces.values()
                        if p.encapsulation and p.parent == router.name}
                if switch.mode != "trunk" or tags != switch.allowed:
                    self.problems.append(f"{label}: router VLANs do not match the trunk")

    # ---------- layer 2 ----------
    def _segment(self, device, vlan):
        """Follow trunks from a switch VLAN; return its switches and gateway interfaces."""
        switches, gateways, queue = set(), [], [device]
        while queue:
            name = queue.pop()
            if name in switches or vlan not in self.devices[name].vlans:
                continue
            switches.add(name)
            ports = self.devices[name].interfaces
            svi = ports.get(f"Vlan{vlan}")
            if svi and svi.ip and svi.up:
                gateways.append(svi)
            for port in ports.values():
                peer = self.peers.get((name, port.name))
                if not peer or port.mode != "trunk" or vlan not in port.allowed or not port.up:
                    continue
                other = self._port(*peer)
                if not other.up:
                    continue
                if other.mode == "trunk" and vlan in other.allowed:
                    queue.append(peer[0])
                gateways += [p for p in other.device.interfaces.values()
                             if p.parent == other.name and p.encapsulation == vlan and p.ip]
        return switches, gateways

    def _address_hosts(self):
        for name, host in self.hosts.items():
            device, port = self.devices[host["device"]], self._port(host["device"], host["port"])
            if not port.up:
                self.problems.append(f"{name}: its port is shut down")
            if port.ip:
                host["segment"], gateways = (device.name, port.name), [port]
            else:
                switches, gateways = self._segment(device.name, port.vlan)
                host["segment"] = (frozenset(switches), port.vlan)
            if host["ip"] == "dhcp":
                host["ip"] = None
                for gateway in gateways:
                    self._lease(name, host, gateway)
                if host["ip"] is None:
                    self.problems.append(f"{name}: gets no address from DHCP")
                    continue
            else:
                host["ip"] = ip_interface(host["ip"])
                host["gateway"] = ip_address(host["gateway"])
            host["router"] = next((g for g in gateways if g.ip.ip == host["gateway"]), None)
            if host["router"] is None:
                self.problems.append(f"{name}: cannot reach its default gateway")

    def _lease(self, name, host, gateway):
        for pool in gateway.device.pools.values():
            if pool.get("network") != gateway.ip.network:
                continue
            taken = {h["ip"].ip for h in self.hosts.values() if not isinstance(h["ip"], (str, type(None)))}
            for address in pool["network"].hosts():
                reserved = any(low <= address <= high for low, high in gateway.device.excluded)
                if not reserved and address not in taken:
                    host["ip"] = ip_interface(f"{address}/{pool['network'].prefixlen}")
                    host["gateway"] = pool.get("default-router")
                    if gateway.ip.ip != host["gateway"]:
                        self.problems.append(f"{name}: DHCP gives the wrong gateway")
                    return

    # ---------- layer 3 ----------
    def _connected(self, device):
        return [p for p in device.interfaces.values() if p.ip and p.up
                and ("." not in p.name or device.interfaces[p.parent].up)]

    def _neighbours(self, device):
        """OSPF neighbours as (device, their address)."""
        found = []
        for port in self._connected(device):
            peer = self.peers.get((device.name, port.name))
            if not peer:
                continue
            other = self._port(*peer)
            speaks = all(
                p.ip and p.up and p.device.ospf_area(p) is not None
                and (not p.device.passive_default or p.name in p.device.active)
                for p in (port, other)
            )
            if (speaks and port.ip.network == other.ip.network
                    and port.device.ospf_area(port) == other.device.ospf_area(other)):
                found.append((other.device, other.ip.ip))
        return found

    def _routes(self, device):
        """Routes as (network, interface or next-hop address)."""
        if not device.routing:
            return [(ip_network("0.0.0.0/0"), device.gateway)] if device.gateway else []
        routes = [(p.ip.network, p) for p in self._connected(device)] + list(device.statics)
        known = {network for network, _ in routes}
        visited, queue = {device.name}, [(n, hop) for n, hop in self._neighbours(device)]
        while queue:  # breadth first: fewest hops wins, as all campus links cost the same
            router, hop = queue.pop(0)
            if router.name in visited:
                continue
            visited.add(router.name)
            offered = [p.ip.network for p in self._connected(router) if router.ospf_area(p) is not None]
            if router.originate:
                offered += [network for network, _ in router.statics if network.prefixlen == 0]
            for network in offered:
                if network not in known:
                    known.add(network)
                    routes.append((network, hop))
            queue += [(n, hop) for n, _ in self._neighbours(router)]
        return routes

    def _owner(self, address):
        for device in self.devices.values():
            for port in self._connected(device):
                if port.ip.ip == address:
                    return port
        return None

    def trace(self, source, target, service):
        """Return (True, path) if the request and its reply both arrive, else (False, reason)."""
        protocol, port = SERVICES[service]
        start = self.hosts[source]
        if target in self.hosts:
            address = self.hosts[target]["ip"].ip
        else:
            device = self.devices[target]
            vlan99 = device.interfaces.get("Vlan99")
            address = (vlan99 or self._connected(device)[0]).ip.ip
            if service == "ssh" and not permitted(
                    device.acls[device.vty_acl], self._packet(start["ip"].ip, address, "ip", None)):
                return False, f"{target} refuses SSH from this address"

        translations = {}
        request = self._packet(start["ip"].ip, address, protocol, port)
        ok, path = self._deliver(request, source, translations)
        if not ok:
            return False, path
        reply = self._packet(address, request["src"], protocol, None, reply=True)
        ok, back = self._deliver(reply, target, translations)
        return (True, path) if ok else (False, f"reply lost: {back}")

    @staticmethod
    def _packet(src, dst, protocol, port, reply=False):
        return {"src": src, "dst": dst, "protocol": protocol, "port": port, "reply": reply}

    def _deliver(self, packet, origin, translations):
        path = [origin]
        if origin in self.hosts:
            host = self.hosts[origin]
            if packet["dst"] in host["ip"].network:
                same = [n for n, h in self.hosts.items()
                        if h["ip"].ip == packet["dst"] and h["segment"] == host["segment"]]
                return (True, path + same) if same else (False, "not on the same VLAN segment")
            entry = host["router"]
        else:
            entry = None
        device = entry.device if entry else self.devices[origin]

        for _ in range(16):
            if entry:
                path.append(device.name)
                if entry.acl and not permitted(device.acls[entry.acl], packet):
                    return False, f"blocked by {entry.acl} on {device.name}"
                if packet["dst"] in translations and entry.nat == "outside":
                    packet["dst"] = translations[packet["dst"]]
            if any(p.ip.ip == packet["dst"] for p in self._connected(device)):
                return True, path

            matches = [r for r in self.routes[device.name] if packet["dst"] in r[0]]
            if not matches:
                return False, f"{device.name} has no route to {packet['dst']}"
            _, via = max(matches, key=lambda r: r[0].prefixlen)
            if isinstance(via, Interface):
                out, next_address = via, packet["dst"]
            else:
                out = next((p for p in self._connected(device) if via in p.ip.network), None)
                next_address = via
            if out is None:
                return False, f"{device.name} cannot reach next hop {via}"

            if entry and entry.nat == "inside" and out.nat == "outside" and device.nat_list:
                rules, public = device.nat_list
                if permitted(device.acls[rules], self._packet(packet["src"], packet["dst"], "ip", None)):
                    address = device.interfaces[public].ip.ip
                    translations[address], packet["src"] = packet["src"], address

            if next_address == packet["dst"]:
                for name, host in self.hosts.items():
                    if host["ip"].ip == packet["dst"] and host["router"] is out:
                        return True, path + [name]
            entry = self._owner(next_address)
            if entry is None:
                return False, f"nothing answers at {next_address}"
            if entry.name == "Vlan99" and not entry.device.routing:
                return True, path + [entry.device.name]
            device = entry.device
        return False, "routing loop"


def load(folder=ROOT):
    topology = json.loads((folder / "topology.json").read_text(encoding="utf-8"))
    configs = {n: (folder / "configs" / f"{n}.txt").read_text(encoding="utf-8")
               for n in topology["devices"]}
    return configs, topology


def main():
    network = Network(*load())
    policy = json.loads((ROOT / "policy.json").read_text(encoding="utf-8"))
    print("Host addresses")
    for name, host in network.hosts.items():
        print(f"  {name:13} {host['ip'] or 'none'}")
    print("\nConfiguration problems:", len(network.problems))
    for problem in network.problems:
        print("  -", problem)
    if network.problems:
        sys.exit(1)

    failures = 0
    print("\nTraffic tests")
    for source, target, service, expected, reason in policy:
        ok, detail = network.trace(source, target, service)
        passed = ok == (expected == "allow")
        failures += not passed
        detail = " > ".join(detail) if ok else detail
        print(f"  {'PASS' if passed else 'FAIL'}  {source} to {target} ({service}): "
              f"{'allowed' if ok else 'blocked'} - {reason}\n        {detail}")
    print(f"\n{len(policy) - failures} of {len(policy)} traffic tests passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
