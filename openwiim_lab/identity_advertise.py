"""Experimental own-identity HTTP description and optional mDNS advertisement.

Metadata and optional read-only discovery status / one UPnP SOAP getter.
No device-changing control, HTTPS API, WMRM or audio implementation.
"""
import argparse
import ipaddress
import json
import re
import socket
import threading
import subprocess
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree as ET

NS = "urn:schemas-upnp-org:device-1-0"
SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
RENDER_NS = "urn:schemas-upnp-org:service:RenderingControl:1"
CONTROL_ACTION = RENDER_NS + "#GetControlDeviceInfo"
CONTROL_PATH = "/upnp/control/rendercontrol1"
SCPD_PATH = "/upnp/rendercontrolSCPD.xml"
CONTROL_FIELDS = (
    ("MultiType", "MultiRoomType", "ui4"),
    ("PlayMode", "PlayMode", "ui4"),
    ("Router", "Router", "string"),
    ("Ssid", "Ssid", "string"),
    ("SlaveMask", "SlaveMask", "ui4"),
    ("CurrentVolume", "Volume", "ui2"),
    ("CurrentMute", "Mute", "boolean"),
    ("CurrentChannel", "Channel", "ui4"),
    ("SlaveList", "SlaveList", "string"),
    ("Status", "Status", "string"),
)
ID_RE = re.compile(r"[0-9A-Fa-f]{24}")
MAC_RE = re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
INTERFACE_RE = re.compile(r"[A-Za-z0-9_.-]{1,15}")


def udn(lab_id):
    if not ID_RE.fullmatch(lab_id):
        raise ValueError("Lab ID must be 24 hexadecimal characters.")
    return "uuid:" + str(uuid.UUID(hex=lab_id + lab_id[:8])).upper()


def description(name, lab_id, app_probe=False):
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
    if app_probe:
        services = ET.SubElement(device, f"{{{NS}}}serviceList")
        service = ET.SubElement(services, f"{{{NS}}}service")
        for key, value in {
            "serviceType": RENDER_NS,
            "serviceId": "urn:upnp-org:serviceId:RenderingControl",
            "SCPDURL": SCPD_PATH, "controlURL": CONTROL_PATH,
            "eventSubURL": "",
        }.items():
            ET.SubElement(service, f"{{{NS}}}{key}").text = value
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


def control_scpd():
    root = ET.Element("scpd", {"xmlns": "urn:schemas-upnp-org:service-1-0"})
    spec = ET.SubElement(root, "specVersion")
    ET.SubElement(spec, "major").text = "1"
    ET.SubElement(spec, "minor").text = "0"
    action = ET.SubElement(ET.SubElement(root, "actionList"), "action")
    ET.SubElement(action, "name").text = "GetControlDeviceInfo"
    args = ET.SubElement(action, "argumentList")
    table = ET.SubElement(root, "serviceStateTable")
    for name, state, dtype, direction in (
        ("InstanceID", "A_ARG_TYPE_InstanceID", "ui4", "in"),
        *((n, s, t, "out") for n, s, t in CONTROL_FIELDS),
    ):
        arg = ET.SubElement(args, "argument")
        ET.SubElement(arg, "name").text = name
        ET.SubElement(arg, "direction").text = direction
        ET.SubElement(arg, "relatedStateVariable").text = state
        var = ET.SubElement(table, "stateVariable", {"sendEvents": "no"})
        ET.SubElement(var, "name").text = state
        ET.SubElement(var, "dataType").text = dtype
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def valid_control_request(data):
    if b"<!" in data or b"\x00" in data:
        return False
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, ValueError):
        return False
    if root.tag != f"{{{SOAP_NS}}}Envelope":
        return False
    bodies = root.findall(f"{{{SOAP_NS}}}Body")
    if len(bodies) != 1 or len(bodies[0]) != 1:
        return False
    action = bodies[0][0]
    if action.tag != f"{{{RENDER_NS}}}GetControlDeviceInfo" or len(action) != 1:
        return False
    arg = action[0]
    return (arg.tag in ("InstanceID", f"{{{RENDER_NS}}}InstanceID")
            and len(arg) == 0 and (arg.text or "").strip() == "0")


def control_response(statuses):
    ET.register_namespace("s", SOAP_NS)
    ET.register_namespace("u", RENDER_NS)
    root = ET.Element(f"{{{SOAP_NS}}}Envelope", {f"{{{SOAP_NS}}}encodingStyle": "http://schemas.xmlsoap.org/soap/encoding/"})
    action = ET.SubElement(ET.SubElement(root, f"{{{SOAP_NS}}}Body"), f"{{{RENDER_NS}}}GetControlDeviceInfoResponse")
    player = statuses["/httpapi.asp?command=getPlayerStatus"]
    values = ("1", player["mode"], "", "", "0", player["vol"], player["mute"], "0",
              json.dumps(statuses["/httpapi.asp?command=multiroom:getSlaveList"]),
              json.dumps(statuses["/httpapi.asp?command=getStatusEx"]))
    for (name, _, _), value in zip(CONTROL_FIELDS, values):
        ET.SubElement(action, name).text = value
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class BoundedHTTPServer(ThreadingHTTPServer):
    """Bound concurrent sockets so idle discovery clients cannot stall all requests."""
    daemon_threads = True

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def route_hint(target):
    """Bounded route-only diagnostic, with query data and suspicious segments omitted."""
    try:
        path = urlsplit(target).path
    except ValueError:
        return "[unparsed]"
    if not path.startswith("/") or len(path) > 160:
        return "[unparsed]"
    parts = path.split("/")
    return "/".join(
        part if re.fullmatch(r"[A-Za-z._-]{0,40}", part) and part not in (".", "..")
        else "[redacted]" for part in parts)


def parsed_target(target):
    """Origin-form only, bounded query parse; no state-changing routes."""
    if len(target) > 2048 or not target.startswith("/") or target.startswith("//"):
        return "", None
    try:
        parts = urlsplit(target)
        if parts.scheme or parts.netloc or parts.fragment:
            return "", None
        query = parse_qs(parts.query, keep_blank_values=True, max_num_fields=16)
    except ValueError:
        return "", None
    commands = query.get("command", [])
    return parts.path, commands[0] if len(commands) == 1 else None


def read_only_route(target, statuses):
    path, command = parsed_target(target)
    if path == "/description.xml":
        return path
    if path == "/httpapi.asp" and command is not None:
        key = path + "?command=" + command
        if key in statuses:
            return key
    return None


def command_hint(target):
    path, cmd = parsed_target(target)
    if path != "/httpapi.asp":
        return ""
    if cmd and re.fullmatch(r"(?:multiroom:)?get[A-Za-z_]{1,48}", cmd):
        return " api=" + cmd
    return " api=[unknown-or-redacted]"


CONTROL_PATHS = {
    "/upnp/control/rendertransport1",
    "/upnp/control/renderconnmgr1",
    "/upnp/control/rendercontrol1",
    "/upnp/control/PlayQueue1",
    "/upnp/control/QPlay1",
}


def soap_hint(value):
    """Only log service/action identifiers, never full headers or SOAP bodies."""
    if not value or len(value) > 160:
        return "[missing-or-redacted]"
    match = re.fullmatch(
        r'"?urn:schemas-(?:upnp-org|wiimu-com|tencent-com):service:'
        r'(AVTransport|RenderingControl|ConnectionManager|PlayQueue|QPlay):[1-9][0-9]?'
        r'#([A-Za-z][A-Za-z0-9_]{0,47})"?', value.strip())
    if not match:
        return "[unrecognized]"
    return match.group(1) + "#" + match.group(2)


def handler_factory(body, allowed, receiver, statuses=None, authorized_peers=None):
    statuses = statuses or {}
    authorized_peers = {receiver} if authorized_peers is None else set(authorized_peers)

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def handle_one_request(self):
            if not getattr(self, "_peeked", False):
                self._peeked = True
                try:
                    prefix = self.connection.recv(3, socket.MSG_PEEK)
                except (TimeoutError, OSError):
                    self.close_connection = True
                    self.report("idle-or-disconnected")
                    return
                if prefix.startswith(b"\x16"):
                    self.close_connection = True
                    self.report("tls-on-http-port")
                    return
            super().handle_one_request()

        def reply(self, body_allowed):
            # Nothing beyond this harmless metadata is implemented.
            if self.client_address[0] not in allowed:
                self.send_error(403)
                return
            key = read_only_route(self.path, statuses)
            if key == "/description.xml":
                content, kind = body, "application/xml; charset=utf-8"
            elif statuses and parsed_target(self.path)[0] == SCPD_PATH:
                content, kind = control_scpd(), "application/xml; charset=utf-8"
            elif key in statuses:
                content = json.dumps(statuses[key]).encode("utf-8")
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

        def do_POST(self):
            self.close_connection = True
            if self.client_address[0] not in allowed:
                self.send_error(403)
                return
            if (not statuses or self.path != CONTROL_PATH
                    or self.headers.get("SOAPAction", "").strip().strip('"') != CONTROL_ACTION):
                self.send_error(501, "Probe supports only GetControlDeviceInfo")
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 4096 or self.headers.get("Transfer-Encoding"):
                    raise ValueError("Invalid request size")
                data = self.rfile.read(size)
                if len(data) != size or not valid_control_request(data):
                    raise ValueError("Invalid read-only request")
            except (OSError, ValueError):
                self.send_error(400)
                return
            content = control_response(statuses)
            self.send_response(200)
            self.send_header("Content-Type", 'text/xml; charset="utf-8"')
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def report(self, event, code=None):
            # Only authorized app-probe peers get a bounded path hint; never query values or headers.
            peer = self.client_address[0]
            path = getattr(self, "path", "")
            key = read_only_route(path, statuses)
            route = ("description" if key == "/description.xml" else
                     key.split("=", 1)[1] if key in statuses else
                     "httpapi-unknown" if path.startswith("/httpapi.asp") else
                     "upnp-other" if path.startswith("/upnp/") else
                     "other" if path else "not-parsed")
            detail = ""
            if statuses and peer in authorized_peers and path:
                method = getattr(self, "command", "")
                method = method if method in ("GET", "HEAD", "POST", "OPTIONS", "SUBSCRIBE", "UNSUBSCRIBE", "NOTIFY") else "OTHER"
                hint = path if path in CONTROL_PATHS else route_hint(path)
                detail = "method=" + method + " path=" + hint + command_hint(path)
                if method == "POST":
                    headers = getattr(self, "headers", {})
                    detail += " soap=" + soap_hint(headers.get("SOAPAction", ""))
            print("Discovery", "authorized peer" if peer in authorized_peers else
                  "local validation" if peer in allowed else "other peer",
                  "event=" + event, "route=" + route,
                  "status=" + str(code) if code is not None else "", detail, flush=True)

        def log_request(self, code="-", size="-"):
            self.report("http-response", code)

        def log_error(self, fmt, *args):
            self.report("http-error")

        def log_message(self, fmt, *args):
            self.report("http-message")

    return Handler


def subnet_peers(value, local):
    network = ipaddress.IPv4Network(value, strict=True)
    if (network.prefixlen < 24 or not network.is_private or network.is_loopback
            or network.is_link_local or network.is_multicast or local not in network):
        raise ValueError("Choose a private local /24 or narrower containing the bind address.")
    return set(network.hosts()) - {local}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True, help="Local lab IPv4 address")
    parser.add_argument("--receiver", required=True, help="Authorized spare receiver or phone IPv4 address")
    parser.add_argument("--allow-peer", action="append", default=[], help="Additional explicitly authorized private IPv4 client; repeatable")
    parser.add_argument("--allow-subnet", help="Opt in to a local private /24 or narrower containing the bind address; metadata only")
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
        peers = {remote, *(ipaddress.IPv4Address(x) for x in args.allow_peer)}
        if any(not p.is_private or p == local or p.is_loopback or p.is_unspecified or p.is_multicast for p in peers):
            raise ValueError("Choose distinct private client addresses.")
        if args.allow_subnet:
            peers.update(subnet_peers(args.allow_subnet, local))
        if not 1024 <= args.port <= 65535:
            raise ValueError("Use an unprivileged TCP port.")
        if not INTERFACE_RE.fullmatch(args.interface):
            raise ValueError("Invalid interface name.")
        body = description(args.name,args.id,args.app_probe)
        mac = Path("/sys/class/net",args.interface,"address").read_text().strip()
        cmd = advertisement(args.name,args.id,mac,str(uuid.uuid4()),args.port)
        statuses = app_status(args.name, args.id, mac, local) if args.app_probe else {}
        with BoundedHTTPServer((str(local),args.port),handler_factory(body,{str(local),*(str(p) for p in peers)},str(remote),statuses,{str(p) for p in peers})) as server:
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
