"""Summarize bounded Master V2 report JSON without raw diagnostics or identifiers."""
import json
import math

MAX_INPUT = 2_000_000

def finite(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None

def analyze(raw):
    if not raw or len(raw) > MAX_INPUT:
        raise ValueError("Master report must be below 2 MB.")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid Master V2 JSON.") from exc
    if not isinstance(data, dict) or data.get("version") != "2.0.0-experimental":
        raise ValueError("Unexpected Master V2 report schema.")
    settings = data.get("settings")
    if not isinstance(settings, dict):
        raise ValueError("Report missing settings.")
    rate = settings.get("sample_rate")
    if type(rate) is not int or rate not in (44100, 48000):
        raise ValueError("Unsupported report sample rate.")
    def objects(key):
        rows = data.get(key, [])
        if not isinstance(rows, list) or len(rows) > 20000 or any(not isinstance(p, dict) for p in rows):
            raise ValueError("Invalid report timing samples.")
        return rows
    points = objects("input_timing")
    queue = (objects("virtual_queue_samples") or [{}])[-1]
    final = next((p for p in reversed(points) if p.get("kind") == "final"), {})
    accepted = [finite(p.get("input_residual_ms")) for p in points if p.get("kind") == "sample"]
    accepted = [p for p in accepted if p is not None]
    frames, elapsed = finite(final.get("frames")), finite(final.get("elapsed_ns"))
    unserved, poll = finite(queue.get("unserved_frames")), finite(queue.get("max_poll_ns"))
    codec = settings.get("codec", "mp3")
    header_mode = settings.get("pcm_header", "native")
    if header_mode not in ("native","divide10") or (header_mode=="divide10" and codec!="pcm"):
        raise ValueError("Invalid PCM header experiment settings")
    hdr = data.get("pcm_header_result")
    if not isinstance(hdr,dict):
        hdr = {}
    hdr = {k:finite(hdr.get(k)) for k in ("pcm_records","metadata_records","pending_bytes")}
    failure=data.get("preflight_failure")
    if not (isinstance(failure,dict) and failure.get("code")=="volume_limit"
            and type(failure.get("volume")) is int and type(failure.get("limit")) is int
            and 0<=failure["limit"]<failure["volume"]<=100):
        failure=None
    else:
        failure={k:failure[k] for k in ("code","volume","limit")}
    return dict(
        preflight_failure=failure,
        join_attempted=data.get("join_attempted") if isinstance(data.get("join_attempted"),bool) else None,
        codec=codec if codec in ("mp3", "pcm") else None,
        pcm_header=header_mode, expected_wire_rate=rate//10 if header_mode=="divide10" else rate,
        pcm_header_result=hdr if header_mode=="divide10" else None,
        sample_rate=rate, seconds=finite(settings.get("seconds")),
        bitrate=finite(settings.get("bitrate")),
        queue_frames=finite(settings.get("queue_frames", 2048)),
        sender_pass=data.get("sender_pass") is True,
        join_mode=settings.get("join_mode", "legacy") if settings.get("join_mode", "legacy") in ("legacy","modern") else None,
        join_ack_ok=data.get("join_ack_ok") if isinstance(data.get("join_ack_ok"), bool) else None,
        accepted_frames=frames,
        completion_residual_ms=(elapsed-frames*1_000_000_000//rate)/1e6 if frames is not None and elapsed is not None else None,
        max_abs_accepted_sample_residual_ms=max(map(abs,accepted),default=None),
        accepted_sample_residual_span_ms=max(accepted)-min(accepted) if accepted else None,
        sender_local_stamp_glitches=finite(data.get("sender_local_stamp_glitches")),
        virtual_empty_events=finite(queue.get("empty_events")),
        virtual_unserved_ms=1000*unserved/rate if unserved is not None else None,
        virtual_max_poll_ms=poll/1e6 if poll is not None else None,
        receiver_audio_verified=data.get("receiver_audio_verified") is True,
        receiver_sync_verified=data.get("receiver_sync_verified") is True,
        limitations="Sender report and virtual queue only. Receiver verification flags are self-reported, not a physical measurement by this analyzer."
    )
