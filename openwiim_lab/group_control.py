"""Conservative activation of existing saved profiles (no profile editing)."""
import json

from .groups import integer, as_dict, MODES
from .network import local_ip

ACTIVATE_PREFIX = "multiroom:setcurrentnamegroup:"
VERIFIED_TYPES = {0, 3}
MAX_MEMBERS = 16


def uuid_key(value):
    return value.upper() if isinstance(value, str) and value else None


def profile_plan(saved_report, group_id, leader, devices, *, allow_height=False):
    saved = as_dict(saved_report)
    profiles = saved.get("grouplist") if saved else None
    if not isinstance(profiles, list):
        raise ValueError("Saved profiles unavailable.")
    matches = [p for p in profiles if isinstance(p, dict) and p.get("group_id") == group_id]
    if len(matches) != 1 or group_id in ("", "-1"):
        raise ValueError("Select exactly one existing saved profile.")
    profile = matches[0]
    kind = integer(profile.get("group_type"))
    if kind not in VERIFIED_TYPES:
        raise ValueError("Only verified multiroom and Home Theater profiles can be activated.")
    members = profile.get("slavelist")
    if not isinstance(members, list) or not 1 <= len(members) <= MAX_MEMBERS:
        raise ValueError("Unsupported saved member count.")
    seen, resolved, roles = set(), [], {}
    for member in members:
        if not isinstance(member, dict):
            raise ValueError("Malformed saved member.")
        uuid = member.get("uuid")
        key = uuid_key(uuid)
        if not key or len(uuid) > 24 or key in seen or key == uuid_key(leader.get("uuid")):
            raise ValueError("Unsupported, duplicate or leader member UUID.")
        seen.add(key)
        role = integer(member.get("channel"))
        if kind == 3 and role not in ((3, 10, 13) if allow_height else (3, 10)):
            if role == 13:
                raise ValueError("Role 13 requires OPENWIIM_HEIGHT_CONTROL=1.")
            raise ValueError("Only Center, Surround pair and opt-in Height pair (13) roles are enabled.")
        if kind == 0 and role != -1:
            raise ValueError("Unsupported saved multiroom channel.")
        matches = [d for d in devices if uuid_key(d.get("uuid")) == key]
        if len(matches) != 1:
            raise ValueError("Register each saved member by its current IP; UUID must be unique.")
        ip = local_ip(matches[0]["ip"])
        if ip == leader["ip"] or any(d["ipv4"] == ip for d in resolved):
            raise ValueError("Duplicate or leader member address.")
        resolved.append({"ipv4": ip, "uuid": uuid})
        roles[key] = role
    return {"group_id": group_id, "group_name": profile.get("group_name"),
            "group_type": kind, "slavelist": resolved, "roles": roles}


def activation_command(plan):
    return ACTIVATE_PREFIX + json.dumps({k: plan[k] for k in ("group_id", "slavelist")},
                                        separators=(",", ":"), ensure_ascii=True)


def verified(plan, sample):
    topology = sample["topology"]
    members = topology["members"]
    return (sample["saved"]["current_group_id"] == plan["group_id"]
            and topology["mode"] == MODES[plan["group_type"]]
            and topology["member_count"] == len(plan["roles"]) == len(members)
            and {uuid_key(m["uuid"]): m["group_channel"] for m in members} == plan["roles"])
