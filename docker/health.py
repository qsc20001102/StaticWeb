import http.client
import os
import ssl


def live():
    for port, path in [(8000, "/live"), (8080, "/live"), (8001, "/health/live")]:
        if port == 8000 and os.getenv("ADMIN_DIRECT_HTTPS") == "true":
            # This loopback liveness check has no browser, identity or credentials.
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            conn = http.client.HTTPSConnection(
                "127.0.0.1", port, timeout=2, context=context
            )
        else:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        conn.request(
            "GET",
            path,
            headers={"Host": os.getenv("ALLOWED_HOSTS", "localhost").split(",")[0]},
        )
        if conn.getresponse().status not in (200, 204):
            raise SystemExit(1)
        conn.close()


if __name__ == "__main__":
    live()
