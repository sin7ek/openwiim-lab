#!/usr/bin/env python3
"""OpenWiiM Lab: interactive evidence collector for mjcumming/wiim#296.

Python 3.11+, pywiim==3.0.19. Run on the LAN, with the TV idle.
No profile creation/deletion, no audio/source/volume writes, no automatic
uploads. The only possible HTTP write is activation of an existing profile,
once per confirmed experiment. Manual WiiM Home actions are prompted.
Output is an allowlisted, pseudonymized view of responses, not a byte-for-byte
capture. Raw responses are held only in memory. Review outputs before posting.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import http.client
import importlib.metadata
import ipaddress
import json
import logging
import re
import ssl
import sys
import tempfile
from unittest.mock import patch
import time
from pathlib import Path
from urllib.parse import quote_plus

VERSION = "1.0"
REQUIRED_PYW = "3.0.19"
SAVED = "multiroom:getnamegrouplist"
LIVE = "multiroom:getSlaveList"
STATUS = "getStatusEx"
PLAYER = "getPlayerStatus"
PREFIX = "multiroom:setcurrentnamegroup:"
PRIVATE = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
READS = {SAVED, LIVE, STATUS, PLAYER}
CONTEXT = ssl._create_unverified_context()  # device self-signed cert; only explicit LAN IPs


def local_ip(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in n for n in PRIVATE):
        raise ValueError("Use an explicit RFC1918 IPv4 address.")
    return str(ip)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,5}", value):
        return int(value)
    return None


def uid(obj):
    if not isinstance(obj, dict):
        return ""
    v = obj.get("uuid") or obj.get("UUID")
    return v.upper() if isinstance(v, str) else ""


def group_id(value):
    return value if isinstance(value, str) else None


def body(result):
    value = result.get("body")
    return value if result.get("http_status") == 200 and isinstance(value, dict) else {}


def raw_request(ip, command, payload=None):
    """Fixed HTTPS API; no redirects, proxy, retries, or arbitrary commands."""
    ip = local_ip(ip)
    if command in READS and payload is None:
        query = quote_plus(command)
    elif command == PREFIX and isinstance(payload, dict):
        query = PREFIX + quote_plus(json.dumps(payload, separators=(",", ":"), ensure_ascii=True))
    else:
        raise ValueError("Command not allowlisted.")
    t0 = time.monotonic()
    conn = http.client.HTTPSConnection(ip, 443, timeout=4, context=CONTEXT)
    out = {"http_status": None, "body": None}
    try:
        conn.request("GET", "/httpapi.asp?command=" + query, headers={"Connection": "close"})
        response = conn.getresponse()
        out["http_status"] = response.status
        data = response.read(1048577)
        if len(data) > 1048576:
            out["error"] = "response_too_large"
        else:
            raw = data.decode("utf-8", errors="replace").strip()
            try:
                out["body"] = json.loads(raw)
            except ValueError:
                out["body"] = raw
    except (OSError, http.client.HTTPException) as exc:
        # Never retain exception messages/URLs.
        out["error"] = type(exc).__name__
        out["no_response"] = out["http_status"] is None
    finally:
        conn.close()
    out["elapsed_ms"] = round((time.monotonic() - t0) * 1000)
    return out


class Redactor:
    """Fail closed: omit all unrecognized fields; mask all unrestricted text."""
    containers = {"grouplist", "slavelist", "slave_list", "body"}
    ids = {"uuid", "masteruuid", "slaveuuid", "udn", "deviceuuid"}
    ips = {"ip", "ipv4", "masterip", "slaveip", "ipaddress"}
    names = {"name", "devicename", "friendlyname", "mastername", "slavename"}
    serials = {"mac", "macaddress", "serial", "serialnumber", "sn", "ethmac", "wifimac"}
    groups = {"groupid", "currentgroupid"}
    nums = {"grouptype", "groupchannel", "channel", "surround", "slaves", "volume",
            "vol", "mute", "ch", "group", "mode", "status", "elapsedms", "httpstatus",
            "leadtime", "updatetime", "count", "result", "ret", "err", "error"}
    words = {"ok", "failed", "fail", "unknown command", "unsupported", "not supported",
             "error", "invalid command", "play", "playing", "pause", "paused", "stop",
             "stopped", "idle", "wifi", "spotify", "linein", "line-in", "optical", "hdmi",
             "earc", "arc", "bluetooth", "usb", "phono", "none", "unsupported_command"}
    text_fields = {"source", "input", "inputmode", "playstatus", "playstate", "outcome"}
    version_fields = {"firmware", "version", "wmrmversion", "mcuversion", "release"}
    model_fields = {"model", "modelname", "project", "hardware"}

    def __init__(self):
        self.labels = {}

    def label(self, kind, value):
        if value is None or value == "":
            return value
        if not isinstance(value, (str, int)):
            return "[redacted]"
        token = str(value).upper() if kind in {"UUID", "MAC"} else str(value)
        k = (kind, token)
        if k not in self.labels:
            n = sum(1 for x in self.labels if x[0] == kind) + 1
            self.labels[k] = f"{kind}_{n:02}"
        return self.labels[k]

    def clean(self, value, key="body"):
        k = key.replace("_", "").lower()
        if k in self.ids:
            return self.label("UUID", value)
        if k in self.ips:
            return self.label("IP", value)
        if k in self.names:
            return self.label("DEVICE_NAME", value)
        if k in self.serials:
            return self.label("MAC" if "mac" in k else "SERIAL", value)
        if k in self.groups:
            return self.label("PROFILE_ID", value)
        if k == "groupname":
            return self.label("PROFILE_NAME", value)
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, list) and key in self.containers:
            return [self.clean(x, "body") for x in value]
        if isinstance(value, dict) and key in self.containers:
            d = {}
            for field, part in value.items():
                fk = field.replace("_", "").lower()
                if (field in self.containers or fk in self.ids | self.ips | self.names |
                    self.serials | self.groups | self.nums | self.text_fields |
                    self.version_fields | self.model_fields | {"groupname", "noresponse"}):
                    d[field] = self.clean(part, field)
            return d
        if k in self.nums and number(value) is not None:
            return value
        if k in self.version_fields and isinstance(value, str) and re.fullmatch(r"\d{1,5}(?:\.\d{1,8}){1,5}", value):
            return value
        if k in self.model_fields and isinstance(value, str) and re.fullmatch(r"(?:WiiM[_ -]?)?(?:Ultra|Pro(?:[_ -]?Plus)?|Mini|Amp(?:[_ -]?(?:Pro|Ultra))?|ASR\d{3})", value, re.I):
            return value
        if isinstance(value, str) and value.lower() in self.words:
            return value
        if k == "error" and value in ("TimeoutError", "ConnectionRefusedError", "ConnectionResetError",
                                      "OSError", "RemoteDisconnected", "SSLError", "response_too_large"):
            return value
        # Large integer timestamps are permitted only on the explicit timestamp field.
        if k == "updatetime" and isinstance(value, (int, str)) and re.fullmatch(r"\d{1,16}", str(value)):
            return value
        return "[redacted]"


def profile_roles(p):
    members = p.get("slavelist")
    if not isinstance(members, list):
        return {}
    roles = {uid(m): number(m.get("channel")) for m in members if isinstance(m, dict)}
    return roles if len(roles) == len(members) and "" not in roles else {}


def active_roles(live):
    members = live.get("slave_list", [])
    if not isinstance(members, list):
        return None
    roles = {uid(m): number(m.get("group_channel")) for m in members if isinstance(m, dict)}
    if "" in roles or len(roles) != len(members) or number(live.get("slaves")) != len(members):
        return None
    return roles


def match_profile(snapshot, profile):
    live, saved = body(snapshot["live"]), body(snapshot["saved"])
    expected = profile_roles(profile)
    return bool(expected) and (saved.get("current_group_id") == profile.get("group_id")
        and number(live.get("group_type")) == number(profile.get("group_type"))
        and active_roles(live) == expected)


def solo(snapshot):
    live, saved = body(snapshot["live"]), body(snapshot["saved"])
    return (saved.get("current_group_id") == "" and number(live.get("group_type")) == -1
            and active_roles(live) == {})


def actual_profiles(saved, member_ids):
    result = {0: [], 3: []}
    profiles = saved.get("grouplist")
    if not isinstance(profiles, list):
        return result
    for p in profiles:
        if not isinstance(p, dict):
            continue
        kind = number(p.get("group_type"))
        roles = profile_roles(p)
        gid = group_id(p.get("group_id"))
        if kind not in result or not gid or gid == "-1" or set(roles) != set(member_ids):
            continue
        if sorted(roles.values(), key=lambda x: -99 if x is None else x) != ([-1, -1] if kind == 0 else [3, 10]):
            continue
        if sum(1 for other in profiles if isinstance(other, dict) and other.get("group_id") == gid) == 1:
            result[kind].append(p)
    return result


def confirm(text, token="JA"):
    return input(text + f" Typ {token} om door te gaan, anders overslaan: ").strip() == token


def choose(profiles, kind):
    if not profiles:
        raise RuntimeError(f"No matching saved profile of type {kind}; create/select it manually in WiiM Home first.")
    if len(profiles) == 1:
        return profiles[0]
    print(f"Beschikbare profielen, type {kind} (namen alleen lokaal):")
    for i, p in enumerate(profiles, 1):
        print(f"  {i}. {p.get('group_name') or '(naamloos)'}")
    try:
        n = int(input("Nummer: "))
        if 1 <= n <= len(profiles):
            return profiles[n - 1]
    except ValueError:
        pass
    raise RuntimeError("No valid profile selected.")


async def pywiim_reads(host):
    from pywiim import WiiMClient
    client = WiiMClient(host)
    out = {}
    try:
        for key, fn in (("get_slave_list", client.get_slave_list), ("get_saved_groups", client.get_saved_groups)):
            try:
                v = await asyncio.wait_for(fn(), timeout=20)
                out[key] = {"ok": v is not None, "value": v.model_dump(mode="json", exclude_unset=True) if hasattr(v, "model_dump") else v}
            except Exception:
                out[key] = {"ok": False, "value": None}
    finally:
        try:
            await client.close()
        except Exception:
            pass
    return out


class Lab:
    def __init__(self, host, members, target, poll_seconds, interval, request=raw_request):
        self.host, self.member_ips = host, members
        self.target, self.poll_seconds, self.interval = target, poll_seconds, interval
        self.request = request
        self.red = Redactor()
        self.ids = {}
        self.report = {"schema": 1, "collector_version": VERSION, "pywiim_version": REQUIRED_PYW,
                       "started_utc": now(), "experiments": [], "devices": [],
                       "notes": ["Field-preserving allowlisted projection, not full raw bytes.",
                                 "Unknown fields/free text omitted or masked; aliases stable within this run.",
                                 "No native height/audio or volume testing. No automatic uploads."]}
        self.save()

    def save(self):
        self.report["updated_utc"] = now()
        tmp = self.target / "issue296-report.json.tmp"
        tmp.write_text(json.dumps(self.report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.target / "issue296-report.json")
        lines = ["# WiiM saved group verification — issue #296", "",
                 f"Collector {VERSION}; pywiim {REQUIRED_PYW}. All IDs/names/IPs are stable aliases.", "",
                 "The HTTP responses below are an allowlisted, pseudonymized projection, not byte-for-byte captures.",
                 "Review before posting. No independent height playback is tested.", "",
                 "## Devices", "", ' ```json'.strip(), json.dumps(self.report["devices"], indent=2), "```", "",
                 "## Summary", "",
                 "| Experiment | Result |", "| --- | --- |"]
        for e in self.report["experiments"]:
            lines.append(f"| {e['name']} | {e['result']} |")
        for e in self.report["experiments"]:
            lines += ["", f"## {e['name']}", "", f"Result: **{e['result']}**", "",
                      "```json", json.dumps(e, indent=2, ensure_ascii=False), "```"]
        lines += ["", "## Operator follow-up", "",
                  "Attach a separate redacted screenshot of the exact WiiM Home control used. "
                  "Confirm whether OFF was another saved group or ungroup/solo, and whether input stayed constant.", ""]
        tmp = self.target / "issue296-report.md.tmp"
        tmp.write_text("\n".join(lines), encoding="utf-8")
        tmp.replace(self.target / "issue296-report.md")

    def add(self, name, result, **details):
        self.report["experiments"].append({"name": name, "result": result, "utc": now(), **details})
        self.save()
        print(f"  {name}: {result}")

    async def read(self, ip, command, payload=None):
        return await asyncio.to_thread(self.request, ip, command, payload)

    async def read_pair(self):
        return {"saved": await self.read(self.host, SAVED),
                "live": await self.read(self.host, LIVE)}

    def safe_pair(self, pair):
        return {k: self.red.clean(v) for k, v in pair.items()}

    async def snapshot(self):
        pair = await self.read_pair()
        pair["status"] = await self.read(self.host, STATUS)
        pair["player"] = await self.read(self.host, PLAYER)
        return pair

    async def safe_py(self):
        results = await pywiim_reads(self.host)
        return {k: {"ok": v["ok"], "value": self.red.clean(v["value"])} for k, v in results.items()}

    async def identify(self):
        for i, ip in enumerate([self.host, *self.member_ips]):
            status = await self.read(ip, STATUS)
            d = body(status)
            device_id = uid(d)
            if not device_id or device_id in self.ids:
                raise RuntimeError("Hub and both members must answer with distinct UUIDs.")
            if i == 0:
                if number(d.get("group")) == 1:
                    raise RuntimeError("Selected hub currently reports being a follower.")
                # Limit to a human-confirmed hub; prohibit follower/unknown device writes later.
                print("Hub model (local):", d.get("model") or d.get("project") or d.get("hardware") or "(unknown)")
                if not confirm("Is dit je eigen WiiM Ultra?"):
                    raise RuntimeError("Hub not confirmed.")
            self.ids[device_id] = (ip, d.get("uuid") or d.get("UUID"))
            self.report["devices"].append({"role": "hub" if i == 0 else f"member_{i}",
                                          "ip": self.red.label("IP", ip),
                                          "status": self.red.clean(status)})
        self.save()

    async def manual(self, name, prompt, predicate, *, reference=None, operator_restore=False):
        if not confirm(prompt):
            self.add(name, "SKIPPED")
            return False
        snap = await self.snapshot()
        verified = predicate(snap)
        result = ("OPERATOR_CONFIRMED_READABLE" if verified else "OPERATOR_CONFIRMED_READ_FAILED") if operator_restore else ("MATCH" if verified else "NOT_MATCHED")
        evidence = {"http": self.safe_pair(snap), "pywiim": await self.safe_py()}
        if reference is not None:
            base = next((e for e in self.report["experiments"] if e["name"] == reference), None)
            old = (base or {}).get("http", {}).get("player", {}).get("body", {})
            new = evidence["http"]["player"].get("body", {})
            if isinstance(old, dict) and isinstance(new, dict):
                compared = {k: {"previous": old[k], "current": new[k], "equal": old[k] == new[k]}
                            for k in ("mode", "source", "input") if k in old and k in new
                            and old[k] not in (None, "[redacted]") and new[k] not in (None, "[redacted]")}
                evidence["input_comparison"] = compared or "not_available"
        self.add(name, result, **evidence)
        return verified

    async def wait_for_profile(self, profile):
        observations, matches = [], 0
        start = time.monotonic()
        matched = False
        while True:
            pair = await self.read_pair()
            match = match_profile(pair, profile)
            matches = matches + 1 if match else 0
            observations.append({"elapsed_ms": round((time.monotonic()-start)*1000),
                                 "matches_requested_profile": match,
                                 "http": self.safe_pair(pair)})
            if matches >= 2:
                matched = True
                break
            if time.monotonic() - start >= self.poll_seconds:
                break
            await asyncio.sleep(self.interval)
        return matched, observations

    async def validate(self, profile, offline=None):
        roles = profile_roles(profile)
        if not roles:
            raise RuntimeError("Invalid selected profile.")
        before = await self.snapshot()
        saved, live = body(before["saved"]), body(before["live"])
        fresh = [x for x in saved.get("grouplist", []) if isinstance(x, dict)
                 and x.get("group_id") == profile.get("group_id")]
        if len(fresh) != 1 or profile_roles(fresh[0]) != roles or number(fresh[0].get("group_type")) != number(profile.get("group_type")):
            raise RuntimeError("Selected profile changed or cannot be read.")
        host_id = next(k for k, v in self.ids.items() if v[0] == self.host)
        if uid(body(before["status"])) != host_id or number(body(before["status"]).get("group")) == 1:
            raise RuntimeError("Hub identity changed or hub now reports being a follower.")
        if active_roles(live) is None or number(live.get("group_type")) not in {-1, 0, 3}:
            raise RuntimeError("Active topology is not readable/recognized.")
        if not set(active_roles(live)).issubset(set(roles)):
            raise RuntimeError("Unexpected active member; do not disrupt other rooms.")
        if any(v not in {-1, 3, 10} for v in active_roles(live).values()):
            raise RuntimeError("Unexpected active speaker role; use only the ordinary test topology.")
        checks, payload = [], {"group_id": profile["group_id"], "slavelist": []}
        for key in roles:
            ip, original = self.ids[key]
            status = await self.read(ip, STATUS)
            if key == offline:
                if (not status.get("no_response") or status.get("http_status") is not None
                        or status.get("error") not in {"TimeoutError", "ConnectionRefusedError", "OSError"}):
                    raise RuntimeError("Offline member still responded; no activation sent.")
                check = "no_response_after_operator_power_off"
            else:
                if uid(body(status)) != key:
                    raise RuntimeError("Online member identity cannot be reverified.")
                check = "identity_verified"
            checks.append({"member": self.red.label("UUID", original), "check": check,
                           "response": self.red.clean(status)})
            payload["slavelist"].append({"ipv4": ip, "uuid": original})
        return before, payload, checks

    async def activate(self, name, profile, offline=None, require_empty=False, require_profile=None):
        if not confirm("Profielactivatie verandert groepering en kan afspelen onderbreken. Akkoord?", "ACTIVEER"):
            self.add(name, "SKIPPED")
            return
        py_before = await self.safe_py()
        try:
            before, payload, checks = await self.validate(profile, offline)
        except RuntimeError as exc:
            self.add(name, "BLOCKED", reason=str(exc))
            return
        if require_profile is not None and not match_profile(before, require_profile):
            self.add(name, "BLOCKED_WRONG_BASELINE", before=self.safe_pair(before))
            return
        if require_empty and not solo(before):
            self.add(name, "BLOCKED_EMPTY_ID_NOT_VERIFIED", before=self.safe_pair(before))
            return
        if match_profile(before, profile):
            self.add(name, "ALREADY_ACTIVE_NO_WRITE", before=self.safe_pair(before))
            return
        # Save explicit intent and evidence before the single write; useful even on interruption.
        public_payload = self.red.clean(payload)
        entry = {"name": name, "result": "ACTIVATION_PENDING_OR_INTERRUPTED", "utc": now(),
                 "before": self.safe_pair(before), "pywiim_before": py_before,
                 "member_checks": checks, "command": PREFIX, "payload": public_payload}
        self.report["experiments"].append(entry)
        self.save()
        response = await self.read(self.host, PREFIX, payload)
        entry["activation_response"] = self.red.clean(response)
        self.save()
        matched, observations = await self.wait_for_profile(profile)
        after = await self.snapshot()
        result = "VERIFIED" if matched and match_profile(after, profile) else "NOT_VERIFIED"
        if offline is not None:
            result = ("HUB_REPORTS_FULL_TOPOLOGY_WITH_OFFLINE_MEMBER" if result == "VERIFIED"
                      else "HUB_DID_NOT_REPORT_FULL_TOPOLOGY_WITH_OFFLINE_MEMBER")
        entry.update(result=result, poll=observations, after=self.safe_pair(after),
                     pywiim_after=await self.safe_py())
        self.save()
        print(f"  {name}: {entry['result']} (geen automatische retry)")

    async def run(self):
        await self.identify()
        saved = body(await self.read(self.host, SAVED))
        members = [k for k, v in self.ids.items() if v[0] != self.host]
        options = actual_profiles(saved, members)
        regular, theater = choose(options[0], 0), choose(options[3], 3)
        print("Gebruik steeds dezelfde tv/streaming-input; zet het volume laag. Geen andere leden dan de twee Pros.")
        await self.manual("manual_off_regular_multiroom",
                          "Selecteer in WiiM Home het gewone opgeslagen profiel (Home Theater OFF), wacht tot stabiel.",
                          lambda s: match_profile(s, regular))
        await self.manual("manual_on_home_theater",
                          "Selecteer in WiiM Home het Home Theater-profiel (ON), wacht tot stabiel.",
                          lambda s: match_profile(s, theater), reference="manual_off_regular_multiroom")
        await self.manual("manual_off_again",
                          "Selecteer hetzelfde gewone opgeslagen profiel (OFF) opnieuw, met dezelfde input en leden.",
                          lambda s: match_profile(s, regular), reference="manual_on_home_theater")
        await self.activate("api_regular_to_theater", theater, require_profile=regular)
        await self.activate("api_theater_to_regular", regular, require_profile=theater)
        if confirm("Offline-test doen? Eén Pro fysiek uitschakelen; herstel nadien handmatig."):
            if confirm("Selecteer het gewone profiel, zet daarna de tweede opgegeven Pro fysiek uit. Controleer dat hij niet meer bereikbaar is."):
                await self.activate("api_activation_member_offline", theater, offline=members[1])
            else:
                self.add("api_activation_member_offline", "SKIPPED")
            print("Schakel de Pro weer in. Controleer in WiiM Home of de groep hersteld is.")
            input("Druk Enter nadat de Pro opnieuw online is (of Ctrl-C om te stoppen). ")
        else:
            self.add("api_activation_member_offline", "SKIPPED")
        if confirm("Lege current_group_id-test doen? Ungroup via WiiM Home, geen opgeslagen profiel actief."):
            await self.manual("manual_ungroup_empty_id",
                              "Controleer dat de Ultra solo is en wacht op stabiele status.",
                              solo)
            await self.activate("api_activation_from_empty_id", theater, require_empty=True)
        else:
            self.add("api_activation_from_empty_id", "SKIPPED")
        print("Herstel nu handmatig jouw gewenste oorspronkelijke groep in WiiM Home.")
        await self.manual("manual_restore", "Heb je de gewenste oorspronkelijke configuratie hersteld?",
                          lambda s: bool(body(s["live"])) and bool(body(s["saved"])), operator_restore=True)


def self_test():
    r = Redactor()
    a = {"group_id": "private-profile-id", "group_name": "Secret room", "group_type": 3,
         "slavelist": [{"uuid": "private-a", "channel": 3, "ipv4": "192.168.2.3"},
                       {"uuid": "private-b", "channel": 10, "name": "Private Name"}]}
    reg = {**a, "group_id": "private-regular", "group_type": 0,
           "slavelist": [{**m, "channel": -1} for m in a["slavelist"]]}
    pair = {"saved": {"http_status": 200, "body": {"current_group_id": a["group_id"], "grouplist": [a, reg]}},
            "live": {"http_status": 200, "body": {"group_type": 3, "slaves": 2, "surround": 1,
                     "slave_list": [{"uuid": "PRIVATE-A", "group_channel": 3}, {"uuid": "private-b", "group_channel": 10}]}}}
    assert match_profile(pair, a)
    assert not match_profile(pair, reg)
    assert actual_profiles(body(pair["saved"]), ["PRIVATE-A", "PRIVATE-B"]) == {0: [reg], 3: [a]}
    assert r.clean(a)["group_id"] == r.clean(pair["saved"])["body"]["current_group_id"]
    assert r.clean(a)["slavelist"][0]["uuid"] == r.clean(pair["live"])["body"]["slave_list"][0]["uuid"]
    clean = json.dumps(r.clean({"body": {"grouplist": [a], "ssid": "private-wifi", "track": "private-song",
                                         "error": "http://192.168.2.3", "firmware": "5.2.836052"}}))
    for secret in ("private-", "Secret room", "Private Name", "192.168.2.3"):
        assert secret not in clean, secret
    assert "5.2.836052" in clean
    pair["live"]["body"]["slave_list"][1]["group_channel"] = 13
    assert not match_profile(pair, a)
    empty = {"saved": {"http_status": 200, "body": {"current_group_id": ""}},
             "live": {"http_status": 200, "body": {"group_type": -1, "slaves": 0}}}
    assert solo(empty)
    empty["saved"]["body"]["current_group_id"] = None
    assert not solo(empty)
    for ip in ("8.8.8.8", "127.0.0.1"):
        try:
            local_ip(ip)
        except ValueError:
            pass
        else:
            raise AssertionError("Unexpected allowed address")
    # Exercise activation/rejection using only synthetic device responses.
    async def simulate():
        host, ip1, ip2 = "192.168.10.10", "192.168.10.11", "192.168.10.12"
        active = reg
        writes = []
        def request(ip, command, payload=None):
            nonlocal active
            if command == STATUS:
                return {"http_status": 200, "body": {"uuid": {host: "hub", ip1: "private-a", ip2: "private-b"}[ip], "group": "0"}}
            if command == PLAYER:
                return {"http_status": 200, "body": {"mode": "10"}}
            if command == SAVED:
                return {"http_status": 200, "body": {"current_group_id": active["group_id"], "grouplist": [a, reg]}}
            if command == LIVE:
                return {"http_status": 200, "body": {"group_type": active["group_type"], "slaves": 2,
                    "slave_list": [{"uuid": m["uuid"], "group_channel": m["channel"]} for m in active["slavelist"]]}}
            if command == PREFIX:
                writes.append(payload)
                active = a if payload["group_id"] == a["group_id"] else reg
                return {"http_status": 200, "body": "OK"}
            raise AssertionError(command)
        async def fake_py():
            return {}
        with tempfile.TemporaryDirectory() as root:
            lab = Lab(host, [ip1, ip2], Path(root), 5, 0, request=request)
            lab.ids = {"HUB": (host, "hub"), "PRIVATE-A": (ip1, "private-a"), "PRIVATE-B": (ip2, "private-b")}
            lab.safe_py = fake_py
            with patch(__name__ + ".confirm", return_value=True):
                await lab.activate("transition", a, require_profile=reg)
                assert lab.report["experiments"][-1]["result"] == "VERIFIED"
                assert len(writes) == 1
                await lab.activate("wrong_baseline", a, require_profile=reg)
                assert lab.report["experiments"][-1]["result"] == "BLOCKED_WRONG_BASELINE"
                await lab.activate("offline_but_responds", reg, offline="PRIVATE-B")
                assert lab.report["experiments"][-1]["result"] == "BLOCKED"
                assert len(writes) == 1
            saved_text = (Path(root)/"issue296-report.md").read_text()
            assert "192.168.10." not in saved_text and "private-profile-id" not in saved_text
    asyncio.run(simulate())
    print("Offline self-test: PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", help="WiiM Ultra IPv4")
    parser.add_argument("--members", nargs=2, metavar=("PRO1", "PRO2"), help="Two WiiM Pro IPv4 addresses")
    parser.add_argument("--output", type=Path, help="New directory for anonymized JSON and Markdown")
    parser.add_argument("--poll-seconds", type=int, default=30)
    parser.add_argument("--interval", type=float, default=1.5)
    parser.add_argument("--self-test", action="store_true", help="Synthetic tests only, no network/pywiim required")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    try:
        version = importlib.metadata.version("pywiim")
    except importlib.metadata.PackageNotFoundError:
        parser.error("Install pywiim==3.0.19 in a separate venv.")
    if version != REQUIRED_PYW:
        parser.error(f"Required pywiim=={REQUIRED_PYW}; found {version}.")
    if not 5 <= args.poll_seconds <= 120 or not 0.5 <= args.interval <= 10:
        parser.error("Poll seconds 5–120; interval 0.5–10.")
    try:
        hub = local_ip(args.hub or input("WiiM Ultra IP: ").strip())
        members = [local_ip(x) for x in (args.members or [input("WiiM Pro 1 IP: ").strip(),
                                                         input("WiiM Pro 2 IP: ").strip()])]
    except ValueError as exc:
        parser.error(str(exc))
    if len(set([hub, *members])) != 3:
        parser.error("Three different addresses are required.")
    target = args.output or Path.home() / "issue296-results" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    logging.disable(logging.CRITICAL)
    lab = Lab(hub, members, target, args.poll_seconds, args.interval)
    try:
        asyncio.run(lab.run())
    except (KeyboardInterrupt, EOFError):
        print("\nInterrupted. No further writes; restore your preferred group via WiiM Home.")
        lab.add("session", "INTERRUPTED")
    except RuntimeError as exc:
        print("Stopped:", exc)
        lab.add("session", "STOPPED", reason=str(exc))
    finally:
        print(f"Anonymized reports: {target}/issue296-report.md and issue296-report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
