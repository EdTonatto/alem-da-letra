import threading
import webbrowser
import uvicorn

if __name__ == "__main__":
    timer = threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:8767"))
    timer.daemon = True
    timer.start()
    uvicorn.run("studio.app:app", host="127.0.0.1", port=8767, access_log=False)
