"""Smart Lab Remote Admin application entry point."""
from __future__ import annotations

import os
import sys

from server import create_app

app = create_app()


def main() -> None:
    host = os.environ.get("LAB_HOST", "127.0.0.1")
    port = int(os.environ.get("LAB_PORT", "5000"))
    cert = os.environ.get("LAB_TLS_CERT")
    key = os.environ.get("LAB_TLS_KEY")
    allow_insecure_lan = os.environ.get("LAB_ALLOW_INSECURE_LAN") == "1"

    if host not in {"127.0.0.1", "localhost", "::1"} and not (cert and key) and not allow_insecure_lan:
        print(
            "Refusing to expose the Admin server on the network without HTTPS.\n"
            "Ask your college IT administrator for a TLS certificate and set\n"
            "LAB_TLS_CERT and LAB_TLS_KEY. For an isolated, approved demo only,\n"
            "LAB_ALLOW_INSECURE_LAN=1 explicitly enables HTTP on the LAN.",
            file=sys.stderr,
        )
        raise SystemExit(2)

    ssl_context = (cert, key) if cert and key else None
    if host not in {"127.0.0.1", "localhost", "::1"} and not ssl_context:
        print("WARNING: HTTP is enabled on the LAN for an approved isolated demo.")

    print("Smart Lab Remote Admin release: token-fix-v5")
    print(f"Smart Lab Remote Admin listening on {host}:{port}")
    app.run(host=host, port=port, debug=False, threaded=True, ssl_context=ssl_context)


if __name__ == "__main__":
    main()
