# Campus Network Simulation

A three-building campus network for Cisco Packet Tracer, with VLANs, inter-VLAN
routing, OSPF, DHCP, access lists and NAT. It includes the full configuration of
every device, a build guide, and a Python checker that tests the design.

![The network running in Packet Tracer](docs/topology.jpg)

```mermaid
flowchart TB
    NET[SRV-INTERNET<br/>198.51.100.10] --- ISP[ISP router]
    ISP ---|203.0.113.0/30| EDGE[EDGE router<br/>NAT, OSPF]
    EDGE ---|10.0.0.0/30| CORE[CORE layer 3 switch<br/>VLAN routing, DHCP]
    EDGE ---|10.0.0.4/30| HR[HOSTEL-R router<br/>router-on-a-stick, DHCP]
    CORE ---|trunk| AC[ASW-ACADEMIC]
    CORE ---|trunk| AD[ASW-ADMIN]
    HR ---|trunk| HO[ASW-HOSTEL]
    AC --- S[Students<br/>VLAN 10]
    AC --- F[Faculty<br/>VLAN 20]
    AD --- A[Admin<br/>VLAN 30]
    AD --- V[Servers<br/>VLAN 40]
    AD --- L[Library PCs<br/>VLAN 10]
    HO --- R[Residents<br/>VLAN 50]
    HO --- G[Guests<br/>VLAN 60]
```

## Addressing

| VLAN | Name | Network | Gateway | Addresses |
| --- | --- | --- | --- | --- |
| 10 | Students | 10.10.10.0/24 | 10.10.10.1 | DHCP |
| 20 | Faculty | 10.10.20.0/24 | 10.10.20.1 | DHCP |
| 30 | Admin | 10.10.30.0/24 | 10.10.30.1 | DHCP |
| 40 | Servers | 10.10.40.0/24 | 10.10.40.1 | Static |
| 50 | Residents | 10.20.50.0/24 | 10.20.50.1 | DHCP |
| 60 | Guests | 10.20.60.0/24 | 10.20.60.1 | DHCP |
| 99 | Management, main campus | 10.10.99.0/24 | 10.10.99.1 | Static |
| 99 | Management, hostel | 10.20.99.0/24 | 10.20.99.1 | Static |

## What it demonstrates

- **VLANs and trunks:** the student VLAN spans two buildings.
- **Two ways to route between VLANs:** a layer 3 switch on the main campus, and
  router-on-a-stick in the hostel.
- **OSPF:** routers share routes automatically, including the way to the internet.
- **Access control:** students and residents can't reach Admin or management
  networks; guests get only DNS and the internet.
- **NAT:** the whole campus shares one public address.
- **Switch security:** port security, BPDU guard, unused ports shut down, and
  SSH only from the Admin VLAN.

## Open it

Open [`campus-network.pkt`](campus-network.pkt) in Cisco Packet Tracer. It was
made in version 9.2.0; older versions may not open it. Wait about a minute for
the links to turn green.

To build it yourself, follow [docs/build-guide.md](docs/build-guide.md). The
configuration of each device is in [`configs/`](configs). To log in to a device,
use `admin` and `CampusLab1`.

## Results in Packet Tracer

All six PCs received addresses from DHCP. These tests were run in the simulation:

| From | To | Result |
| --- | --- | --- |
| Student | Library PC, same VLAN in another building | Reached |
| Student | Faculty PC | Reached |
| Student | Admin PC | Blocked |
| Student | `campus.local` website | Opened |
| Student | Internet server, by name | Reached |
| Student | SSH to CORE | Refused |
| Admin | Student PC | Reached |
| Admin | Hostel resident PC | Reached |
| Admin | SSH to the hostel switch | Password prompt |
| Resident | Admin PC | Blocked |
| Resident | Campus server, by name | Reached |
| Guest | Hostel resident PC | Blocked |
| Guest | Campus website | Blocked |
| Guest | Internet website | Opened |

## Check the design

Needs only Python 3.10 or newer:

```bash
python check_network.py
python -m unittest
```

The checker reads the configurations, looks for mistakes such as mismatched
trunks or duplicate addresses, and traces 26 kinds of traffic listed in
[`policy.json`](policy.json) in both directions. The unit tests break the
configurations in 14 ways and confirm that each fault is noticed.

It models only the features used here. It is not a replacement for testing in
Packet Tracer.

## Limitations

- The links between buildings have no backup, so one failed cable cuts off a building.
- The password `CampusLab1` is public. Use it only in the simulation.
- The ISP is one router and one server standing in for the internet.

## License

[MIT](LICENSE)
