import argparse
import os
import uvicorn

from .app import create_app


def main():
    parser = argparse.ArgumentParser(description="OpenWiiM Lab")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=23913)
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1") and not os.getenv("OPENWIIM_PASSWORD"):
        parser.error("Set OPENWIIM_PASSWORD before binding to the LAN, or use SSH forwarding.")
    uvicorn.run(create_app(), host=args.host, port=args.port, proxy_headers=False)


if __name__ == "__main__":
    main()
