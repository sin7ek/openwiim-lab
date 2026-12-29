"""Shared eight-input, four-stereo-output matrix contract (no transport changes)."""
import math

CHANNELS = ("FL", "FR", "C", "LFE", "SL", "SR", "HL", "HR")
PAIRS = ("front", "center-sub", "surround", "height")

def preset(name="reference"):
    result = {pair: [[float(i == 2*p+c) for i in range(8)] for c in range(2)]
              for p, pair in enumerate(PAIRS)}
    if name == "theater":
        # -6.02 dB on each contributor, unity worst-case sum at zero input gains.
        result["front"] = [[.5,0,0,.5,0,0,0,0], [0,.5,0,.5,0,0,0,0]]
        result["center-sub"] = [[0,0,1,0,0,0,0,0], [0,0,1,0,0,0,0,0]]
    elif name != "reference":
        raise ValueError("Unknown PCM matrix preset")
    return result

def validate(matrix):
    if not isinstance(matrix, dict) or set(matrix) != set(PAIRS):
        raise ValueError("Matrix requires all four stereo pairs")
    for pair, rows in matrix.items():
        if not isinstance(rows, list) or len(rows) != 2:
            raise ValueError(f"{pair}: matrix requires two output rows")
        for row in rows:
            if not isinstance(row, list) or len(row) != 8 or any(
                type(x) not in (int,float) or not math.isfinite(x) or not -1 <= x <= 1 for x in row):
                raise ValueError("Each matrix row needs eight finite coefficients in -1..1")
    return {p: [[float(x) for x in row] for row in matrix[p]] for p in PAIRS}

def label(row):
    return " + ".join(f"{ch}×{w:g}" if w != 1 else ch
                      for ch,w in zip(CHANNELS,row) if w) or "silence"

def headroom(matrix, gains):
    # Conservative peak bound using unity full-scale source signals.
    return {p:[sum(abs(w)*10**(g/20) for w,g in zip(row,gains)) for row in rows]
            for p,rows in matrix.items()}
