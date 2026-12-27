"""Local LAN transport. No redirect, proxy, DNS resolution or public IP probes."""
import asyncio
import ipaddress
import json
import re
import socket
import time
from urllib.parse import urlsplit, urljoin, quote_plus
from xml.etree import ElementTree as ET

import httpx

from .leadtime import GET_LEADTIME, normalize_leadtime

NETWORKS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
MAX_BODY = 1024 * 1024


def local_ip(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError as exc:
        raise ValueError("Enter a numeric private IPv4 address.") from exc
    if not any(ip in net for net in NETWORKS):
        raise ValueError("Only RFC1918 private IPv4 addresses are supported.")
    return str(ip)


def same_device_url(url, ip):
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or p.hostname != local_ip(ip) or p.username or p.password or p.fragment:
        raise ValueError("UPnP URL must refer to the same device IP.")
    return url


async def get_text(url, params=None):
    async with httpx.AsyncClient(verify=False, follow_redirects=False, trust_env=False,
                                 timeout=httpx.Timeout(3.0)) as client:
        async with asyncio.timeout(5):
            async with client.stream("GET", url, params=params) as response:
                body = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=16384):
                    body.extend(chunk)
                    if len(body) > MAX_BODY:
                        raise ValueError("Response exceeds 1 MiB.")
                return response.status_code, body.decode("utf-8", errors="replace")


def classify(status, raw):
    if not 200 <= status < 300:
        return "http_error", raw
    clean = raw.strip()
    if not clean:
        return "inconclusive", raw
    if clean.lower() in {"failed", "fail", "unknown command", "unsupported", "not supported", "error", "invalid command"}:
        return "rejected", raw
    try:
        data = json.loads(clean)
    except ValueError:
        return ("acknowledged" if clean.lower() == "ok" else "inconclusive"), raw
    if isinstance(data, dict):
        for key in ("error", "err", "result", "ret", "status"):
            value = data.get(key)
            if isinstance(value, str) and value.lower() in {"failed", "fail", "error", "unsupported", "unknown command"}:
                return "rejected", data
            if key in ("error", "err") and value not in (None, "", 0, "0", False):
                return "rejected", data
    return ("json" if isinstance(data, (dict, list)) else "inconclusive"), data


async def command(ip, scheme, name):
    ip = local_ip(ip)
    if scheme not in ("http", "https"):
        raise ValueError("Invalid protocol.")
    start = time.monotonic()
    report = {"ip": ip, "scheme": scheme, "command": name, "http_status": None, "data": None}
    try:
        url = f"{scheme}://{ip}/httpapi.asp"
        prefix = "multiroom:setcurrentnamegroup:"
        if name.startswith(prefix):
            # Match the app's literal prefix and encode the JSON suffix exactly once.
            status, raw = await get_text(url + "?command=" + prefix + quote_plus(name[len(prefix):]))
        else:
            status, raw = await get_text(url, {"command": name})
        outcome, data = classify(status, raw)
        if name == GET_LEADTIME and outcome not in ("http_error", "rejected"):
            try:
                normalize_leadtime(data)
            except ValueError:
                outcome = "inconclusive"
            else:
                outcome = "json"
        report.update(http_status=status, outcome=outcome, data=data)
    except (httpx.HTTPError, TimeoutError, ValueError) as exc:
        report.update(outcome="transport_error", data=str(exc) or type(exc).__name__)
    report["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    return report


async def save_profile_list(ip, scheme, payload):
    """Fixed raw POST for an explicit full-list append; no retries or redirects."""
    ip = local_ip(ip)
    if scheme not in ("http", "https"):
        raise ValueError("Invalid protocol.")
    prefix = "command=multiroom:savenamegrouplist:"
    body = (prefix + json.dumps(payload, separators=(",", ":"), ensure_ascii=True)).encode()
    if len(body) > MAX_BODY:
        raise ValueError("Profile save exceeds 1 MiB.")
    result = {"command": "multiroom:savenamegrouplist:", "http_status": None, "data": None}
    try:
        async with httpx.AsyncClient(verify=False, follow_redirects=False, trust_env=False,
                                     timeout=httpx.Timeout(5.0)) as client:
            async with asyncio.timeout(8):
                async with client.stream("POST", f"{scheme}://{ip}/httpapi.asp", content=body) as response:
                    raw = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=16384):
                        raw.extend(chunk)
                        if len(raw) > MAX_BODY:
                            raise ValueError("Response exceeds 1 MiB.")
                    outcome, data = classify(response.status_code, raw.decode("utf-8", errors="replace"))
                    result.update(http_status=response.status_code, outcome=outcome, data=data)
    except (httpx.HTTPError, TimeoutError, ValueError) as exc:
        result.update(outcome="transport_error", data=str(exc) or type(exc).__name__)
    return result


async def identify(ip):
    for scheme in ("https", "http"):
        r = await command(ip, scheme, "getStatusEx")
        d = r["data"]
        # Linkplay identity normally contains UUID, firmware and model/project/name.
        if r["outcome"] == "json" and isinstance(d, dict) and (
            d.get("uuid") or d.get("UUID") or
            (d.get("firmware") and (d.get("project") or d.get("DeviceName") or d.get("hardware")))
        ):
            return {"ip": ip, "scheme": scheme, "name": d.get("DeviceName") or d.get("deviceName") or d.get("name") or ip,
                    "model": d.get("model") or d.get("project") or d.get("hardware") or "",
                    "firmware": d.get("firmware") or d.get("version") or "",
                    "uuid": d.get("uuid") or d.get("UUID") or ""}
    return None


def ssdp_headers(packet):
    lines = packet.decode("utf-8", errors="replace").splitlines()
    if not lines or not lines[0].upper().startswith("HTTP/1.1 200"):
        return {}
    return {k.strip().lower(): v.strip() for line in lines[1:] if ":" in line
            for k, v in [line.split(":", 1)]}


def ssdp_search(duration=3):
    request = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
               'MAN: "ssdp:discover"\r\nMX: 2\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n')
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        sock.sendto(request.encode("ascii"), ("239.255.255.250", 1900))
        end = time.monotonic() + duration
        while time.monotonic() < end:
            sock.settimeout(max(0.01, end - time.monotonic()))
            try:
                packet, addr = sock.recvfrom(65535)
            except socket.timeout:
                break
            try:
                ip = local_ip(addr[0])
                loc = same_device_url(ssdp_headers(packet).get("location", ""), ip)
                found[ip] = loc
            except ValueError:
                continue
            if len(found) >= 64:
                break
    return found


async def discover():
    locations = await asyncio.to_thread(ssdp_search)
    sem = asyncio.Semaphore(4)

    async def probe(ip, location):
        async with sem:
            device = await identify(ip)
            if device:
                device["location"] = location
            return device
    found = await asyncio.gather(*(probe(ip, loc) for ip, loc in locations.items()))
    return [d for d in found if d]


def parse_xml(raw):
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("DTD and XML entities are not accepted.")
    return ET.fromstring(raw)


def field(node, name):
    return node.findtext(f"{{*}}{name}", default="")


def parse_services(raw, location, ip):
    root = parse_xml(raw)
    base = root.findtext("{*}URLBase") or location
    same_device_url(base, ip)
    services = []
    for node in root.findall(".//{*}service"):
        row = {"type": field(node, "serviceType"), "id": field(node, "serviceId")}
        for key in ("SCPDURL", "controlURL", "eventSubURL"):
            value = field(node, key)
            try:
                row[key] = same_device_url(urljoin(base, value), ip) if value else ""
            except ValueError:
                row[key] = ""
        services.append(row)
    return services[:48]


def parse_scpd(raw):
    root = parse_xml(raw)
    actions = []
    for node in root.findall(".//{*}action"):
        args = [{"name": field(a, "name"), "direction": field(a, "direction"), "variable": field(a, "relatedStateVariable")}
                for a in node.findall(".//{*}argument")]
        actions.append({"name": field(node, "name"), "arguments": args})
    variables = []
    for node in root.findall(".//{*}stateVariable"):
        variables.append({"name": field(node, "name"), "type": field(node, "dataType"),
                          "allowed": [a.text for a in node.findall(".//{*}allowedValue")]})
    return {"actions": actions, "variables": variables}


async def inspect_upnp(ip, location):
    status, raw = await get_text(same_device_url(location, ip))
    if status != 200:
        raise ValueError(f"Device description returned HTTP {status}.")
    services = parse_services(raw, location, ip)
    for service in services:
        if not service["SCPDURL"]:
            continue
        try:
            status, data = await get_text(service["SCPDURL"])
            if status != 200:
                raise ValueError(f"HTTP {status}")
            service.update(parse_scpd(data))
        except (httpx.HTTPError, TimeoutError, ValueError, ET.ParseError) as exc:
            service["error"] = str(exc)
    return services
