import asyncio
from contextlib import asynccontextmanager
import base64
import ipaddress
import os
import re
import secrets
import httpx
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import __version__, network, controls
from .catalog import COMMANDS, entries
from .store import Store, state_diff, now
from .groups import ACTIVE_COMMAND, SAVED_COMMAND, STATUS_COMMAND, normalize, as_dict, integer
from .group_control import profile_plan, activation_command, verified, uuid_key
from .research import (PROBES, summarize, preview_height_pair, plan_height_create,
                       verify_height_create, backup_profiles, plan_height_delete, verify_height_delete)
from . import firmware, transport, ota_capture, syslog, master_wire, master_report, audio_tests, maintenance

STATIC = Path(__file__).parent / "static"


class Target(BaseModel):
    ip: str


class PlayerTarget(Target):
    leader_ip: str | None = None


class PlayerControl(PlayerTarget):
    volume: int | None = Field(default=None, ge=0, le=100, strict=True)
    mute: bool | None = Field(default=None, strict=True)
    confirm: bool = False


class GroupEdit(Target):
    action: Literal["join", "kick", "ungroup"]
    member_ip: str | None = None
    join_mode: Literal["legacy", "modern"] = "modern"
    confirm: bool = False


class SyslogTarget(Target):
    refresh: bool = False


class RefetchLog(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pair: Literal["single","front","center-sub","surround","height"]
    confirm: bool = False


class GroupRequest(Target):
    include_saved: bool = True


class ActivateRequest(Target):
    group_id: str = Field(min_length=1, max_length=128)
    confirm: bool = False


class HeightPreviewRequest(Target):
    group_id: str = Field(min_length=1, max_length=128)
    height_ip: str


class HeightCreateRequest(HeightPreviewRequest):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    name: str = Field(min_length=1, max_length=64)
    confirm: bool = False


class HeightDeleteRequest(ActivateRequest):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class Console(Target):
    command: str = Field(min_length=1, max_length=200)
    confirm: bool = False


class SnapshotRequest(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    ips: list[str] = Field(min_length=1, max_length=16)


class CompareRequest(BaseModel):
    before: int
    after: int
    ignore_volatile: bool = True


class ApplyUpdate(BaseModel):
    revision: str = Field(pattern=r"^[0-9a-f]{40,64}$")
    confirm: bool = False


def create_app(db_path=None):
    store = Store(db_path or os.environ.get("OPENWIIM_DB", "data/lab.sqlite3"))
    mask_path = Path(os.environ.get("OPENWIIM_SYSLOG_MASK_FILE", str(store.path.parent / "syslog-mask.bin")))
    password = os.environ.get("OPENWIIM_PASSWORD", "")
    experimental = os.environ.get("OPENWIIM_EXPERIMENTAL") == "1"
    group_control = os.environ.get("OPENWIIM_GROUP_CONTROL") == "1"
    player_control = group_control or os.environ.get("OPENWIIM_PLAYER_CONTROL") == "1"
    height_control = group_control and os.environ.get("OPENWIIM_HEIGHT_CONTROL") == "1"
    profile_write = height_control and os.environ.get("OPENWIIM_PROFILE_WRITE") == "1"
    audio_runner = audio_tests.Runner(store.path.parent / "audio-tests", mask_path,
                                       enabled=os.environ.get("OPENWIIM_AUDIO_TESTS") == "1" and os.geteuid() != 0)

    updater = maintenance.Updater(Path(__file__).resolve().parents[1],
                                 enabled=bool(password) and os.environ.get("OPENWIIM_SELF_UPDATE") == "1")
    master_updater = maintenance.Updater(audio_runner.master_dir, enabled=updater.enabled,
                                         branch='experiment/master-v2')
    update_busy = False
    restart_pending = False

    @asynccontextmanager
    async def lifespan(app):
        yield
        await audio_runner.close()

    app = FastAPI(title="OpenWiiM Lab", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
    lock = asyncio.Lock()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.url.hostname or ""
        try:
            if host not in ("localhost", "testserver") and not ipaddress.ip_address(host).is_loopback:
                network.local_ip(host)
        except ValueError:
            return JSONResponse({"detail": "Use localhost or a private IP address."}, status_code=400)
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            return JSONResponse({"detail": "Cross-origin requests are not allowed."}, status_code=403)
        if password:
            try:
                raw = request.headers.get("authorization", "")
                valid = raw.startswith("Basic ") and secrets.compare_digest(
                    base64.b64decode(raw[6:], validate=True), f"lab:{password}".encode())
            except ValueError:
                valid = False
            if not valid:
                return JSONResponse({"detail": "Authentication required."}, status_code=401,
                                    headers={"WWW-Authenticate": 'Basic realm="OpenWiiM Lab"'})
        if request.method == "POST" and (update_busy or restart_pending):
            return JSONResponse({"detail":"An update or restart is in progress."}, status_code=409)
        # Do not let another browser operation issue device commands during an active test.
        if (audio_runner.task and not audio_runner.task.done() and request.method == "POST"
                and not request.url.path.startswith("/api/audio-tests/")):
            return JSONResponse({"detail":"An audio test is active. Wait or stop it first."},status_code=409)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    def target(ip):
        try:
            ip = network.local_ip(ip)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        device = store.device(ip)
        if not device:
            raise HTTPException(404, "Add or discover this device first.")
        return device

    async def refresh(device):
        fresh = await network.identify(device["ip"])
        if not fresh:
            raise HTTPException(502, f"No WiiM/Linkplay response from {device['ip']}.")
        store.save_device(fresh)
        return fresh

    async def scan(device):
        reports = []
        for obj in entries():
            reports.append(await network.command(device["ip"], device["scheme"], obj["command"]))
            await asyncio.sleep(.075)
        store.record(device, reports)
        return reports

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/info")
    def info():
        return {"version": __version__, "experimental": experimental, "group_control": group_control, "player_control": player_control, "height_control": height_control, "profile_write": profile_write, "catalog": entries()}

    @app.get("/api/devices")
    def devices():
        return store.devices()

    @app.post("/api/discover")
    async def discover():
        async with lock:
            try:
                found = await network.discover()
            except OSError as exc:
                raise HTTPException(502, f"SSDP failed: {exc}") from exc
            for d in found:
                store.save_device(d)
        return found

    @app.post("/api/devices")
    async def add(req: Target):
        try:
            ip = network.local_ip(req.ip)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        async with lock:
            d = await network.identify(ip)
            if not d:
                raise HTTPException(502, "No validated WiiM/Linkplay response.")
            store.save_device(d)
        return d

    async def group_sample(d, include_saved=True):
        status = await network.command(d["ip"], d["scheme"], STATUS_COMMAND)
        active = await network.command(d["ip"], d["scheme"], ACTIVE_COMMAND)
        saved = await network.command(d["ip"], d["scheme"], SAVED_COMMAND) if include_saved else None
        result = normalize(d, status, active, saved)
        result["control_mode"] = controls.topology_mode(result)
        result["captured"] = now()
        return result

    @app.post("/api/groups")
    async def groups(req: GroupRequest):
        async with lock:
            return await group_sample(target(req.ip), req.include_saved)

    @app.post("/api/groups/activate")
    async def activate(req: ActivateRequest):
        if not group_control or not req.confirm:
            raise HTTPException(403, "Enable group control and explicitly confirm activation.")
        async with lock:
            registered = target(req.ip)
            d = await network.identify(registered["ip"])
            if not d or not uuid_key(registered.get("uuid")) or uuid_key(d.get("uuid")) != uuid_key(registered.get("uuid")):
                raise HTTPException(409, "Leader identity changed or unavailable; register it again.")
            before = await group_sample(d)
            status = as_dict(before["raw"][STATUS_COMMAND])
            if not status or integer(status.get("group")) != 0 or before["topology"]["mode"] not in ("ungrouped", "multiroom", "home_theater"):
                raise HTTPException(409, "Selected device is not a confirmed group leader.")
            try:
                plan = profile_plan(before["raw"][SAVED_COMMAND], req.group_id, d, store.devices(), allow_height=height_control)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            if verified(plan, before):
                return {"verified": True, "outcome": "already_active", "before": before, "after": before, "write": None}
            # Query only registered addresses, check UUID again before issuing a write.
            for member in plan["slavelist"]:
                fresh = await network.identify(member["ipv4"])
                if not fresh or uuid_key(fresh.get("uuid")) != uuid_key(member["uuid"]):
                    raise HTTPException(409, "Saved member identity changed or unavailable; register current IPs.")
            write = await network.command(d["ip"], d["scheme"], activation_command(plan))
            after = before
            # Never repeat a write, even if the request times out. Read back the state.
            for _ in range(5):
                await asyncio.sleep(2)
                after = await group_sample(d)
                if verified(plan, after):
                    break
            ok = verified(plan, after)
            return {"verified": ok, "outcome": "verified" if ok else "unverified",
                    "before": before, "after": after, "write": write}

    async def research_identity(ip):
        registered = target(ip)
        fresh = await network.identify(registered["ip"])
        if not fresh or not uuid_key(registered.get("uuid")) or uuid_key(fresh.get("uuid")) != uuid_key(registered.get("uuid")):
            raise HTTPException(409, "Device identity changed or unavailable; register it again.")
        return fresh

    def ensure_idle():
        if audio_runner.task and not audio_runner.task.done():
            raise HTTPException(409, "An audio test is active. Wait or stop it first.")

    async def player_sample(d):
        preferred = ("getPlayerStatusEx", "getPlayerStatus") if d["scheme"] == "https" else ("getPlayerStatus", "getPlayerStatusEx")
        for cmd in preferred:
            state = controls.player_state(await network.command(d["ip"], d["scheme"], cmd))
            if state["volume"] is not None:
                return state
        raise HTTPException(502, "No readable device volume.")

    async def member_state(host, d):
        sample = await group_sample(host, False)
        if controls.topology_mode(sample) not in ("multiroom", "home_theater"):
            raise HTTPException(409, "No verified group on this leader.")
        for member in sample["topology"]["members"]:
            if controls.member_matches(member, d):
                vol, mute = member["volume"], member["mute"]
                if vol is not None and 0 <= vol <= 100:
                    return {"volume": vol, "mute": mute if mute in (0, 1) else None}
        raise HTTPException(409, "No verified readable member on this leader. Refresh topology.")

    @app.post("/api/player/state")
    async def player_state(req: PlayerTarget):
        async with lock:
            ensure_idle()
            d = await research_identity(req.ip)
            return await member_state(await research_identity(req.leader_ip), d) if req.leader_ip else await player_sample(d)

    @app.post("/api/player/control")
    async def player_write(req: PlayerControl):
        if not player_control or not req.confirm:
            raise HTTPException(403, "Enable player control and explicitly request a change.")
        if (req.volume is None) == (req.mute is None):
            raise HTTPException(400, "Select exactly one volume or mute change.")
        async with lock:
            ensure_idle()
            d = await research_identity(req.ip)
            key, value = ("volume", req.volume) if req.volume is not None else ("mute", int(req.mute))
            host = d
            if req.leader_ip:
                host = await research_identity(req.leader_ip)
                before = await member_state(host, d)
                command = f'multiroom:{"SlaveVolume" if key == "volume" else "SlaveMute"}:{d["ip"]}:{value}'
            else:
                before = await player_sample(d)
                command = f'setPlayerCmd:{"vol" if key == "volume" else "mute"}:{value}'
            if before[key] == value:
                return {"verified": True, "state": before, "write": None}
            write = await network.command(host["ip"], host["scheme"], command)
            after = before
            for attempt in range(4):
                if attempt:
                    await asyncio.sleep(.5)
                try:
                    after = await member_state(host, d) if req.leader_ip else await player_sample(d)
                except HTTPException:
                    after = {"volume": None, "mute": None}
                if after[key] == value:
                    break
            return {"verified": after[key] == value, "state": after, "write": write}

    @app.post("/api/groups/edit")
    async def groups_edit(req: GroupEdit):
        if not group_control or not req.confirm:
            raise HTTPException(403, "Enable group control and explicitly confirm grouping.")
        async with lock:
            ensure_idle()
            leader = await research_identity(req.ip)
            before = await group_sample(leader, False)
            mode = controls.topology_mode(before)
            if mode not in ("ungrouped", "multiroom"):
                raise HTTPException(409, "Ordinary grouping needs a confirmed standalone or multiroom leader. Theatre profiles are managed separately.")
            members = before["topology"]["members"]
            member = None
            if req.action != "ungroup":
                if not req.member_ip or req.member_ip == leader["ip"]:
                    raise HTTPException(400, "Select a different registered player.")
                member = await research_identity(req.member_ip)
            if req.action == "join":
                if any(controls.member_matches(m, member) for m in members):
                    return {"verified": True, "after": await group_sample(leader), "write": None}
                if any(m["ip"] == member["ip"] for m in members):
                    raise HTTPException(409, "Existing member identity is inconsistent.")
                if controls.topology_mode(await group_sample(member, False)) != "ungrouped":
                    raise HTTPException(409, "Join candidate must be confirmed standalone. Ungroup it manually first.")
                if req.join_mode == "modern" and member["scheme"] != "https":
                    raise HTTPException(409, "Modern join requires HTTPS. Select Legacy for this device.")
                try:
                    command = controls.join_command(leader, req.join_mode)
                except ValueError as exc:
                    raise HTTPException(409, str(exc)) from exc
                host = member
            elif req.action == "kick":
                if mode != "multiroom" or not any(controls.member_matches(m, member) for m in members):
                    raise HTTPException(409, "Selected device is not a verified current member.")
                host, command = leader, f'multiroom:SlaveKickout:{member["ip"]}'
            else:
                if mode != "multiroom":
                    raise HTTPException(409, "No ordinary group to ungroup.")
                host, command = leader, "multiroom:Ungroup"
            write = await network.command(host["ip"], host["scheme"], command)
            ok = False
            for attempt in range(5):
                if attempt:
                    await asyncio.sleep(1)
                after = await group_sample(leader)
                t = after["topology"]
                actual = controls.topology_mode(after)
                if req.action == "join":
                    ok = actual == "multiroom" and any(controls.member_matches(m, member) for m in t["members"])
                elif req.action == "kick":
                    ok = actual in ("multiroom", "ungrouped") and not any(m["ip"] == member["ip"] or uuid_key(m["uuid"]) == uuid_key(member["uuid"]) for m in t["members"])
                else:
                    ok = actual == "ungrouped"
                if ok:
                    break
            return {"verified": ok, "after": after, "write": write}

    @app.post("/api/research/capabilities")
    async def research_capabilities(req: Target):
        # Explicit, fixed getters; never use arbitrary strings or advertised addresses.
        async with lock:
            d = await research_identity(req.ip)
            reports = []
            for command, purpose in PROBES:
                r = await network.command(d["ip"], d["scheme"], command)
                reports.append({**r, "command": command, "purpose": purpose})
            result = summarize(d, reports)
            result["captured"] = now()
            return result

    @app.post("/api/research/height-preview")
    async def research_height_preview(req: HeightPreviewRequest):
        async with lock:
            leader = await research_identity(req.ip)
            candidate = await research_identity(req.height_ip)
            saved = await network.command(leader["ip"], leader["scheme"], SAVED_COMMAND)
            try:
                result = preview_height_pair(leader, saved, req.group_id, candidate, store.devices())
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            result["captured"] = now()
            return result

    @app.post("/api/research/height-create")
    async def research_height_create(req: HeightCreateRequest):
        if not profile_write or not req.confirm:
            raise HTTPException(403, "Enable group, height and profile-write control and explicitly confirm.")
        async with lock:
            leader = await research_identity(req.ip)
            candidate = await research_identity(req.height_ip)
            status = as_dict(await network.command(leader["ip"], leader["scheme"], STATUS_COMMAND))
            if not status or integer(status.get("group")) != 0:
                raise HTTPException(409, "Selected device is not a confirmed group leader.")
            saved = await network.command(leader["ip"], leader["scheme"], SAVED_COMMAND)
            try:
                payload, proposal = plan_height_create(leader, saved, req.group_id, candidate,
                                                       store.devices(), req.revision, req.name)
                # Revalidate existing center/surround identities before saving.
                plan = profile_plan(saved, req.group_id, leader, store.devices())
                for member in plan["slavelist"]:
                    fresh = await research_identity(member["ipv4"])
                    if uuid_key(fresh.get("uuid")) != uuid_key(member["uuid"]):
                        raise ValueError("Saved member identity changed.")
                # Catch edits made while checking devices; the firmware offers no atomic CAS.
                latest = await network.command(leader["ip"], leader["scheme"], SAVED_COMMAND)
                if as_dict(latest) != as_dict(saved):
                    raise ValueError("Saved profiles changed. Build a fresh dry run.")
                backup = backup_profiles(store.path.parent / "profile-backups", as_dict(saved), leader, proposal)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            except OSError as exc:
                raise HTTPException(500, "Could not persist a profile backup; no save sent.") from exc
            try:
                write = await network.save_profile_list(leader["ip"], leader["scheme"], payload)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            after = None
            ok = False
            for _ in range(3):
                await asyncio.sleep(1)
                after = as_dict(await network.command(leader["ip"], leader["scheme"], SAVED_COMMAND))
                ok = verify_height_create(as_dict(saved), after, proposal)
                if ok:
                    break
            return {"verified": ok, "outcome": "verified" if ok else "unverified",
                    "backup_file": backup, "original_saved_response": as_dict(saved),
                    "proposed_profile": proposal, "after": after, "write": write,
                    "writes_sent": 1, "activation_sent": False}

    async def delete_plan(req, revision=None):
        leader = await research_identity(req.ip)
        sample = await group_sample(leader)
        status = as_dict(sample["raw"][STATUS_COMMAND])
        if (not status or integer(status.get("group")) != 0
                or sample["topology"]["mode"] not in ("ungrouped", "multiroom", "home_theater")):
            raise HTTPException(409, "Selected device is not a confirmed group leader.")
        if any(m.get("group_channel") == 13 for m in sample["topology"]["members"]):
            raise HTTPException(409, "A height-pair group is active. Activate a normal profile before deletion.")
        saved = sample["raw"][SAVED_COMMAND]
        try:
            payload, selected, digest = plan_height_delete(leader, saved, req.group_id, revision)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return leader, sample, payload, selected, digest

    @app.post("/api/research/height-delete-preview")
    async def height_delete_preview(req: ActivateRequest):
        async with lock:
            _, sample, payload, selected, digest = await delete_plan(req)
            return {"revision": digest, "profile": selected, "remaining_count": len(payload["grouplist"]),
                    "original_saved_response": as_dict(sample["raw"][SAVED_COMMAND]), "writes_sent": 0}

    @app.post("/api/research/height-delete")
    async def height_delete(req: HeightDeleteRequest):
        if not profile_write or not req.confirm:
            raise HTTPException(403, "Enable group, height and profile-write control and explicitly confirm.")
        async with lock:
            leader, sample, payload, selected, _ = await delete_plan(req, req.revision)
            before = as_dict(sample["raw"][SAVED_COMMAND])
            latest = await network.command(leader["ip"], leader["scheme"], SAVED_COMMAND)
            if as_dict(latest) != before:
                raise HTTPException(409, "Saved profiles changed. Preview the deletion again.")
            try:
                backup = backup_profiles(store.path.parent / "profile-backups", before, leader, selected,
                                         operation="height-delete")
            except OSError as exc:
                raise HTTPException(500, "Could not persist a profile backup; no save sent.") from exc
            try:
                write = await network.save_profile_list(leader["ip"], leader["scheme"], payload)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            ok = False
            for _ in range(3):
                await asyncio.sleep(1)
                after = await group_sample(leader)
                ok = verify_height_delete(before, as_dict(after["raw"][SAVED_COMMAND]), req.group_id)
                if ok:
                    break
            topology_keys = ("mode", "group_type", "leader_uuid", "member_count", "members")
            # Members in the signature omit volatile volume and mute.
            unchanged = all(sample["signature"][k] == after["signature"][k] for k in topology_keys)
            return {"verified": ok, "topology_unchanged": unchanged,
                    "outcome": "verified" if ok and unchanged else "unverified",
                    "backup_file": backup, "deleted_profile": selected, "after": after,
                    "write": write, "writes_sent": 1, "activation_sent": False}

    @app.post("/api/firmware")
    async def firmware_info(req: Target):
        async with lock:
            d = await research_identity(req.ip)
            reports = [await network.command(d["ip"], d["scheme"], cmd) for cmd in firmware.COMMANDS]
            status = await network.command(d["ip"], d["scheme"], STATUS_COMMAND)
            return firmware.summarize(d, *reports, identity=status)

    async def read_binary(request, limit, label):
        if request.headers.get("content-type", "").split(";")[0] != "application/octet-stream":
            raise HTTPException(415, "Send the file as application/octet-stream.")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > limit:
                raise HTTPException(413, f"{label} exceeds {limit} bytes.")
            raw.extend(chunk)
        return bytes(raw)

    @app.get("/api/diagnostics/info")
    async def diagnostic_info():
        return {"local_mask_available": mask_path.is_file(), "syslog_max_bytes": syslog.MAX_INPUT,
                "wire_max_bytes": master_wire.MAX_CAPTURE, "report_max_bytes": master_report.MAX_INPUT}

    @app.post("/api/diagnostics/syslog/fetch")
    async def diagnostic_fetch(req: SyslogTarget):
        async with lock:
            d = await research_identity(req.ip)
            refresh_result = {"outcome":"not_requested"}
            try:
                if req.refresh:
                    refresh_result = await audio_tests.fresh_request(d)
                    await asyncio.sleep(2)
                raw = await syslog.fetch_archive(d["ip"], d["scheme"])
            except (ValueError, OSError, TimeoutError, httpx.HTTPError) as exc:
                raise HTTPException(502, "Could not download device sys.log: " + (str(exc) or type(exc).__name__)) from exc
        return Response(raw, media_type="application/octet-stream",
                        headers={"Content-Disposition": 'attachment; filename="wiim-sys.log"', "X-Refresh-Outcome": refresh_result.get("outcome","unknown")})

    @app.post("/api/diagnostics/syslog/analyze")
    async def diagnostic_analyze(request: Request):
        raw = await read_binary(request, syslog.MAX_INPUT, "Diagnostic log")
        async with lock:
            try:
                log, kind = await asyncio.to_thread(syslog.decode, raw, mask_path)
                return await asyncio.to_thread(syslog.analyze, log, kind)
            except (ValueError, OSError) as exc:
                raise HTTPException(400, str(exc)) from exc

    @app.post("/api/diagnostics/syslog/decode")
    async def diagnostic_decode(request: Request):
        raw = await read_binary(request, syslog.MAX_INPUT, "Diagnostic log")
        async with lock:
            try:
                log, _ = await asyncio.to_thread(syslog.decode, raw, mask_path)
            except (ValueError, OSError) as exc:
                raise HTTPException(400, str(exc)) from exc
        return Response(log, media_type="application/octet-stream",
                        headers={"Content-Disposition": 'attachment; filename="wiim-sys-decoded.log"'})

    @app.post("/api/diagnostics/wire")
    async def diagnostic_wire(request: Request,actual_rate: int | None = None):
        raw = await read_binary(request, master_wire.MAX_CAPTURE, "PCAP")
        async with lock:
            try:
                return await asyncio.to_thread(master_wire.analyze, raw,actual_rate=actual_rate)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

    @app.post("/api/diagnostics/master-report")
    async def diagnostic_master_report(request: Request):
        raw = await read_binary(request, master_report.MAX_INPUT, "Master report")
        try:
            return master_report.analyze(raw)
        except (ValueError, OverflowError) as exc:
            raise HTTPException(400, str(exc)) from exc

    async def read_capture(request):
        if request.headers.get("content-type", "").split(";")[0] != "application/octet-stream":
            raise HTTPException(415, "Send a classic PCAP as application/octet-stream.")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > transport.MAX_CAPTURE:
                raise HTTPException(413, "Capture exceeds 16 MiB.")
            raw.extend(chunk)
        return bytes(raw)

    @app.post("/api/firmware/ota-capture")
    async def firmware_ota_capture(request: Request):
        raw = await read_capture(request)
        try:
            async with lock:
                return await asyncio.to_thread(ota_capture.analyze, raw)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/transport/analyze")
    async def transport_analyze(request: Request):
        raw = await read_capture(request)
        try:
            async with lock:
                return await asyncio.to_thread(transport.analyze, raw)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/system/status")
    async def system_status():
        info, master_info = await asyncio.gather(asyncio.to_thread(updater.status),
                                                asyncio.to_thread(master_updater.status))
        active = bool(audio_runner.task and not audio_runner.task.done())
        return {**info, "version": __version__, "busy": update_busy or restart_pending or active,
                "master": {**master_info, "available": audio_runner.script.is_file(),
                           "modern_join_available": audio_runner.modern_join_available()},
                "service_log_available": (store.path.parent / "service.log").is_file()}

    @app.post("/api/system/check")
    @app.post("/api/system/master/check")
    async def system_check(request: Request):
        selected = master_updater if request.url.path == "/api/system/master/check" else updater
        nonlocal update_busy
        if not selected.enabled:
            raise HTTPException(403,"Self-update is not enabled for this supervised service.")
        if update_busy or restart_pending or lock.locked() or (audio_runner.task and not audio_runner.task.done()):
            raise HTTPException(409,"Wait for the current operation to finish.")
        update_busy = True
        try:
            async with lock:
                return await asyncio.to_thread(selected.check)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        finally:
            update_busy = False

    @app.post("/api/system/update")
    @app.post("/api/system/master/update")
    async def system_update(req: ApplyUpdate, request: Request):
        selected = master_updater if request.url.path == "/api/system/master/update" else updater
        nonlocal update_busy, restart_pending
        if not selected.enabled or not req.confirm:
            raise HTTPException(403,"Enable self-update and explicitly confirm the revision.")
        if update_busy or restart_pending or lock.locked() or (audio_runner.task and not audio_runner.task.done()):
            raise HTTPException(409,"Wait for the current operation to finish.")
        update_busy = True
        try:
            async with lock:
                result = await asyncio.to_thread(selected.apply,req.revision)
                if selected is updater:
                    restart_pending = True
                    asyncio.get_running_loop().call_later(1.0,maintenance.request_restart)
                return result
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        finally:
            update_busy = False

    @app.get("/api/system/log")
    async def system_log(q: str = "", limit: int = 250):
        try:
            return await asyncio.to_thread(maintenance.log_tail,store.path.parent / "service.log",q,limit)
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc
        except OSError as exc:
            raise HTTPException(404,"Service log not available.") from exc

    @app.get("/api/audio-tests/runs/{rid}/logs/{name}")
    async def audio_test_log(rid: str,name: str,q: str = "",limit: int = 250):
        if name not in maintenance.RUN_LOGS and not (name in audio_tests.FILES and name.startswith(("capture-","receiver-decoded-","receiver-refetch-")) and name.endswith(".log") and (not name.startswith("receiver-refetch-") or name.endswith("-decoded.log"))):
            raise HTTPException(404,"Unknown text log.")
        try:
            path = audio_runner.file(rid,name)
            return await asyncio.to_thread(maintenance.log_tail,path,q,limit)
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc
        except OSError as exc:
            raise HTTPException(404,"Run log not available.") from exc

    @app.get("/api/audio-tests/info")
    async def audio_test_info():
        return audio_runner.info()

    @app.get("/api/audio-tests/runs")
    async def audio_test_runs():
        return audio_runner.history()

    @app.post("/api/audio-tests/start")
    async def audio_test_start(req: audio_tests.Settings):
        if not audio_runner.enabled or not req.confirm:
            raise HTTPException(403,"Enable OPENWIIM_AUDIO_TESTS=1 in the non-root lab service and explicitly confirm playback.")
        async with lock:
            if audio_runner.task and not audio_runner.task.done():
                raise HTTPException(409,"An audio test is in progress.")
            d = await research_identity(req.ip)
            try:
                return await audio_runner.start(req,d)
            except (ValueError,OSError) as exc:
                raise HTTPException(400,str(exc)) from exc

    @app.post("/api/audio-tests/start-multi")
    async def audio_test_multi_start(req: audio_tests.MultiSettings):
        if not audio_runner.enabled or not req.confirm:
            raise HTTPException(403,"Enable audio tests and explicitly confirm playback.")
        async with lock:
            if audio_runner.task and not audio_runner.task.done():
                raise HTTPException(409,"An audio test is in progress.")
            devices=[await research_identity(t.ip) for t in req.targets]
            try:
                return await audio_runner.start_multi(req,devices)
            except (ValueError,OSError) as exc:
                raise HTTPException(400,str(exc)) from exc

    @app.get("/api/audio-tests/runs/{rid}")
    async def audio_test_state(rid: str):
        try:return audio_runner.read(rid)
        except (ValueError,OSError) as exc:raise HTTPException(404,"Audio test not found.") from exc

    @app.post("/api/audio-tests/runs/{rid}/stop")
    async def audio_test_stop(rid: str):
        try:
            await audio_runner.stop(rid)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return {"stop_requested":True,"note":"Allow Master V2 to clean up; verify receiver grouping in WiiM Home."}

    @app.post("/api/audio-tests/runs/{rid}/refetch-log")
    async def audio_test_refetch(rid: str, req: RefetchLog):
        if not audio_runner.enabled or not req.confirm:
            raise HTTPException(403,"Enable audio tests and confirm a later diagnostic archive.")
        async with lock:
            ensure_idle()
            try:
                expected=audio_runner.refetch_target(rid,req.pair)
                device=await research_identity(expected["ip"])
                return await audio_runner.refetch(rid,req.pair,device)
            except (ValueError,OSError) as exc:
                raise HTTPException(400,str(exc)) from exc

    @app.get("/api/audio-tests/runs/{rid}/files/{name}")
    async def audio_test_file(rid: str,name: str):
        try:path=audio_runner.file(rid,name)
        except (ValueError,OSError) as exc:raise HTTPException(404,"Evidence file not available.") from exc
        # The ZIP or raw file may contain private information. Never serve as HTML.
        return FileResponse(path,media_type="application/octet-stream",filename=name)

    @app.post("/api/scan")
    async def scan_device(req: Target):
        async with lock:
            return await scan(await refresh(target(req.ip)))

    @app.post("/api/console")
    async def console(req: Console):
        if req.command not in COMMANDS:
            if not experimental or not req.confirm:
                raise HTTPException(403, "Unlisted commands need experimental mode and explicit confirmation.")
            if not re.fullmatch(r"[A-Za-z0-9_:. +,/-]+", req.command):
                raise HTTPException(400, "Unsupported experimental command characters.")
        async with lock:
            d = await refresh(target(req.ip))
            report = await network.command(d["ip"], d["scheme"], req.command)
            store.record(d, [report])
        return report

    @app.post("/api/upnp")
    async def upnp(req: Target):
        async with lock:
            d = target(req.ip)
            if not d.get("location"):
                try:
                    location = (await asyncio.to_thread(network.ssdp_search)).get(d["ip"])
                except OSError as exc:
                    raise HTTPException(502, str(exc)) from exc
                if not location:
                    raise HTTPException(404, "No SSDP description for this IP; check LAN multicast.")
                d["location"] = location
                store.save_device(d)
            try:
                return await network.inspect_upnp(d["ip"], d["location"])
            except (ValueError, OSError, httpx.HTTPError, TimeoutError, network.ET.ParseError) as exc:
                raise HTTPException(502, str(exc) or type(exc).__name__) from exc

    @app.post("/api/snapshots")
    async def capture(req: SnapshotRequest):
        payload = {}
        async with lock:
            for ip in dict.fromkeys(req.ips):
                d = await refresh(target(ip))
                reports = await scan(d)
                payload[ip] = {"identity": {"uuid": d["uuid"], "firmware": d["firmware"], "model": d["model"]},
                               "commands": {r["command"]: {"outcome": r["outcome"], "data": r["data"]}
                                            for r in reports}}
            id = store.snapshot(req.label, payload)
        return store.get_snapshot(id)

    @app.get("/api/snapshots")
    def snapshots():
        return store.snapshots()

    @app.get("/api/snapshots/{snapshot_id}")
    def snapshot_detail(snapshot_id: int):
        item = store.get_snapshot(snapshot_id)
        if not item:
            raise HTTPException(404, "Snapshot not found.")
        return item

    @app.post("/api/compare")
    def compare(req: CompareRequest):
        a, b = store.get_snapshot(req.before), store.get_snapshot(req.after)
        if not a or not b:
            raise HTTPException(404, "Snapshot not found.")
        return state_diff(a["payload"], b["payload"], req.ignore_volatile)

    @app.get("/api/observations")
    def observations():
        return store.observations()

    @app.get("/api/export")
    def export():
        return JSONResponse({"version": __version__, "devices": store.devices(), "catalog": entries(),
                             "observations": store.observations(), "snapshots": [
                                 store.get_snapshot(s["id"]) for s in store.snapshots()]},
                            headers={"Content-Disposition": 'attachment; filename="openwiim-lab.json"'})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
