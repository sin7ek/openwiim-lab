"""Exact read-only command allowlist; never infer safety from a name prefix."""

from .leadtime import GET_LEADTIME

OFFICIAL = "https://www.wiimhome.com/pdf/HTTP%20API%20for%20WiiM%20Products.pdf"
DISCOVERED = "https://github.com/mjcumming/pywiim/blob/main/docs/design/WIIM_DISCOVERED_APIS.md"
COMMUNITY = "https://forum.wiimhome.com/threads/wiim-http-api-list.9985/"

CURL_RESEARCH = "https://github.com/mjcumming/pywiim/blob/main/docs/testing/CURL_HTTPAPI.md"
GROUP_RESEARCH = "https://github.com/gthibo/wiim-universal-remote/blob/main/docs/WIIM-API.md"

CATALOG = [
    ("getStatusEx", "Device", "Device identity and firmware", OFFICIAL),
    ("getPlayerStatus", "Playback", "Player state", OFFICIAL),
    ("getPlayerStatusEx", "Playback", "Extended player state (compatibility probe)", COMMUNITY),
    ("getSlaveList", "Grouping", "Multiroom followers (legacy spelling)", COMMUNITY),
    ("multiroom:getnamegrouplist", "Grouping", "Saved group definitions and current group ID", "https://cvdlinden.github.io/wiim-httpapi/tags/Multiroom.html"),
    (GET_LEADTIME, "Grouping", "Group audio delay (WMRM scalar or object)", "https://github.com/sin7ek/openwiim-lab/blob/main/docs/LEADTIME_RESEARCH.md"),
    ("multiroom:getSlaveList", "Grouping", "Multiroom followers (alternate syntax)", GROUP_RESEARCH),
    ("getMetaInfo", "Playback", "Current media metadata", CURL_RESEARCH),
    ("getNewAudioOutputHardwareMode", "Audio", "Current output hardware mode", CURL_RESEARCH),
    ("getAudioOutputStatus", "Audio", "Current output status (alternate syntax)", CURL_RESEARCH),
    ('EQGetLV2SourceBandEx:{"EQLevel":2,"source_name":"","pluginURI":"http://moddevices.com/plugins/caps/EqNp"}', "Acoustics", "RoomFit state and active profile", CURL_RESEARCH),
    ("EQv2GetList:http://moddevices.com/plugins/caps/Eq10HP", "Acoustics", "Graphic EQ presets (v2)", CURL_RESEARCH),
    ("EQGetList", "Acoustics", "EQ presets", COMMUNITY),
    ("EQGetStat", "Acoustics", "EQ state", COMMUNITY),
    ("getAudioInputEnable", "Audio", "Enabled audio inputs", DISCOVERED),
    ("getAudioInputCapbility", "Audio", "Input capabilities (original spelling)", DISCOVERED),
    ("getModeRename", "Audio", "Custom input names", DISCOVERED),
    ("GetAcousticCapability", "Acoustics", "Acoustic capability blocks", DISCOVERED),
    ("getAllRoutines", "Device", "Configured routines", DISCOVERED),
    ("getSoundCardModeSupportList", "Audio", "Output hardware capabilities", DISCOVERED),
]
COMMANDS = {row[0] for row in CATALOG}


def entries():
    return [dict(command=c, category=g, description=d, source=s) for c, g, d, s in CATALOG]
