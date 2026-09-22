"""Run with python -m backend.main (one process owns the hardware runtime)."""

import argparse
from pathlib import Path

import uvicorn

from backend.api import create_app


def main():
    parser = argparse.ArgumentParser(description="智购视界 FastAPI 服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "smart_cart.db",
    )
    parser.add_argument("--hardware", action="store_true")
    parser.add_argument(
        "--demo", action="store_true", help="填充演示商品；建议指定单独数据库"
    )
    args = parser.parse_args()
    app = create_app(
        args.database, start_serial=args.hardware, start_video=args.hardware
    )
    if args.demo:
        from demo_data import enrich_demo_catalog

        enrich_demo_catalog(app.extensions["database"])
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
