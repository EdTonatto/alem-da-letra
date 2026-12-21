import argparse
import os
import socket
import threading
import webbrowser
import uvicorn


def listener(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        sock.listen(128)
        return sock
    except OSError:
        sock.close()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--desktop", action="store_true")
    args = parser.parse_args()
    port = int(os.environ.get("STUDIO_PORT", "8767"))
    if args.desktop:
        if not os.environ.get("STUDIO_TOKEN") or not os.environ.get("STUDIO_HOME"):
            raise SystemExit("Desktop session configuration missing.")
        sockets = [listener(port)]
        # Both listeners share the SAME application, workers and persistent store.
        # A separate ingress distinguishes real desktop requests from Serve proxy requests.
        os.environ["STUDIO_MOBILE_PORT"] = ""
        try:
            if port != 8768:
                sockets.append(listener(8768))
                os.environ["STUDIO_MOBILE_PORT"] = "8768"
        except OSError:
            pass  # Another process uses the companion port; desktop stays functional.
        try:
            uvicorn.Server(uvicorn.Config("studio.app:app", access_log=False, proxy_headers=False)).run(sockets=sockets)
        finally:
            for sock in sockets:
                sock.close()
    else:
        os.environ.pop("STUDIO_MOBILE_PORT", None)
        timer = threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}"))
        timer.daemon = True
        timer.start()
        uvicorn.run("studio.app:app", host="127.0.0.1", port=port, access_log=False)
