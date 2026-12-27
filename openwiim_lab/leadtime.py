"""Experimental, optional pywiim adapter for WMRM group audio delay.

Readings are known for WMRM 4.2 (scalar) and 4.3 (object).
No device settings are changed by discovery or reads.
"""
import argparse
import asyncio
import ipaddress
import json
import re
import sys

GET_LEADTIME = "multiroom:ConfigGet:leadtime"
SET_LEADTIME = "multiroom:ConfigSet:leadtime:"
# Conservative lab choices, not a claim about the firmware's supported range.
TRIAL_VALUES = (600, 800)


def normalize_leadtime(value):
    """Return a non-negative integer, rejecting unsupported/error responses."""
    if isinstance(value, dict):
        if value.get("status", "OK") != "OK" or value.get("error"):
            raise ValueError("Device rejected leadtime query.")
        value = value.get("leadtime")
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}", value.strip()):
        value = int(value.strip())
    if type(value) is not int or not 0 <= value <= 999999999:
        raise ValueError("Unsupported or malformed leadtime response.")
    return value


async def get_leadtime(client):
    return normalize_leadtime(await client.send_command(GET_LEADTIME))


async def set_leadtime(client, value, *, expected, confirm=False):
    """Opt-in compare-before-write and readback; never retries or rolls back here.

    The dependency's own transport retry policy still applies. Writes are
    experimental and may interrupt audio; only observed lab values are accepted.
    """
    if not confirm:
        raise ValueError("Explicit confirmation required.")
    if type(value) is not int or value not in TRIAL_VALUES:
        raise ValueError("Experimental setter accepts only 600 or 800.")
    if type(expected) is not int or expected not in TRIAL_VALUES:
        raise ValueError("Expected current value must be 600 or 800.")
    before = await get_leadtime(client)
    if before != expected:
        raise ValueError(f"Current leadtime {before} differs from expected {expected}; no write.")
    if before == value:
        return {"before": before, "requested": value, "after": before,
                "verified": True, "write_attempted": False, "outcome": "unchanged"}
    result = {"before": before, "requested": value, "after": None,
              "verified": False, "write_attempted": True}
    try:
        # Only one invocation at this layer. Do not retry or auto-restore.
        await client.send_command(SET_LEADTIME + str(value))
    except Exception as exc:
        result["write_error"] = type(exc).__name__
    try:
        result["after"] = await get_leadtime(client)
        result["verified"] = result["after"] == value
    except Exception as exc:
        result["readback_error"] = type(exc).__name__
    result["outcome"] = "verified" if result["verified"] else "unverified"
    return result


def private_ipv4(value):
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use a numeric private IPv4 address.") from exc
    if not any(ip in ipaddress.ip_network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise argparse.ArgumentTypeError("Only RFC1918 addresses are supported.")
    return str(ip)


async def run(args):
    try:
        from pywiim import WiiMClient
    except ImportError as exc:
        raise RuntimeError("Run using a virtual environment with pywiim installed.") from exc
    # Auto-negotiate port/protocol as verified on the owner's A10 MkII.
    client = WiiMClient(args.ip, timeout=5)
    try:
        status = await client.send_command("getStatusEx")
        if not isinstance(status, dict) or not (status.get("uuid") or status.get("UUID")):
            raise ValueError("Unable to identify a LinkPlay device; no write.")
        output = {"ip": args.ip, "name": status.get("DeviceName"),
                  "wmrm_version": status.get("wmrm_version"),
                  "firmware": status.get("FW_Release_version") or status.get("firmware")}
        if args.set is None:
            output["leadtime"] = await get_leadtime(client)
            print(json.dumps(output, indent=2))
            return 0
        output.update(await set_leadtime(client, args.set, expected=args.expect,
                                         confirm=args.confirm))
        print(json.dumps(output, indent=2))
        return 0 if output["verified"] else 1
    finally:
        await client.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ip", type=private_ipv4)
    parser.add_argument("--set", type=int, choices=TRIAL_VALUES,
                        help="Experimental write; may interrupt group playback.")
    parser.add_argument("--expect", type=int, choices=TRIAL_VALUES,
                        help="Expected current value, required for writes.")
    parser.add_argument("--confirm", action="store_true", help="Explicitly allow a write.")
    args = parser.parse_args(argv)
    if args.set is not None and (args.expect is None or not args.confirm):
        parser.error("--set requires --expect and --confirm")
    if args.set is None and (args.expect is not None or args.confirm):
        parser.error("--expect and --confirm require --set")
    try:
        return asyncio.run(run(args))
    except Exception as exc:
        print(f"Leadtime probe failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
