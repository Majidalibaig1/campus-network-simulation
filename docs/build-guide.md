# Building the network in Packet Tracer

Allow about an hour. You need Cisco Packet Tracer 8 or newer, free with a
[Cisco Networking Academy](https://www.netacad.com/) account.

## 1. Place the devices

| Name | Packet Tracer model |
| --- | --- |
| EDGE, HOSTEL-R, ISP | Router 2911 |
| CORE | Multilayer switch 3560-24PS |
| ASW-ACADEMIC, ASW-ADMIN, ASW-HOSTEL | Switch 2960-24TT |
| PC-STUDENT, PC-FACULTY, PC-ADMIN, PC-LIBRARY, PC-RESIDENT | PC |
| LAPTOP-GUEST | Laptop |
| SRV-CAMPUS, SRV-INTERNET | Server |

## 2. Connect the cables

Choose the exact ports. The "automatic" cable picks its own ports, which will
not match the configurations.

| From | Port | To | Port | Cable |
| --- | --- | --- | --- | --- |
| ISP | G0/1 | EDGE | G0/1 | Crossover |
| EDGE | G0/0 | CORE | F0/1 | Straight-through |
| EDGE | G0/2 | HOSTEL-R | G0/1 | Crossover |
| CORE | F0/2 | ASW-ACADEMIC | F0/3 | Crossover |
| CORE | F0/3 | ASW-ADMIN | F0/4 | Crossover |
| HOSTEL-R | G0/0 | ASW-HOSTEL | F0/1 | Straight-through |
| PC-STUDENT | F0 | ASW-ACADEMIC | F0/1 | Straight-through |
| PC-FACULTY | F0 | ASW-ACADEMIC | F0/2 | Straight-through |
| PC-ADMIN | F0 | ASW-ADMIN | F0/1 | Straight-through |
| SRV-CAMPUS | F0 | ASW-ADMIN | F0/2 | Straight-through |
| PC-LIBRARY | F0 | ASW-ADMIN | F0/3 | Straight-through |
| PC-RESIDENT | F0 | ASW-HOSTEL | F0/2 | Straight-through |
| LAPTOP-GUEST | F0 | ASW-HOSTEL | F0/3 | Straight-through |
| SRV-INTERNET | F0 | ISP | G0/0 | Crossover |

Optional: put an access point on ASW-HOSTEL F0/3 and connect the laptop by Wi-Fi.

## 3. Configure the routers and switches

For each device, using its file in `configs/`:

1. Open the device and choose the **CLI** tab.
2. If a router asks about the initial configuration dialog, type `no`.
3. Press Enter until you see a prompt such as `Router>`.
4. Copy the whole file and use the **Paste** button.
5. Look for lines starting with `%` or marked with `^`, which mean a command
   was rejected.

Start with ISP and EDGE, then CORE and HOSTEL-R, then the access switches.
Messages about native VLAN mismatch are normal until both ends are configured.

## 4. Configure the servers

**SRV-CAMPUS:** Desktop > IP Configuration > Static

- Address `10.10.40.10`, mask `255.255.255.0`, gateway `10.10.40.1`, DNS `10.10.40.10`
- Services > HTTP: On
- Services > DNS: On, then add these A records:
  - `campus.local` is `10.10.40.10`
  - `www.example.com` is `198.51.100.10`

**SRV-INTERNET:** Desktop > IP Configuration > Static

- Address `198.51.100.10`, mask `255.255.255.0`, gateway `198.51.100.1`
- Services > HTTP: On

## 5. Configure the PCs

On every PC and the laptop: Desktop > IP Configuration > **DHCP**. If it fails,
wait a minute for the links to turn green, then try again.

## 6. Test it

| On | Do this | Expected |
| --- | --- | --- |
| PC-STUDENT | Ping PC-LIBRARY | Works |
| PC-STUDENT | Ping PC-FACULTY | Works |
| PC-STUDENT | Browser: `http://campus.local` | Page opens |
| PC-STUDENT | Browser: `http://www.example.com` | Page opens |
| PC-STUDENT | Ping PC-ADMIN | Destination host unreachable |
| PC-ADMIN | Ping PC-STUDENT | Works |
| PC-ADMIN | `ssh -l admin 10.20.99.11` | Password prompt |
| PC-STUDENT | `ssh -l admin 10.10.10.1` | Refused |
| LAPTOP-GUEST | Browser: `http://www.example.com` | Page opens |
| LAPTOP-GUEST | Browser: `http://campus.local` | Fails |

The first ping to a new address often loses one or two replies. Run it again.

Useful commands:

| Command | Device | Shows |
| --- | --- | --- |
| `show ip ospf neighbor` | EDGE | Two neighbours, both `FULL` |
| `show ip route` | CORE | `O` routes to `10.20.x.0` and an `O*E2` default route |
| `show interfaces trunk` | CORE | VLANs on each trunk |
| `show ip dhcp binding` | CORE | Addresses given to PCs |
| `show access-lists` | CORE | How often each rule matched |
| `show ip nat translations` | EDGE | Internet connections (open a web page first) |

## 7. Save

Press Ctrl+S. A finished copy is already in the project folder as
`campus-network.pkt`, so give yours another name to keep both.
