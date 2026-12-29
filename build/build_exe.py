"""
Build script to create a standalone AyChess executable using PyInstaller.
Project structure:
  AyChess/
  ├── src/
  │   ├── frontend/     # React frontend source
  │   ├── backend/      # Python FastAPI backend
  │   ├── native/       # Native launcher (pywebview)
  │   └── shared/       # Shared types
  ├── assets/           # Logo, icons
  ├── build/            # Build scripts
  └── dist/             # Output executable
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

def run_cmd(cmd, cwd=None):
    """Run a command and return success status."""
    print(f"Running: {cmd}")
    result = subprocess.run(cmd, cwd=cwd)
    return result.returncode == 0

def main():
    project_root = Path(__file__).parent.parent
    frontend_dir = project_root / "src" / "frontend"
    backend_dir = project_root / "src" / "backend"
    native_dir = project_root / "src" / "native"
    assets_dir = project_root / "assets"
    dist_dir = project_root / "dist"
    build_dir = project_root / "build"

    # Clean previous builds
    for d in [build_dir / "AyChess"]:
        if d.exists():
            shutil.rmtree(d)
            print(f"Cleaned {d}")

    # 1. Build the same React frontend used during development.
    print("\n=== Building React Frontend ===")
    frontend_out = dist_dir / "frontend"
    node_exe = shutil.which("node")
    if not node_exe:
        print("Node.js was not found. Install Node.js before building AyChess.")
        return 1
    npm_cli = Path(node_exe).resolve().parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if not npm_cli.exists():
        print(f"Could not find npm's build tool at {npm_cli}")
        return 1
    if not run_cmd([node_exe, str(npm_cli), "run", "build"], cwd=frontend_dir):
        print("Frontend build failed. AyChess was not packaged.")
        return 1

    if not (frontend_out / "index.html").exists():
        print(f"Frontend build did not create {frontend_out / 'index.html'}")
        return 1

    # Bundle the user-selected AyChess identity with the frontend.
    # Always use the branding master (full logo with wordmark), never a legacy copy.
    logo_src = assets_dir / "branding" / "aychess-logo.png"
    mark_src = assets_dir / "branding" / "aychess-mark.png"
    branding_out = frontend_out / "branding"
    if logo_src.exists():
        if not branding_out.exists():
            branding_out.mkdir(parents=True)
        shutil.copy2(logo_src, branding_out / "aychess-logo.png")
        print(f"Copied logo to {branding_out / 'aychess-logo.png'}")
    if mark_src.exists():
        if not branding_out.exists():
            branding_out.mkdir(parents=True)
        shutil.copy2(mark_src, branding_out / "aychess-mark.png")
        print(f"Copied app mark to {branding_out / 'aychess-mark.png'}")

    # Use the complete selected PNG as the executable icon, including the AyChess wordmark.
    ico_path = assets_dir / "aychess.ico"
    if logo_src.exists():
        try:
            from PIL import Image
            full_logo = Image.open(logo_src).convert("RGBA")
            full_logo.save(ico_path, format="ICO", sizes=[(16,16), (24,24), (32,32), (48,48), (64,64), (128,128), (256,256)])
            print(f"Created full-logo app icon: {ico_path}")
        except Exception as e:
            print(f"Could not create icon: {e}")

    # 6. Run PyInstaller for native launcher
    print("\n=== Running PyInstaller ===")
    
    pyinstaller_exe = backend_dir / "venv" / "Scripts" / "pyinstaller.exe"
    if not pyinstaller_exe.exists():
        pyinstaller_exe = Path("pyinstaller")  # fallback to PATH
    
    # Hidden imports for all dependencies
    hidden_imports = [
        "fastapi", "uvicorn", "uvicorn.logging", "uvicorn.loops", "uvicorn.loops.auto",
        "uvicorn.protocols", "uvicorn.protocols.http", "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan", "uvicorn.lifespan.on", "starlette", "starlette.applications",
        "starlette.routing", "starlette.middleware", "starlette.middleware.cors",
        "starlette.staticfiles", "starlette.responses", "pydantic", "pydantic_core",
        "pydantic_settings", "python_chess", "chess", "chess.pgn", "chess.engine",
        "chess.svg", "chess.variant", "chess.polyglot", "chess.gaviota", "chess.syzygy",
        "typing_extensions", "anyio",
        "h11", "click", "sniffio", "idna", "webview", "webview.platforms",
        "webview.platforms.edgechromium", "webview.platforms.gtk", "webview.platforms.cocoa",
        "webview.platforms.qt", "webview.platforms.winforms",
        "fastapi.middleware", "fastapi.middleware.cors", "fastapi.middleware.gzip",
        "fastapi.middleware.httpsredirect", "fastapi.middleware.trustedhost",
        "fastapi.middleware.wsgi", "fastapi.templating", "fastapi.testclient",
        "uvicorn.workers", "uvicorn.lifespan.off", "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.h11", "uvicorn.protocols.http.httptools",
        "uvicorn.protocols.websockets.wsproto", "uvicorn.protocols.websockets.auto",
        "starlette.config", "starlette.endpoints", "starlette.schemas",
        "pydantic.alias_generators", "pydantic.class_validators", "pydantic.datetime_parse",
        "pydantic.decorator", "pydantic.env_settings", "pydantic.error_wrappers",
        "pydantic.json", "pydantic.mypy", "pydantic.parse", "pydantic.schema",
        "pydantic.tools", "pydantic.typing", "pydantic.utils", "pydantic.v1",
        "pydantic.v1.generics", "pydantic.v1.mypy", "pydantic.validators",
        "pythonnet", "clr_loader", "cffi", "pycparser", "proxy_tools", "bottle",
        "llama_cpp", "numpy", "diskcache", "jinja2",
        "fastapi.staticfiles", "starlette.staticfiles",
        "email", "http", "json", "urllib", "threading", "queue", "subprocess",
        "pathlib", "dataclasses", "enum", "time", "os", "sys",
    ]
    
    hidden_import_args = []
    for imp in hidden_imports:
        hidden_import_args.extend(["--hidden-import", imp])
    
    # Data files to include
    data_args = [
        f"--add-data={dist_dir / 'frontend'}{os.pathsep}frontend",
        f"--add-data={backend_dir / 'app'}{os.pathsep}app",
        f"--add-data={assets_dir / 'branding' / 'aychess-logo.png'}{os.pathsep}assets",
    ]
    
    # Bundle Stockfish engine if present at project root
    stockfish_src = project_root / "stockfish.exe"
    if stockfish_src.exists():
        data_args.append(f"--add-data={stockfish_src}{os.pathsep}.")
        print(f"Bundling Stockfish: {stockfish_src}")
    else:
        print("WARNING: stockfish.exe not found at project root. Engine analysis will be unavailable.")
        print("  Download stockfish.exe (Windows) and place it at C:\\AyChess\\stockfish.exe, then rebuild.")
    
    if ico_path.exists():
        data_args.append(f"--icon={ico_path}")
    
    pyinstaller_cmd = [
        str(pyinstaller_exe),
        "--name=AyChess",
        "--onefile",
        "--windowed",
        "--clean",
        "--noconfirm",
        *data_args,
        "--collect-all", "llama_cpp",
        *hidden_import_args,
        str(native_dir / "launcher.py"),
    ]

    if not run_cmd(pyinstaller_cmd, cwd=backend_dir):
        print("PyInstaller failed!")
        return 1

    # 7. Copy exe to dist folder
    exe_path = backend_dir / "dist" / "AyChess.exe"
    final_exe = dist_dir / "AyChess.exe"
    if exe_path.exists():
        if final_exe.exists():
            final_exe.unlink()
        shutil.copy2(exe_path, final_exe)
        print(f"\n=== SUCCESS ===")
        print(f"Executable created: {final_exe}")
        print(f"Size: {final_exe.stat().st_size / (1024*1024):.1f} MB")
    else:
        print(f"Error: Expected exe at {exe_path} not found")
        return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())
