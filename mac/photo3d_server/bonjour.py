from __future__ import annotations

import re
import socket
import subprocess
from typing import Mapping, Optional, Sequence

from zeroconf import ServiceInfo, Zeroconf

from .config import SERVICE_TYPE


def local_ip() -> str:
    """IP della LAN (nessun pacchetto viene inviato: la connect UDP serve solo a scegliere l'interfaccia)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def local_ipv4_addresses(ifconfig_output: Optional[str] = None, primary: Optional[str] = None) -> list[str]:
    """Tutti gli IPv4 del Mac (Wi-Fi, hotspot USB dell'iPhone, Ethernet…), `primary` per primo.

    Annunciarli tutti permette all'app di raggiungere il server anche quando la rotta di
    default del Mac passa da un'altra interfaccia (es. Wi-Fi dell'hotel + iPhone via cavo).
    """
    if ifconfig_output is None:
        try:
            ifconfig_output = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            ifconfig_output = ""
    found: list[str] = []
    for match in re.finditer(r"^\s+inet (\d+\.\d+\.\d+\.\d+)", ifconfig_output, re.MULTILINE):
        ip = match.group(1)
        if ip.startswith(("127.", "169.254.")) or ip in found:
            continue
        found.append(ip)
    if primary and primary in found:
        found.remove(primary)
        found.insert(0, primary)
    if not found and primary:
        found = [primary]
    return found


def service_hostname(name: str) -> str:
    """Nome host mDNS dedicato al servizio: non collide con i record del Mac gestiti da mDNSResponder."""
    slug = re.sub(r"[^A-Za-z0-9-]+", "-", name).strip("-").lower() or "mac"
    return f"{slug}-photo3d.local."


def service_info(name: str, port: int, ips: Sequence[str], properties: Mapping[str, str]) -> ServiceInfo:
    return ServiceInfo(
        SERVICE_TYPE,
        f"{name}.{SERVICE_TYPE}",
        addresses=[socket.inet_aton(ip) for ip in ips],
        port=port,
        properties={k: v for k, v in properties.items()},
        server=service_hostname(name),
    )


class BonjourAdvertiser:
    def __init__(self, name: str, port: int, properties: Mapping[str, str], ip: Optional[str] = None):
        self.name = name
        self.port = port
        self.properties = dict(properties)
        self.ip = ip
        self._zc: Optional[Zeroconf] = None
        self._info: Optional[ServiceInfo] = None

    def start(self) -> "BonjourAdvertiser":
        ips = [self.ip] if self.ip else local_ipv4_addresses(primary=local_ip())
        # Gli IP anche nel TXT: l'app li prova direttamente, senza dipendere dalla risoluzione del nome host.
        properties = {**self.properties, "addrs": ",".join(ips), "port": str(self.port)}
        self._info = service_info(self.name, self.port, ips, properties)
        self._zc = Zeroconf()
        # allow_name_change: se un altro server usa già lo stesso nome, zeroconf ne sceglie uno libero
        self._zc.register_service(self._info, allow_name_change=True)
        return self

    def stop(self) -> None:
        if self._zc and self._info:
            try:
                self._zc.unregister_service(self._info)
            finally:
                self._zc.close()
        self._zc = None
        self._info = None
