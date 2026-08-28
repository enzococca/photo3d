from __future__ import annotations

import socket
from typing import Mapping, Optional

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


def service_info(name: str, port: int, ip: str, properties: Mapping[str, str]) -> ServiceInfo:
    hostname = socket.gethostname().split(".")[0]
    return ServiceInfo(
        SERVICE_TYPE,
        f"{name}.{SERVICE_TYPE}",
        addresses=[socket.inet_aton(ip)],
        port=port,
        properties={k: v for k, v in properties.items()},
        server=f"{hostname}.local.",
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
        ip = self.ip or local_ip()
        self._info = service_info(self.name, self.port, ip, self.properties)
        self._zc = Zeroconf()
        self._zc.register_service(self._info)
        return self

    def stop(self) -> None:
        if self._zc and self._info:
            try:
                self._zc.unregister_service(self._info)
            finally:
                self._zc.close()
        self._zc = None
        self._info = None
