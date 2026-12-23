"""Exact read-only command allowlist; never infer safety from a name prefix."""

OFFICIAL = "https://www.wiimhome.com/pdf/HTTP%20API%20for%20WiiM%20Products.pdf"
DISCOVERED = "https://github.com/mjcumming/pywiim/blob/main/docs/design/WIIM_DISCOVERED_APIS.md"
COMMUNITY = "https://forum.wiimhome.com/threads/wiim-http-api-list.9985/"

CATALOG = [
    ("getStatusEx", "Device", "Device identity and firmware", OFFICIAL),
    ("getPlayerStatus", "Playback", "Player state", OFFICIAL),
    ("getPlayerStatusEx", "Playback", "Extended player state (compatibility probe)", COMMUNITY),
    ("getSlaveList", "Grouping", "Multiroom followers", COMMUNITY),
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
