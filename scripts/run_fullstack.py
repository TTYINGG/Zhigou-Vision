"""Start the two independent services and stop only the child processes we own."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import uuid
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]


def ensure_port_available(port):
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            raise RuntimeError(
                f"端口 {port} 已占用，请关闭占用它的服务或指定其他端口。"
            )


def wait_ready(url, process, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("服务启动失败，请查看 work/fullstack-*.log。")
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, TimeoutError):
            time.sleep(0.3)
    raise RuntimeError("等待服务超时，请查看 work/fullstack-*.log。")


def main():
    parser = argparse.ArgumentParser(description="启动 Vue 3 前端和 FastAPI 后端")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--hardware", action="store_true")
    parser.add_argument("--database", type=Path)
    parser.add_argument("--port", type=int, default=8000, help="后端端口")
    parser.add_argument("--frontend-port", type=int, default=5173)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--serial-port", help="例如 COM5；省略时自动识别")
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    if options.port == options.frontend_port:
        raise RuntimeError("前端和后端需要不同的端口。")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    node = shutil.which("node")
    if not npm or not node:
        raise RuntimeError("请先安装 Node.js 22.18+ 或 24.12+。")
    missing = [
        name
        for name in ("zhigou", "fastapi", "uvicorn", "serial", "PIL", "multipart")
        if importlib.util.find_spec(name) is None
    ]
    if missing:
        raise RuntimeError(
            "缺少后端依赖，请运行：.venv\\Scripts\\python.exe -m pip install -e backend[dev]"
        )
    frontend = ROOT / "frontend"
    if not (frontend / "node_modules/vite/bin/vite.js").exists():
        result = subprocess.run([npm, "ci"], cwd=frontend, shell=False)
        if result.returncode:
            raise RuntimeError(
                "安装前端依赖失败，请在 frontend 目录执行 npm ci 后重试。"
            )
    ensure_port_available(options.port)
    ensure_port_available(options.frontend_port)
    database = (
        options.database
        or ROOT / ("supermarket_demo.db" if options.demo else "smart_cart.db")
    ).resolve()
    from zhigou.cli.accounts import bootstrap

    credential_path = bootstrap(database)
    if credential_path:
        print(
            f"首次初始化管理员，账号信息仅保存在本机文件：{credential_path}", flush=True
        )
    environment = os.environ.copy()
    environment["PYTHONUTF8"] = "1"
    environment["API_PROXY_TARGET"] = f"http://127.0.0.1:{options.port}"
    environment["FRONTEND_ORIGINS"] = environment.get(
        "FRONTEND_ORIGINS",
        f"http://127.0.0.1:{options.frontend_port},http://localhost:{options.frontend_port}",
    )
    if options.serial_port:
        environment["SERIAL_PORT"] = options.serial_port
    backend_command = [
        sys.executable,
        "-m",
        "zhigou.cli.server",
        "--host",
        options.host,
        "--port",
        str(options.port),
        "--database",
        str(database),
    ]
    if options.demo:
        backend_command.append("--demo")
    if options.hardware:
        backend_command.append("--hardware")
    frontend_command = [
        node,
        str(frontend / "node_modules/vite/bin/vite.js"),
        "--host",
        options.host,
        "--port",
        str(options.frontend_port),
    ]
    logs = ROOT / "work"
    logs.mkdir(exist_ok=True)
    children = []
    token = uuid.uuid4().hex
    manifest = logs / f"fullstack-{os.getpid()}-{token}.json"
    stop_marker = manifest.with_suffix(".stop")
    try:
        with (
            (logs / "fullstack-backend.log").open("w", encoding="utf-8") as backend_log,
            (logs / "fullstack-frontend.log").open(
                "w", encoding="utf-8"
            ) as frontend_log,
        ):
            for command, cwd, log in (
                (backend_command, ROOT, backend_log),
                (frontend_command, frontend, frontend_log),
            ):
                children.append(
                    subprocess.Popen(
                        command,
                        cwd=cwd,
                        env=environment,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW
                        if os.name == "nt"
                        else 0,
                    )
                )
            wait_ready(f"http://127.0.0.1:{options.port}/api/health", children[0])
            url = f"http://127.0.0.1:{options.frontend_port}"
            wait_ready(url, children[1])
            manifest.write_text(
                json.dumps(
                    {"root": str(ROOT), "pid": os.getpid(), "token": token, "url": url}
                ),
                encoding="utf-8",
            )
            print(
                f"前端：{url}\n接口文档：http://127.0.0.1:{options.port}/docs\n数据库：{database}\n保持此窗口打开，按 Ctrl+C 停止前后端。",
                flush=True,
            )
            if not options.no_browser:
                webbrowser.open(url)
            while (
                all(child.poll() is None for child in children)
                and not stop_marker.exists()
            ):
                time.sleep(0.5)
            if stop_marker.exists():
                return
            raise RuntimeError("一个服务已退出，请查看 work/fullstack-*.log。")
    except KeyboardInterrupt:
        print("\n正在停止前后端…", flush=True)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(children):
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        manifest.unlink(missing_ok=True)
        stop_marker.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"启动失败：{error}", file=sys.stderr)
        raise SystemExit(1)
