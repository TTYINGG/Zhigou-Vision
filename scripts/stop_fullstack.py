"""Ask launchers in this workspace to stop their own children; never kill by port."""

import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
count = 0
for manifest in (ROOT / "work").glob("fullstack-*.json"):
    if not re.fullmatch(r"fullstack-\d+-[0-9a-f]{32}\.json", manifest.name):
        continue
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if Path(data["root"]).resolve() != ROOT:
            continue
        if manifest.stem != f"fullstack-{data['pid']}-{data['token']}":
            continue
        manifest.with_suffix(".stop").touch()
        count += 1
    except (OSError, ValueError, KeyError):
        continue
print(
    f"已请求停止 {count} 个本项目启动器。"
    if count
    else "未找到本项目运行中的前后端启动器。"
)
