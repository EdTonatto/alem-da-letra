import argparse
import os
import threading
import webbrowser
import uvicorn

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--desktop", action="store_true")
    args=parser.parse_args()
    port=int(os.environ.get("STUDIO_PORT","8767"))
    if args.desktop:
        if not os.environ.get("STUDIO_TOKEN") or not os.environ.get("STUDIO_HOME"):
            raise SystemExit("Desktop session configuration missing.")
    else:
        timer=threading.Timer(1.5, lambda:webbrowser.open(f"http://127.0.0.1:{port}"))
        timer.daemon=True
        timer.start()
    uvicorn.run("studio.app:app", host="127.0.0.1", port=port, access_log=False)
