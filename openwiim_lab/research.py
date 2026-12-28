"""Extended-channel preview and opt-in append planning/verification."""
from copy import deepcopy
import hashlib
import json
import os
import time
from uuid import uuid4

from .groups import ACTIVE_COMMAND, SAVED_COMMAND, STATUS_COMMAND, as_dict, integer
from .group_control import profile_plan, uuid_key, MAX_MEMBERS

APK_VERSION = "3.6.15.261208"
# These exact commands are traced to existing app read paths. None is a
# hardware-confirmed height test, nor does a positive response prove decoding.
PROBES = (
    (STATUS_COMMAND, "Device identity and advertised fields"),
    (ACTIVE_COMMAND, "Active group topology"),
    (SAVED_COMMAND, "Complete saved-profile response"),
    ("GetAcousticCapability", "Acoustic capability blocks"),
    ("multiroom:ConfigGet:leadtime", "Group lead time"),
    ("multiroom:ConfigGet:realtime_cache_limit", "Realtime cache limit"),
    ("multiroom:get_source_cache_time", "Source-specific group cache"),
    ("multiroom:subwooferGetPairInfo", "Subwoofer pairing info"),
    ('EQGetChannels:{"profile":"TV","channels":[3,4]}', "Bar height EQ channels — TV"),
    ('EQGetChannels:{"profile":"Music","channels":[3,4]}', "Bar height EQ channels — Music"),
)


def app_model_hint(project):
    if project == "WiiM_Ultimate":
        return "external_height_ui", "External height-setup listed for this project in bundled APK settings."
    if project in ("WiiM_Bar", "WiiM_Bar_Demo", "WiiM_Bar_CN"):
        return "bar_height_audio_ui", "Bar height-audio settings listed; external height setup is not listed."
    if project:
        return "not_listed", "External height setup is not listed for this project in the bundled APK settings."
    return "unknown", "Project not reported; app model gate cannot be evaluated."


def summarize(device, reports):
    by_name = {r["command"]: r for r in reports}
    status = as_dict(by_name.get(STATUS_COMMAND)) or {}
    project = status.get("project")
    if not isinstance(project, str):
        project = None
    gate, explanation = app_model_hint(project)
    saved = as_dict(by_name.get(SAVED_COMMAND)) or {}
    profiles = saved.get("grouplist")
    if not isinstance(profiles, list):
        profiles = []
    profiles = [{"group_id": p.get("group_id"), "group_name": p.get("group_name"),
                 "group_type": integer(p.get("group_type"))}
                for p in profiles if isinstance(p, dict)]
    return {"device": device, "apk_version": APK_VERSION, "project": project,
            "model_gate": gate, "model_gate_note": explanation,
            "firmware_height_support": "unknown", "height_audio_verified": False,
            "profiles": profiles, "probes": reports}


def preview_height_pair(leader, saved_report, group_id, candidate, devices):
    """Build an isolated proposal and backup in memory. Never send or persist it."""
    saved = as_dict(saved_report)
    base = profile_plan(saved_report, group_id, leader, devices)
    if base["group_type"] != 3 or sorted(base["roles"].values()) != [3, 10]:
        raise ValueError("Select an existing Home Theater profile with one center and one surround pair.")
    if len(base["slavelist"]) >= MAX_MEMBERS:
        raise ValueError("Too many members.")
    key = uuid_key(candidate.get("uuid"))
    if (not key or len(key) > 24 or key == uuid_key(leader.get("uuid")) or key in base["roles"]
            or candidate["ip"] == leader["ip"] or any(m["ipv4"] == candidate["ip"] for m in base["slavelist"])):
        raise ValueError("Select a different registered player for the height pair.")
    if sum(uuid_key(d.get("uuid")) == key for d in devices) != 1:
        raise ValueError("Height player UUID is ambiguous.")
    original = next(p for p in saved["grouplist"] if isinstance(p, dict) and p.get("group_id") == group_id)
    proposal = deepcopy(original)
    proposal["group_id"] = str(uuid4()).upper()
    proposal["group_name"] = "Height pair experiment (draft)"
    proposal["channel"] = 0
    proposal.pop("update_time", None)  # Not an executable save request.
    proposal["slavelist"].append({"name": candidate.get("name") or candidate["ip"],
                                  "uuid": candidate["uuid"], "ipv4": candidate["ip"], "channel": 13})
    return {"status": "dry_run_only", "writes_sent": 0, "apk_version": APK_VERSION,
            "leader": leader, "height_candidate": candidate,
            "original_saved_response": deepcopy(saved), "proposed_profile": proposal,
            "revision": profile_revision(saved, leader, group_id, candidate),
            "warnings": ["No profile was created or activated. This is not a POST payload.",
                         "Height role 13 membership was hardware-verified; independent height audio is unverified.",
                         "The backup is a research record, not a validated restore procedure."]}

def profile_revision(saved, leader, base_id, candidate):
    value = [saved, leader["ip"], leader["uuid"], base_id, candidate["ip"], candidate["uuid"]]
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def profile_index(saved):
    if not isinstance(saved, dict) or not isinstance(saved.get("grouplist"), list):
        raise ValueError("Saved profile list unavailable.")
    items = saved["grouplist"]
    if len(items) > 64 or any(not isinstance(p, dict) or not isinstance(p.get("group_id"), str)
                              or not p["group_id"] for p in items):
        raise ValueError("Malformed or oversized profile list.")
    indexed = {p["group_id"]: p for p in items}
    if len(indexed) != len(items) or "current_group_id" not in saved or not isinstance(saved["current_group_id"], str):
        raise ValueError("Ambiguous profiles or missing current group ID.")
    return indexed


def plan_height_create(leader, saved_report, base_id, candidate, devices, revision, name):
    preview = preview_height_pair(leader, saved_report, base_id, candidate, devices)
    saved = preview["original_saved_response"]
    originals = profile_index(saved)
    if revision != preview["revision"]:
        raise ValueError("The saved profile list or selection changed. Build a fresh dry run.")
    name = name.strip()
    if not name or len(name) > 64 or not name.isprintable():
        raise ValueError("Enter a printable profile name of 1–64 characters.")
    if any(str(p.get("group_name", "")).casefold() == name.casefold() for p in originals.values()):
        raise ValueError("That profile name already exists; choose a different name.")
    if len(originals) >= 64:
        raise ValueError("Too many existing profiles.")
    proposal = preview["proposed_profile"]
    proposal["group_name"] = name
    proposal["update_time"] = str(int(time.time()))
    # The physical saved list stores members by UUID/role, without a transient IP.
    for member in proposal["slavelist"]:
        member.pop("ipv4", None)
    if proposal["group_id"] in originals:
        raise ValueError("Generated profile ID conflicts with an existing profile.")
    payload = deepcopy(saved)
    payload["grouplist"].append(proposal)
    return payload, proposal


def verify_height_create(before, after, proposal):
    """Exact preservation of existing entries and current profile; no auto-restore."""
    try:
        old, new = profile_index(before), profile_index(after)
        ident = proposal["group_id"]
        saved = new.get(ident)
        if set(new) != set(old) | {ident} or any(new[k] != v for k, v in old.items()):
            return False
        if before["current_group_id"] != after["current_group_id"] or not saved:
            return False
        # Ignore optional receiver IP and member order in the newly added profile only.
        def members(p):
            return sorted(({k:v for k,v in m.items() if k != "ipv4"} for m in p["slavelist"]),
                          key=lambda m: m["uuid"])
        return (all(saved.get(k) == proposal[k] for k in ("group_id","group_name","group_type","channel"))
                and members(saved) == members(proposal))
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def plan_height_delete(leader, saved_report, group_id, revision=None):
    """Only remove an inactive, explicitly lab-named role-13 profile."""
    saved = as_dict(saved_report)
    indexed = profile_index(saved)
    selected = indexed.get(group_id)
    if selected is None or group_id == saved["current_group_id"]:
        raise ValueError("Select an existing inactive profile; activate another profile first.")
    members = selected.get("slavelist")
    if (not str(selected.get("group_name", "")).casefold().startswith("openwiim 5.1.2")
            or integer(selected.get("group_type")) != 3 or not isinstance(members, list)
            or not any(isinstance(m, dict) and integer(m.get("channel")) == 13 for m in members)):
        raise ValueError("Only OpenWiiM 5.1.2 role-13 test profiles may be deleted.")
    digest = hashlib.sha256(json.dumps([saved, leader["ip"], leader["uuid"], group_id],
                                       sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if revision is not None and revision != digest:
        raise ValueError("Profile list changed. Preview the deletion again.")
    payload = deepcopy(saved)
    payload["grouplist"] = [p for p in payload["grouplist"] if p["group_id"] != group_id]
    return payload, deepcopy(selected), digest


def verify_height_delete(before, after, group_id):
    try:
        old, new = profile_index(before), profile_index(after)
        return (group_id in old and group_id not in new
                and new == {k:v for k,v in old.items() if k != group_id}
                and before["current_group_id"] == after["current_group_id"])
    except (ValueError, KeyError, TypeError):
        return False


def backup_profiles(directory, saved, leader, proposal, operation="height-create"):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = operation + "-" + str(uuid4()) + ".json"
    path = directory / name
    record = {"leader":leader, "original_saved_response":saved, "proposed_profile":proposal, "operation":operation}
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
        json.dump(record, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    return name
