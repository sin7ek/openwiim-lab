"""Read-only extended channel research, separate from the control allowlist."""
from copy import deepcopy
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
            "warnings": ["No profile was created or activated. This is not a POST payload.",
                         "Height role 13 is APK evidence only; firmware and native height audio are unverified.",
                         "The backup is a research record, not a validated restore procedure."]}
