"""
run_headless.py — Start Optimus with a system tray icon.

    python run_headless.py                 # http://127.0.0.1:8000
    python run_headless.py --port 8081     # another port
    python run_headless.py --no-tray       # no tray icon (e.g. on a server or in CI)

The server only listens on this computer (127.0.0.1) unless you set
OPTIMUS_HOST. A random boot token is generated on every start; the dashboard
link printed below (and the tray's "Open Dashboard") already includes it.
"""
import argparse
import os
import secrets
import sys
import threading
import time
import webbrowser

import uvicorn
from dotenv import load_dotenv

load_dotenv()

ROOT = os.path.dirname(os.path.abspath(__file__))

# Generate a fresh boot token for WebSocket authentication on every start.
os.environ["OPTIMUS_BOOT_TOKEN"] = secrets.token_urlsafe(32)

_remote_url = None
_remote_auth = None


def dashboard_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/?token={os.environ['OPTIMUS_BOOT_TOKEN']}"


def start_backend(host: str, port: int) -> None:
    uvicorn.run("backend.main:app", host=host, port=port)


def start_ngrok(port: int) -> None:
    """Optional public tunnel. Off unless OPTIMUS_ENABLE_NGROK=true."""
    global _remote_url, _remote_auth
    try:
        from pyngrok import ngrok
        import string

        alphabet = string.ascii_letters + string.digits
        password = "".join(secrets.choice(alphabet) for _ in range(16))
        _remote_auth = f"optimus:{password}"
        tunnel = ngrok.connect(port, "http", auth=_remote_auth)
        _remote_url = f"{tunnel.public_url}/?token={os.environ['OPTIMUS_BOOT_TOKEN']}"
        print("WARNING: Optimus is reachable from the internet through ngrok.")
        print("         Use the tray's 'Remote Access Info' to see the link.")
    except Exception as e:
        print(f"Ngrok failed to start: {e}")


def create_icon_image():
    """A simple neon ring for the tray icon."""
    from PIL import Image, ImageDraw

    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((8, 8, size - 8, size - 8), outline=(0, 255, 255, 255), width=4)
    draw.ellipse((28, 28, 36, 36), fill=(0, 255, 255, 255))
    return image


def run_tray(port: int) -> None:
    from pystray import Icon, Menu, MenuItem

    def open_dashboard(icon, item):
        webbrowser.open(dashboard_url(port))

    def view_folder(icon, item):
        if sys.platform == "win32":
            os.startfile(os.path.join(ROOT, "backend"))

    def show_remote_access(icon, item):
        if sys.platform != "win32":
            print(_remote_url or "Ngrok tunnel is not active.")
            return
        import ctypes
        if _remote_url:
            msg = f"URL: {_remote_url}\nLogin: {_remote_auth}"
            ctypes.windll.user32.MessageBoxW(0, msg, "Optimus Remote Access", 0x40)
        else:
            ctypes.windll.user32.MessageBoxW(0, "Ngrok tunnel is not active.", "Optimus Remote Access", 0x10)

    def quit_app(icon, item):
        icon.stop()
        os._exit(0)

    menu = Menu(
        MenuItem("Open Dashboard", open_dashboard, default=True),
        MenuItem("Remote Access Info", show_remote_access),
        MenuItem("Open Backend Folder", view_folder),
        MenuItem("Quit", quit_app),
    )
    Icon("Optimus", create_icon_image(), "Optimus", menu).run()


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the Optimus assistant.")
    parser.add_argument("--host", default=os.getenv("OPTIMUS_HOST", "127.0.0.1"),
                        help="Address to listen on (default 127.0.0.1, this computer only).")
    parser.add_argument("--port", type=int, default=int(os.getenv("OPTIMUS_PORT", "8000")))
    parser.add_argument("--no-tray", action="store_true", help="Run without the system tray icon.")
    args = parser.parse_args()
    os.environ["OPTIMUS_PORT"] = str(args.port)

    password = os.getenv("OPTIMUS_MASTER_PASSWORD", "")
    if not password or password == "CHANGE_ME_IN_PRODUCTION":
        sys.exit("OPTIMUS_MASTER_PASSWORD is not set. Copy .env.example to .env and choose a password first.")

    if args.host not in ("127.0.0.1", "localhost"):
        print(f"WARNING: listening on {args.host}; other devices on your network can reach Optimus.")

    threading.Thread(target=start_backend, args=(args.host, args.port), daemon=True).start()
    if os.getenv("OPTIMUS_ENABLE_NGROK", "false").lower() == "true":
        threading.Thread(target=start_ngrok, args=(args.port,), daemon=True).start()

    time.sleep(1)
    print("\n" + "=" * 60)
    print(" OPTIMUS IS ONLINE")
    print("=" * 60)
    print(" Open your dashboard here:")
    print(f" -> {dashboard_url(args.port)}\n")

    if args.no_tray:
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return
    else:
        run_tray(args.port)


if __name__ == "__main__":
    main()
