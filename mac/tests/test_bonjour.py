import ipaddress

from photo3d_server.bonjour import local_ip, service_info
from photo3d_server.__main__ import build_parser


def test_local_ip_is_ipv4():
    ipaddress.IPv4Address(local_ip())


def test_service_info_shape():
    info = service_info("MacBook", 8765, "192.168.1.10", {"root": "/Volumes/SSD/Photo3D", "version": "0.1.0"})
    assert info.type == "_photo3d._tcp.local."
    assert info.name == "MacBook._photo3d._tcp.local."
    assert info.port == 8765
    assert info.parsed_addresses() == ["192.168.1.10"]
    assert info.properties[b"root"] == b"/Volumes/SSD/Photo3D"


def test_cli_defaults():
    args = build_parser().parse_args([])
    assert args.port == 8765 and args.root is None and args.no_bonjour is False


def test_cli_root_and_port():
    args = build_parser().parse_args(["--root", "/Volumes/X/Photo3D", "--port", "9000"])
    assert args.root == "/Volumes/X/Photo3D" and args.port == 9000
