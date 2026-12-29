"""Fixed local player controls; read back actual state, never infer success from ACK."""
import re

from .groups import integer, as_dict, STATUS_COMMAND, ACTIVE_COMMAND
from .group_control import uuid_key


def player_state(report):
    data = as_dict(report) or {}
    volume = integer(data.get("vol"))
    mute = integer(data.get("mute"))
    return {"volume": volume if volume is not None and 0 <= volume <= 100 else None,
            "mute": mute if mute in (0, 1) else None}


def topology_mode(sample):
    """Require consistent leader/member state; recognize documented A31 empty list."""
    status = as_dict(sample["raw"][STATUS_COMMAND]) or {}
    raw = as_dict(sample["raw"][ACTIVE_COMMAND]) or {}
    t = sample["topology"]
    count = t["member_count"]
    if integer(status.get("group")) == 1:
        return "follower"
    if integer(status.get("group")) != 0 or count is None or count != len(t["members"]):
        return "unknown"
    if t["mode"] in ("ungrouped", "multiroom", "home_theater"):
        return t["mode"]
    # Some releases omit group_type. An explicit empty list plus group=0
    # confirms no active followers, not the absence of saved theatre profiles.
    version = str(raw.get("wmrm_version", status.get("wmrm_version")))
    if "group_type" not in raw and version in ("4.2", "4.3"):
        if count == 0 and raw.get("slave_list", []) == [] and t["surround"] in (None, 0):
            return "ungrouped"
        # Older 4.2 stereo-only lists and explicit modern ordinary group roles.
        if count > 0 and t["surround"] in (None, 0) and all(
            m["group_channel"] in ((None, -1) if version == "4.2" else (-1,))
            and m["channel"] in (0, 1, 2) for m in t["members"]
        ):
            return "multiroom"
    return "unknown"


def member_matches(member, device):
    return member.get("ip") == device["ip"] and bool(uuid_key(member.get("uuid"))) and uuid_key(member["uuid"]) == uuid_key(device.get("uuid"))


def join_command(leader, mode):
    if mode == "legacy":
        return f'ConnectMasterAp:JoinGroupMaster:eth{leader["ip"]}:wifi0.0.0.0'
    if mode == "modern":
        uuid = leader.get("uuid", "")
        if not isinstance(uuid, str) or not re.fullmatch(r"[a-fA-F0-9]{12,64}", uuid):
            raise ValueError("Leader does not report a valid modern group UUID.")
        return f'multiroom:JoinGroup:IP={leader["ip"]}:uuid={uuid}'
    raise ValueError("Unknown group join API.")
