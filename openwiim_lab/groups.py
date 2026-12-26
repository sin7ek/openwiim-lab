"""Interpret observed grouping fields conservatively, without sending controls."""

ACTIVE_COMMAND = "multiroom:getSlaveList"
SAVED_COMMAND = "multiroom:getnamegrouplist"
STATUS_COMMAND = "getStatusEx"

MODES = {-1: "ungrouped", 0: "multiroom", 3: "home_theater"}
CHANNELS = {0: "Stereo", 1: "Left", 2: "Right"}


def integer(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.lstrip("-").isdigit():
        try:
            return int(value)
        except ValueError:
            pass
    return None


def as_dict(report):
    if report and report.get("outcome") == "json" and isinstance(report.get("data"), dict):
        return report["data"]
    return None


def role(mode, group_channel, channel):
    if mode == "home_theater":
        if group_channel == 3:
            return "Center"
        if group_channel == 10:
            return "Surround pair"
        if group_channel in (11, 12, 13):
            return {11: "Height left (APK candidate)", 12: "Height right (APK candidate)", 13: "Height pair (topology verified)"}[group_channel]
        return "Unknown theater role"
    if mode == "multiroom" and group_channel == -1 and channel == 3:
        return "Retained channel 3 (not a theater role)"
    return CHANNELS.get(channel, "Unknown channel")


def normalize(device, status_report, group_report, saved_report=None):
    status = as_dict(status_report)
    data = as_dict(group_report)
    warnings = []
    follower = status is not None and integer(status.get("group")) == 1
    group_type = integer(data.get("group_type")) if data is not None else None
    count = integer(data.get("slaves")) if data is not None else None
    surround = integer(data.get("surround")) if data is not None else None
    if follower:
        mode = "follower"
        warnings.append("Selected player is a follower. Select its reported leader for the full topology.")
    elif data is None or group_type is None or count is None or count < 0:
        mode = "unknown"
        warnings.append("Group response is unavailable or missing required fields; not proof of standalone mode.")
    elif group_type == -1 and count == 0:
        mode = "ungrouped"
    elif group_type in (0, 3) and count > 0:
        mode = MODES[group_type]
    else:
        mode = "unknown"
        warnings.append("Unverified group type or inconsistent member count; inspect raw fields.")
    if status is None:
        warnings.append("Device role could not be independently checked.")
    members = []
    rows = data.get("slave_list", []) if data is not None else []
    if not isinstance(rows, list):
        warnings.append("Member list has an unexpected format.")
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            warnings.append("Ignored a malformed member entry.")
            continue
        ch, gc = integer(row.get("channel")), integer(row.get("group_channel"))
        members.append({"name": row.get("name"), "ip": row.get("ip"), "uuid": row.get("uuid"),
                        "channel": ch, "group_channel": gc, "role": role(mode, gc, ch),
                        "volume": integer(row.get("volume")), "mute": integer(row.get("mute"))})
    if count is not None and count != len(members):
        warnings.append("Reported follower count and member list differ; topology may be incomplete.")
    # UUID first: addresses can change; sort by stable identity, not list order.
    members.sort(key=lambda m: (str(m["uuid"] or m["ip"] or m["name"] or ""), str(m["ip"] or "")))
    saved = as_dict(saved_report)
    profiles = saved.get("grouplist") if saved is not None else None
    if profiles is not None and not isinstance(profiles, list):
        profiles = None
    # Saved profiles are deliberately not interpreted as active membership.
    profile_data = {"outcome": saved_report.get("outcome") if saved_report else "not_requested",
                    "current_group_id": saved.get("current_group_id") if saved is not None else None,
                    "profiles": profiles}
    topology = {"mode": mode, "group_type": group_type, "surround": surround,
                "member_count": count, "leader_ip": status.get("master_ip") if follower else device["ip"],
                "leader_uuid": status.get("master_uuid") if follower else device.get("uuid"),
                "members": members, "warnings": warnings}
    # Exclude playback, volume, WiFi and timing noise from topology events.
    signature = {k: topology[k] for k in ("mode", "group_type", "surround", "member_count", "leader_ip", "leader_uuid")}
    signature["members"] = [{k: m[k] for k in ("uuid", "ip", "name", "channel", "group_channel", "role")} for m in members]
    signature["saved_group_id"] = profile_data["current_group_id"]
    signature["saved_outcome"] = profile_data["outcome"]
    # Preserve configuration changes while ignoring profile update timestamps.
    if profiles is not None:
        canonical_profiles = []
        for profile in profiles:
            if not isinstance(profile, dict):
                continue
            item = {k: profile.get(k) for k in ("group_id", "group_name", "group_type", "channel")}
            followers = profile.get("slavelist")
            item["members"] = sorted(
                [{k: m.get(k) for k in ("uuid", "name", "channel", "group_channel")}
                 for m in followers if isinstance(m, dict)], key=lambda m: str(m["uuid"] or m["name"] or "")
            ) if isinstance(followers, list) else None
            canonical_profiles.append(item)
        signature["profiles"] = sorted(canonical_profiles, key=lambda p: str(p["group_id"] or p["group_name"] or ""))
    else:
        signature["profiles"] = None
    return {"device": {k: device.get(k) for k in ("ip", "name", "model", "firmware", "uuid")},
            "topology": topology, "saved": profile_data, "signature": signature,
            "raw": {STATUS_COMMAND: status_report, ACTIVE_COMMAND: group_report, SAVED_COMMAND: saved_report}}
