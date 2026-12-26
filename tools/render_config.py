#!/usr/bin/env python3
"""Render .secrets/config.ini from templates/config.ini.example without echoing secrets.

Secrets are read from (never printed):
  .secrets/volc_key.txt             Volcano O2 speech API key (UUID)
  .secrets/volc_websearch_key.txt   optional 豆包搜索 Custom / 融合信息搜索 API key

Environment:
  XIAOAI_LOCATION   optional default user region, e.g. 浙江省某某市某某区.
                    With it the prompt uses that region for "weather here" questions;
                    without it the prompt asks for the city instead of guessing.
"""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRETS = ROOT / ".secrets"
TEMPLATES = ROOT / "templates"
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def read_secret(name: str) -> str:
    p = SECRETS / name
    if not p.is_file():
        raise SystemExit("missing %s; create it with your own key (do not paste keys into chat)" % p)
    s = p.read_text(encoding="utf-8-sig").strip()
    if not s or any(c.isspace() for c in s):
        raise SystemExit("%s must contain exactly one non-whitespace key" % name)
    return s


def main() -> int:
    key = read_secret("volc_key.txt")
    if not UUID.fullmatch(key):
        raise SystemExit("volc_key.txt does not look like one speech API key UUID")
    rendered = (TEMPLATES / "config.ini.example").read_text(encoding="utf-8").replace("\r\n", "\n")
    if rendered.count("api_key = your_api_key") != 1:
        raise SystemExit("config template is missing the api_key placeholder")
    rendered = rendered.replace("api_key = your_api_key", "api_key = " + key, 1)

    old_role = ("system_role = 你是豆包，是小爱音箱上的中文日常语音助手。请用自然、简洁、易懂的中文回答问题；"
                "遇到天气、新闻、百科等实时问题时，善用联网搜索给出准确回答。")
    if old_role not in rendered:
        raise SystemExit("config template system_role line changed; refusing to guess")
    location = os.environ.get("XIAOAI_LOCATION", "").strip().replace("\n", " ").replace("\r", " ")
    if location:
        extra = ("用户所在地区是%s。当用户询问天气等本地信息而没有说明地点时，默认按该地区回答；"
                 "如果无法获得实时数据，不要猜测或编造具体天气，直接说明无法查询实时天气。" % location)
    else:
        extra = ("当用户询问天气等本地信息而没有说明地点时，先询问所在城市，不要猜测位置；"
                 "如果无法获得实时数据，不要编造具体天气，直接说明无法查询。")
    rendered = rendered.replace(old_role, old_role + extra, 1)

    placeholder = "# websearch_api_key = your_volcengine_websearch_api_key"
    websearch_on = False
    websearch_file = SECRETS / "volc_websearch_key.txt"
    if websearch_file.exists():
        ws = websearch_file.read_text(encoding="utf-8-sig").strip()
        if ws:
            if placeholder not in rendered:
                raise SystemExit("websearch placeholder missing from config template")
            rendered = rendered.replace(placeholder, "websearch_api_key = " + ws, 1)
            websearch_on = True

    if "your_api_key" in rendered:
        raise SystemExit("placeholder still present after rendering")
    if rendered.count(key) != 1:
        raise SystemExit("speech key unexpected count in rendered config")

    out = SECRETS / "config.ini"
    out.write_bytes(rendered.encode("utf-8"))
    print("rendered %s (%d bytes); key not displayed" % (out, out.stat().st_size))
    print("default location set:", bool(location))
    print("websearch enabled:", websearch_on)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
