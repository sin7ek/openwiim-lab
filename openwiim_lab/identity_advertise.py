"""Experimental own-identity HTTP description and optional mDNS advertisement.

Metadata and optional read-only app discovery status: no UPnP control,
HTTPS API, WMRM or audio implementation.
"""
import argparse
import ipaddress
import json
import re
import subprocess
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "urn:schemas-upnp-org:device-1-0"
ID_RE = re.compile(r"[0-9A-Fa-f]{24}")
MAC_RE = re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
INTERFACE_RE = re.compile(r"[A-Za-z0-9_.-]{1,15}")


def udn(lab_id):
    if not ID_RE.fullmatch(lab_id):
        raise ValueError("Lab ID must be 24 hexadecimal characters.")
    return "uuid:" + str(uuid.UUID(hex=lab_id + lab_id[:8])).upper()


def description(name, lab_id):
    if not 1 <= len(name) <= 48 or name.startswith("-") or any(ord(c) < 32 for c in name):
        raise ValueError("Use a nonempty display name of at most 48 characters.")
    identifier = udn(lab_id)
    ET.register_namespace("", NS)
    root = ET.Element(f"{{{NS}}}root")
    spec = ET.SubElement(root, f"{{{NS}}}specVersion")
    ET.SubElement(spec, f"{{{NS}}}major").text = "1"
    ET.SubElement(spec, f"{{{NS}}}minor").text = "0"
    device = ET.SubElement(root, f"{{{NS}}}device")
    fields = {
        "deviceType": "urn:schemas-upnp-org:device:MediaRenderer:1",
        "friendlyName": name,
        "manufacturer": "OpenSurround",
        "modelName": "OpenSurround Lab Metadata Probe",
        "modelDescription": "Experimental identity-only endpoint; no playback",
        "UDN": identifier,
        "uuid": lab_id.upper(),
    }
    for k, v in fields.items():
        ET.SubElement(device, f"{{{NS}}}{k}").text = v
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def advertisement(name, lab_id, mac, boot_id, port):
    if not MAC_RE.fullmatch(mac):
        raise ValueError("Invalid local interface MAC.")
    return ["avahi-publish-service", name, "_linkplay._tcp", str(port),
            "bootid="+str(uuid.UUID(boot_id)), "upnp=1.0.0",
            "MAC="+mac.upper(), "uuid="+udn(lab_id)]


def app_status(name, lab_id, mac, local):
    """Own experimental identity; never claim WiiM firmware or playback."""
    return {
        "/httpapi.asp?command=getStatusEx": {
            "DeviceName": name, "GroupName": name, "uuid": lab_id.upper(),
            "upnp_uuid": udn(lab_id), "MAC": mac.upper(),
            "firmware": "OpenSurround-Lab", "project": "OpenSurround_Lab",
            "eth0": str(local), "group": "0",
        },
        "/httpapi.asp?command=getPlayerStatus": {
            "type": "0", "status": "stop", "mode": "0", "vol": "0", "mute": "1",
        },
        "/httpapi.asp?command=multiroom:getSlaveList": {
            "slaves": 0, "group_type": -1, "surround": 0,
        },
    }


def handler_factory(body, allowed, receiver, statuses=None):
    statuses = statuses or {}

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def reply(self, body_allowed):
            # Nothing beyond this harmless metadata is implemented.
            if self.client_address[0] not in allowed:
                self.send_error(403)
                return
            if self.path == "/description.xml":
                content, kind = body, "application/xml; charset=utf-8"
            elif self.path in statuses:
                content = json.dumps(statuses[self.path]).encode("utf-8")
                kind = "application/json; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            if body_allowed:
                self.wfile.write(content)

        def do_GET(self):
            self.reply(True)

        def do_HEAD(self):
            self.reply(False)

        def log_message(self, fmt, *args):
            # Avoid printing arbitrary remote paths and headers.
            peer = self.client_address[0]
            route = ("description" if self.path == "/description.xml" else
                     self.path.split("=", 1)[1] if self.path in statuses else "other")
            print("HTTP request from", "authorized peer" if peer == receiver else
                  "local validation" if peer in allowed else "other peer",
                  "route=" + route, flush=True)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True, help="Local lab IPv4 address")
    parser.add_argument("--receiver", required=True, help="Authorized spare receiver or phone IPv4 address")
    parser.add_argument("--id", required=True, help="Own unused 24-hex lab identifier")
    parser.add_argument("--interface", required=True, help="Local LAN interface for MAC metadata")
    parser.add_argument("--name", default="OpenSurround-Lab")
    parser.add_argument("--port", type=int, default=59152)
    parser.add_argument("--advertise", action="store_true", help="Temporarily publish metadata through local Avahi")
    parser.add_argument("--app-probe", action="store_true", help="Expose only three static read-only status responses to the authorized peer; no playback")
    args = parser.parse_args()
    publisher = None
    try:
        local = ipaddress.IPv4Address(args.bind)
        remote = ipaddress.IPv4Address(args.receiver)
        if not (local.is_private and remote.is_private) or local.is_unspecified or local.is_loopback or local.is_multicast:
            raise ValueError("Use specific private LAN addresses.")
        if local == remote or remote.is_loopback or remote.is_unspecified or remote.is_multicast:
            raise ValueError("Choose a distinct private receiver address.")
        if not 1024 <= args.port <= 65535:
            raise ValueError("Use an unprivileged TCP port.")
        if not INTERFACE_RE.fullmatch(args.interface):
            raise ValueError("Invalid interface name.")
        body = description(args.name,args.id)
        mac = Path("/sys/class/net",args.interface,"address").read_text().strip()
        cmd = advertisement(args.name,args.id,mac,str(uuid.uuid4()),args.port)
        statuses = app_status(args.name, args.id, mac, local) if args.app_probe else {}
        with HTTPServer((str(local),args.port),handler_factory(body,{str(local),str(remote)},str(remote),statuses)) as server:
            if args.advertise:
                publisher = subprocess.Popen(cmd)
                print("Temporary mDNS advertisement; no security capability claimed.",flush=True)
            print("Read-only app probe ready." if args.app_probe else "Metadata-only HTTP endpoint ready.", "Ctrl+C to stop.",flush=True)
            server.timeout = 1
            while publisher is None or publisher.poll() is None:
                server.handle_request()
            raise RuntimeError("Avahi publication exited.")
    except KeyboardInterrupt:
        pass
    except (OSError,ValueError,RuntimeError) as error:
        parser.exit(1,f"Identity probe: {error}\n")
    finally:
        if publisher is not None and publisher.poll() is None:
            publisher.terminate()
            try:
                publisher.wait(timeout=3)
            except subprocess.TimeoutExpired:
                publisher.kill()
                publisher.wait()


if __name__ == "__main__":
    main()
