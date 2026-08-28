import ipaddress

from photo3d_server.bonjour import BonjourAdvertiser, local_ip, local_ipv4_addresses, service_hostname, service_info
from photo3d_server.__main__ import build_parser


def test_local_ip_is_ipv4():
    ipaddress.IPv4Address(local_ip())


def test_service_info_shape():
    info = service_info("MacBook", 8765, ["192.168.1.10"], {"root": "/Volumes/SSD/Photo3D", "version": "0.1.0"})
    assert info.type == "_photo3d._tcp.local."
    assert info.name == "MacBook._photo3d._tcp.local."
    assert info.port == 8765
    assert info.parsed_addresses() == ["192.168.1.10"]
    assert info.properties[b"root"] == b"/Volumes/SSD/Photo3D"
    assert info.server == "macbook-photo3d.local."


def test_service_hostname_is_slugged():
    assert service_hostname("MacBook-Pro di enzo") == "macbook-pro-di-enzo-photo3d.local."
    assert service_hostname("***") == "mac-photo3d.local."


def test_cli_defaults():
    args = build_parser().parse_args([])
    assert args.port == 8765 and args.root is None and args.no_bonjour is False


def test_cli_root_and_port():
    args = build_parser().parse_args(["--root", "/Volumes/X/Photo3D", "--port", "9000"])
    assert args.root == "/Volumes/X/Photo3D" and args.port == 9000


IFCONFIG = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 172.16.13.84 netmask 0xffff0000 broadcast 172.16.255.255
en7: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 172.20.10.2 netmask 0xfffffff0 broadcast 172.20.10.15
en8: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 169.254.33.1 netmask 0xffff0000 broadcast 169.254.255.255
"""


def test_local_ipv4_addresses_skips_loopback_and_link_local():
    assert local_ipv4_addresses(IFCONFIG) == ["172.16.13.84", "172.20.10.2"]


def test_local_ipv4_addresses_puts_primary_first():
    assert local_ipv4_addresses(IFCONFIG, primary="172.20.10.2") == ["172.20.10.2", "172.16.13.84"]


def test_local_ipv4_addresses_falls_back_to_primary():
    assert local_ipv4_addresses("", primary="10.0.0.5") == ["10.0.0.5"]


def test_service_info_advertises_every_address():
    info = service_info("MacBook", 8765, ["172.16.13.84", "172.20.10.2"], {"root": "/x"})
    assert set(info.parsed_addresses()) == {"172.16.13.84", "172.20.10.2"}


def test_advertiser_puts_addresses_in_txt(monkeypatch):
    monkeypatch.setattr("photo3d_server.bonjour.local_ipv4_addresses", lambda primary=None: ["172.16.13.84", "172.20.10.2"])
    monkeypatch.setattr("photo3d_server.bonjour.local_ip", lambda: "172.16.13.84")

    class FakeZeroconf:
        def __init__(self):
            self.registered = None

        def register_service(self, info, **kwargs):
            self.registered = info

        def unregister_service(self, info):
            pass

        def close(self):
            pass

    monkeypatch.setattr("photo3d_server.bonjour.Zeroconf", FakeZeroconf)
    adv = BonjourAdvertiser("Mac", 8765, {"root": "/x", "version": "0.1.0"}).start()
    info = adv._zc.registered
    assert info.properties[b"addrs"] == b"172.16.13.84,172.20.10.2"
    assert info.properties[b"root"] == b"/x"
    assert info.properties[b"port"] == b"8765"
    adv.stop()


def test_register_allows_name_change(monkeypatch):
    """Se il nome è già preso (due server accesi) zeroconf deve rinominare, non far cadere tutto."""
    monkeypatch.setattr("photo3d_server.bonjour.local_ipv4_addresses", lambda primary=None: ["10.0.0.1"])
    monkeypatch.setattr("photo3d_server.bonjour.local_ip", lambda: "10.0.0.1")
    seen = {}

    class FakeZeroconf:
        def register_service(self, info, **kwargs):
            seen.update(kwargs)
            seen["info"] = info

        def unregister_service(self, info):
            pass

        def close(self):
            pass

    monkeypatch.setattr("photo3d_server.bonjour.Zeroconf", FakeZeroconf)
    BonjourAdvertiser("Mac", 8765, {"root": "/x"}).start()
    assert seen.get("allow_name_change") is True


def test_server_survives_bonjour_failure(monkeypatch, tmp_path, capsys):
    """Bonjour che non parte non deve impedire l'uso del server via indirizzo IP."""
    from photo3d_server import __main__ as main_mod

    class Boom:
        def __init__(self, *a, **k):
            pass

        def start(self):
            raise RuntimeError("nome già in uso")

    monkeypatch.setattr(main_mod, "BonjourAdvertiser", Boom)
    started = {}
    monkeypatch.setattr(main_mod.uvicorn, "run", lambda app, **kw: started.update(kw))
    monkeypatch.setattr(main_mod, "ProcessingQueue", lambda *a, **k: type("Q", (), {"start": lambda s: None, "stop": lambda s: None})())
    assert main_mod.main(["--root", str(tmp_path), "--port", "8799"]) == 0
    assert started.get("port") == 8799
    assert "bonjour" in capsys.readouterr().out.lower()
