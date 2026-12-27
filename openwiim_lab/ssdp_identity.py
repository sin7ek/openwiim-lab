"""Temporary IPv4 SSDP responder for the own-identity read-only lab endpoint.

Run alongside identity_advertise --app-probe. No NOTIFY, vendor identity,
device control, or responses to clients outside the explicitly allowed IP.
"""
import argparse
import ipaddress
import socket
import time
from datetime import datetime, timezone
from email.utils import format_datetime

from .identity_advertise import udn, RENDER_NS

GROUP = "239.255.255.250"
PORT = 1900
MEDIA_RENDERER = "urn:schemas-upnp-org:device:MediaRenderer:1"
MAX_REQUEST = 2048
MAX_REPLIES = 128
CACHE_SECONDS = 30


def addresses(local, peer):
    local, peer = map(ipaddress.IPv4Address, (local, peer))
    private_lans = tuple(map(ipaddress.IPv4Network, (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    if local == peer or any(not any(ip in net for net in private_lans)
                            for ip in (local, peer)):
        raise ValueError("Use distinct private LAN IPv4 addresses.")
    return str(local), str(peer)


def parse_search(data):
    """Return ST only for a bounded, well-formed multicast discovery request."""
    if len(data) > MAX_REQUEST or not data.endswith(b"\r\n\r\n"):
        return None
    try:
        lines = data.decode("ascii").split("\r\n")
    except UnicodeDecodeError:
        return None
    if lines[0].upper() != "M-SEARCH * HTTP/1.1":
        return None
    headers = {}
    for line in lines[1:-2]:
        key, sep, value = line.partition(":")
        key = key.strip().lower()
        if not sep or not key or key in headers or any(ord(c) < 32 or ord(c) > 126 for c in line):
            return None
        headers[key] = value.strip()
    if (headers.get("host") != f"{GROUP}:{PORT}"
            or headers.get("man", "").lower() != '"ssdp:discover"'
            or headers.get("mx", "") not in ("1", "2", "3", "4", "5")):
        return None
    return headers.get("st") or None


def targets(search, identifier):
    advertised = ("upnp:rootdevice", identifier, MEDIA_RENDERER, RENDER_NS)
    if search is None:
        return ()
    if search.lower() == "ssdp:all":
        return advertised
    return tuple(t for t in advertised if t.lower() == search.lower())


def response(target, identifier, local, port):
    usn = identifier if target == identifier else f"{identifier}::{target}"
    return ("HTTP/1.1 200 OK\r\n"
            f"CACHE-CONTROL: max-age={CACHE_SECONDS}\r\n"
            f"DATE: {format_datetime(datetime.now(timezone.utc), usegmt=True)}\r\n"
            "EXT:\r\n"
            f"LOCATION: http://{local}:{port}/description.xml\r\n"
            "SERVER: OpenSurround/0.1 UPnP/1.0 OpenSurround-Lab/0.1\r\n"
            f"ST: {target}\r\nUSN: {usn}\r\n\r\n").encode("ascii")


def reply_targets(data, source, allowed, identifier):
    if source[0] != allowed or not 1 <= source[1] <= 65535:
        return ()
    return targets(parse_search(data), identifier)


def serve(local, peer, identifier, port, seconds):
    # Linux: bind the group address, not every unicast interface on port 1900.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((GROUP, PORT))
        listener.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                            socket.inet_aton(GROUP) + socket.inet_aton(local))
        # Explicit source IP; ephemeral UDP source port. Never spoof or multicast replies.
        sender.bind((local, 0))
        deadline = time.monotonic() + seconds
        last = {}
        count = 0
        print("Temporary SSDP probe ready; one authorized peer; no NOTIFY.", flush=True)
        while count < MAX_REPLIES and time.monotonic() < deadline:
            listener.settimeout(min(0.5, max(0.001, deadline - time.monotonic())))
            try:
                data, source = listener.recvfrom(MAX_REQUEST + 1)
            except TimeoutError:
                continue
            if source[0] != peer:
                continue
            found = reply_targets(data, source, peer, identifier)
            if not found:
                print("SSDP authorized peer: unsupported or malformed search", flush=True)
                continue
            for target in found:
                now = time.monotonic()
                if count >= MAX_REPLIES or now >= deadline:
                    break
                if now - last.get(target, -10.0) < 1:
                    continue
                sender.sendto(response(target, identifier, local, port), source)
                last[target] = now
                count += 1
                print("SSDP authorized peer: reply ST=" + (
                    "own-uuid" if target == identifier else target), flush=True)
        print(f"SSDP probe finished; responses={count}.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True)
    parser.add_argument("--phone", required=True)
    parser.add_argument("--id", required=True, help="Same own lab ID as HTTP probe")
    parser.add_argument("--port", type=int, default=59152)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args()
    try:
        local, peer = addresses(args.bind, args.phone)
        identifier = udn(args.id)
        if not 1024 <= args.port <= 65535 or not 1 <= args.seconds <= 300:
            raise ValueError("Use port 1024–65535 and duration 1–300 seconds.")
        serve(local, peer, identifier, args.port, args.seconds)
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as error:
        parser.exit(1, f"SSDP probe: {error}\n")


if __name__ == "__main__":
    main()
