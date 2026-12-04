# Network

Network tools for the CardputerZero, on flipkit. Launcher name **Network**
(package `flipnet`).

- **Wi-Fi:** nearby networks (nmcli) with signal, channel, band and security,
  plus the current connection's IP, gateway, DNS and signal.
- **Ping:** live latency graph, loss, min/avg/max.
- **LAN devices:** neighbour table plus a quick ping sweep of the current
  subnet. Only scan networks you own or may scan; the app asks first on
  networks that look like they aren't a home LAN.
- **Port check:** TCP connect test, with common-port presets.
- **Speed test:** download throughput with a small data cap, shown on screen.
- **Info:** interfaces, MAC addresses, public IP (on request).

Standard library and Debian's own tools only.

```
cd src && python3 -m flipnet --preview ../preview      # Mac previews
./deploy.sh                                            # check, package on the device, install
```
