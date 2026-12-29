import argparse
import os
from pathlib import Path
import uvicorn

from .app import create_app
from .maintenance import uvicorn_log_config


def main():
    parser = argparse.ArgumentParser(description="OpenWiiM Lab")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=23913)
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1") and not os.getenv("OPENWIIM_PASSWORD"):
        parser.error("Set OPENWIIM_PASSWORD before binding to the LAN, or use SSH forwarding.")
    db = Path(os.environ.get("OPENWIIM_DB", "data/lab.sqlite3")).resolve()
    # New log files and rotations must remain private.
    os.umask(0o077)
    uvicorn.run(create_app(), host=args.host, port=args.port, proxy_headers=False,
                log_config=uvicorn_log_config(db.parent / "service.log"))


if __name__ == "__main__":
    main()
