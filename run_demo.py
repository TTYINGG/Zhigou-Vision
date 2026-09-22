"""Local browser demo without hardware, with role-based authentication."""

from app import create_app
from database import Database
from pathlib import Path
import argparse
from demo_data import enrich_demo_catalog


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="无需硬件的智能超市演示")
    parser.add_argument("--host", default="127.0.0.1", help="默认仅本机；同一局域网手机调试可指定0.0.0.0")
    parser.add_argument("--port", default=5000, type=int)
    parser.add_argument("--hardware", action="store_true", help="在演示数据库中启用真实串口识别和 WiFi 视频")
    parser.add_argument("--database", type=Path, default=Path(__file__).with_name("supermarket_demo.db"))
    options = parser.parse_args()
    # Keep illustrative shelf locations out of the regular application database.
    demo_path = options.database
    app = create_app(
        database_path=demo_path,
        start_serial=options.hardware,
        start_video=options.hardware,
        require_user_auth=True,
    )
    report = enrich_demo_catalog(Database(demo_path))
    print(f"Demo catalog: {report}", flush=True)
    browser_host = "127.0.0.1" if options.host == "0.0.0.0" else options.host
    base_url = f"http://{browser_host}:{options.port}"
    for label, path in (("Demo home", "/demo"), ("RAG demo", "/demo/rag"), ("Guide", "/guide"), ("Map editor", "/map/edit"), ("Cart demo", "/"), ("Admin", "/admin")):
        print(f"{label}: {base_url}{path}", flush=True)
    app.run(host=options.host, port=options.port, debug=False, threaded=True)
