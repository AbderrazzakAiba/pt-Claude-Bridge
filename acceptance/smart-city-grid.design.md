# Acceptance lab: Smart City & Smart Grid (Intero TP, Networks for IoT)

Source: `TP_IOT_NETWORK(Intero)-1.pdf` (University of El Oued, M2 IoT & Cyber Security, 2025–2026).
Design approved by the user on 2026-11-20. This is the phase 3 acceptance target: the tool must
build it from `acceptance/smart-city-grid.lab.yaml` into an empty PT 9 file.

## Requirements from the statement

- Manual global unicast IPv6 in EUI-64 format derived from the device MAC address.
- A different IPv6 prefix per network.
- GigabitEthernet links only.
- Each IoT network reaches the control network through its own ISP cloud.
- IoT devices of both networks are monitored/controlled remotely through HTTP-based registration on
  two IoT servers (City IoT Server, Grid IoT Server) and dedicated end-user devices.
- IoT controllers act through programming scripts.

## Topology

```
[Smart City LAN]                    [Control Network]                    [Smart Grid LAN]
Parking-MCU ─┐                      City-IoT-Server ─┐                   ┌─ Grid-MCU
Traffic-SBC ─┤                      Grid-IoT-Server ─┤                   │
Webcam ──────┼─ City-SW ─ City-R ─ ISP-City(Cloud) ─ Core-R ─ Ctrl-SW ─┤  ISP-Grid(Cloud) ─ Grid-R ─ Grid-SW
             │                                              Admin-PC ───┤
                                                            Laptop ─────┘
```

- Routers: 3 × 2911 (City-R, Grid-R, Core-R); Core-R gets a module for a 4th Gigabit port if needed.
- ISP clouds: 2 × Cloud-PT with Gigabit modules (`PT-CLOUD-NM-1CGE`), Ethernet pass-through.
- Switches: 3650-24PS (all Gigabit) + `AC-POWER-SUPPLY`.
- Wired IoT devices use `PT-IOT-NM-1CGE` (Gigabit) instead of their default NIC.

## Smart systems

| System | Devices | Script logic |
|---|---|---|
| Smart Parking | 2 × Metal Sensor, 2 × RGB LED (one per space), Parking-MCU (MCU-PT), Old Car | metal detected → space LED red, else green |
| Smart Traffic | Street Lamp, Webcam, Photo Sensor, Traffic-SBC (SBC-PT) | lamp on when the webcam sees a car AND light level is low, else off |
| Smart Grid | Solar Panel, Wind Turbine, 2 × Power Meter, Battery, Grid-MCU (MCU-PT) | read both meters, charge the battery from the higher-producing source |

## Addressing (IPv6, EUI-64)

| Network | Prefix |
|---|---|
| Smart City LAN | 2001:DB8:C1::/64 |
| Smart Grid LAN | 2001:DB8:A1::/64 |
| Control Network | 2001:DB8:F1::/64 |
| ISP links | 2001:DB8:E1::/64 (city), 2001:DB8:E2::/64 (grid) |

- Routers: `ipv6 address <prefix> eui-64`, link-local `FE80::1` per LAN interface (gateway).
- End devices: the tool reads each device MAC and sets prefix + EUI-64 interface id manually.
- Routing: OSPFv3 between the three routers.

## Remote control

City devices and controllers register on City-IoT-Server, grid devices on Grid-IoT-Server (HTTP).
Admin-PC and Laptop open each server's web page to monitor and control.

## Risks to discover first (phase 3, Task 1)

1. Cloud-PT Ethernet pass-through configuration and IPv6 through it.
2. IoT Server registration over IPv6 (if PT does not support it: report to the user, who decides).
3. custom I/O connector names (read from the smart-home TP).
4. How PT models the smart grid (which thing reports production, how switching is done).
