"""
AyChess Native Launcher

Creates a native desktop window (using WebView2 on Windows) that loads
the local FastAPI server + React frontend. Feels like Paint, JDownloader, etc.
"""
import sys
import os
import threading
import time
import traceback
import socket
from pathlib import Path

# Use the modern Edge WebView2 renderer. The legacy MSHTML backend does not
# support the modern CSS/JavaScript used by AyChess and can raise signal errors.
os.environ['PYWEBVIEW_GUI'] = 'edgechromium'

import webview

# Import backend modules
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src" / "backend"))

from app.main import app, get_engine, shutdown_engine
import uvicorn


def get_base_dir() -> Path:
    """Get the base directory, works both in development and PyInstaller bundle."""
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS)
    else:
        return Path(__file__).parent.parent.parent


BASE_DIR = Path(sys._MEIPASS if getattr(sys, 'frozen', False) else __file__).parent.parent.parent


class AyChessApp:
    def __init__(self):
        self.server_thread: threading.Thread | None = None
        self.server_ready = threading.Event()
        self.window: webview.Window | None = None
        # Avoid stale sessions: a crashed or older AyChess process may still
        # own port 8000, which can otherwise make this window show the wrong app.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.host = "127.0.0.1"
        self.base_url = f"http://{self.host}:{self.port}"
        self.server_started = False
        self.running = False
        
    def start_server(self):
        """Start FastAPI server in background thread."""
        def run_server():
            print("Starting uvicorn server...")
            uvicorn.run(
                app,
                host=self.host,
                port=self.port,
                # This is a windowed desktop app, so there may be no real console
                # streams. Avoid Uvicorn configuring a console formatter that
                # calls isatty() on a missing stream.
                log_config=None,
                access_log=False,
            )
        
        self.server_thread = threading.Thread(target=run_server, daemon=True)
        self.server_thread.start()
        
        # Wait for server to be ready
        print("Waiting for server to start...")
        for i in range(50):
            try:
                import urllib.request
                urllib.request.urlopen(f"{self.base_url}/api/health", timeout=1)
                print("Server is ready!")
                self.server_started = True
                self.server_ready.set()
                return
            except Exception as e:
                if i % 10 == 0:
                    print(f"  Waiting... ({i+1}/50)")
                time.sleep(0.1)
        
        print("ERROR: Server did not start in time")
    
    def create_window(self):
        """Create the native window."""
        if not self.server_started:
            print("ERROR: Cannot create window, server not started")
            return
            
        print(f"Creating window with URL: {self.base_url}")
        self.window = webview.create_window(
            title="AyChess",
            url=self.base_url,
            width=1000,
            height=700,
            min_size=(800, 600),
            resizable=True,
            text_select=False,
            confirm_close=True,
            background_color="#080f27",
        )
        
        print("Window created successfully")
        
        # Add event handlers for debugging
        if self.window:
            # Open maximized: the window fills the screen above the taskbar and
            # the taskbar stays visible.
            self.window.events.shown += lambda: self.window.maximize()
            self.window.events.shown += lambda: print("Window SHOWN!")
            self.window.events.loaded += lambda: print("Window LOADED!")
            self.window.events.closed += self.on_closed
    
    def on_closed(self):
        """Stop the background engine when the native window is gone."""
        print("Window closing...")
        self.running = False
        shutdown_engine()
    
    def run(self):
        """Run the application."""
        print("=" * 50)
        print("Starting AyChess native app...")
        print(f"Server will run on {self.base_url}")
        print("=" * 50)
        
        # Start backend server
        self.start_server()
        
        if not self.server_started:
            print("ERROR: Server failed to start")
            return
        
        # Create and run native window
        self.create_window()
        
        if self.window is None:
            print("ERROR: Failed to create window")
            return
        
        print("Starting webview event loop...")
        self.running = True
        
        # This blocks until window is closed
        try:
            webview.start(
                func=None,
                debug=False,
                http_server=False,
            )
            print("webview.start() returned")
        except Exception as e:
            print(f"webview.start error: {e}")
            traceback.print_exc()
        
        # Keep main thread alive if webview.start() returns early (WinForms backend issue)
        print("Keeping main thread alive...")
        while self.running and self.window:
            time.sleep(0.5)
            try:
                # Check if window is still alive
                self.window.evaluate_js("1+1")
            except Exception as e:
                print(f"Window appears to be closed: {e}")
                break
        
        print("AyChessApp.run() completed")
        shutdown_engine()


def main():
    # CRITICAL FIX: In PyInstaller frozen mode without a console, sys.stdout/sys.stderr
    # can be None. uvicorn's logging calls .isatty() on them, causing a crash.
    # Provide fallback streams before anything else runs.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w')

    BASE_DIR = Path(sys._MEIPASS if getattr(sys, 'frozen', False) else __file__).parent.parent.parent
    os.chdir(BASE_DIR)
    print(f"Working directory: {BASE_DIR}")
    print(f"Base dir: {BASE_DIR}")
    print(f"Frozen: {getattr(sys, 'frozen', False)}")
    
    app = AyChessApp()
    app.run()
    print("AyChessApp.run() returned")
    
    return 0


if __name__ == "__main__":
    import threading
    import time
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        if hasattr(sys, 'frozen'):
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("AyChess Error", f"Failed to start:\n{traceback.format_exc()}")
        sys.exit(1)
