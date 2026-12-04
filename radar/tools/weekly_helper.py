# -*- coding: utf-8 -*-
"""GitHub 趨勢雷達 — 每週維護輔助工具（給 Codex／任何 AI agent 使用，僅用 Python 內建函式庫）

用途：把每週維護中「容易踩雷」的機械步驟固定下來，AI 只負責寫文字。
  python tools/weekly_helper.py status            前置檢查（data.js 統計與待辦數量）
  python tools/weekly_helper.py pending           把兩份待辦清單轉成 UTF-8 文字檔（避開 Windows cp950 編碼錯誤）
  python tools/weekly_helper.py readmes [N]       批次抓待補 README（預設前 30 筆），存成 UTF-8 文字檔
  python tools/weekly_helper.py check plain|usage 檢查 additions JSON 的 key、字數是否合規（合併前先跑）

本檔放在雷達資料夾下的「tools」子資料夾，雷達本體路徑＝本檔的上一層。
輸出檔一律放在 tools/work/（不和雷達既有檔案混在一起）。本工具不會修改 data.js 或 history/。
"""
import hashlib
import urllib.error
import json
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent   # tools/
BASE = HERE.parent                        # 雷達本體資料夾
SHARE = BASE / "share"
WORK = HERE / "work"
LIMITS = {"plain": (40, 160, 400), "usage": (60, 160, 400)}  # 建議下限、建議上限、程式硬上限


def out(msg: str) -> None:
    sys.stdout.buffer.write((msg + "\n").encode("utf-8"))


def load(name: str) -> dict:
    return json.loads((SHARE / name).read_text(encoding="utf-8"))


def cmd_status() -> None:
    data = BASE / "data.js"
    out("data.js 修改時間=" + datetime.fromtimestamp(data.stat().st_mtime).strftime("%Y-%m-%d %H:%M"))
    raw = data.read_text(encoding="utf-8")
    payload = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    meta = payload.get("meta", {})
    out(f"window_from={meta.get('window_from')} window_to={meta.get('window_to')}")
    out("totals=" + json.dumps(meta.get("totals", payload.get("totals", {})), ensure_ascii=False))
    for name in ("pending_plain.json", "pending_usage.json"):
        out(f"{name} 待辦筆數={len(load(name).get('items', []))}")



def cmd_pending() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    p = load("pending_plain.json")["items"]
    with open(WORK / "pending_plain.txt", "w", encoding="utf-8") as f:
        for i in p:
            f.write(f"{i['key']} | {i['desc']} || 機翻：{i.get('zh_machine', '')}\n")
    u = load("pending_usage.json")["items"]
    with open(WORK / "pending_usage.txt", "w", encoding="utf-8") as f:
        for i in u:
            f.write(f"{i['key']} | {i['repo']} | {i['desc']}\n")
    out(f"白話化待辦 {len(p)} 筆 → {WORK / 'pending_plain.txt'}")
    out(f"README 導讀待辦 {len(u)} 筆 → {WORK / 'pending_usage.txt'}")


def cmd_readmes(n: int) -> None:
    """只抓待辦 README；條件式請求重用未變內容，完整原文保留供查證。"""
    WORK.mkdir(parents=True, exist_ok=True)
    cache_dir = WORK / "readmes"
    cache_dir.mkdir(exist_ok=True)
    items = load("pending_usage.json")["items"][:n]
    fails = []
    with open(WORK / "readmes.txt", "w", encoding="utf-8") as f:
        for i in items:
            txt = None
            cache_file = cache_dir / (i["key"] + ".json")
            cached = json.loads(cache_file.read_text()) if cache_file.exists() else {}
            for p in ("README.md", "readme.md", "README.rst", "docs/README.md"):
                url = f"https://raw.githubusercontent.com/{i['repo']}/HEAD/{p}"
                headers = {"User-Agent": "trend-radar"}
                if cached.get("url") == url and cached.get("etag"):
                    headers["If-None-Match"] = cached["etag"]
                try:
                    req = urllib.request.Request(url, headers=headers)
                    with urllib.request.urlopen(req, timeout=20) as response:
                        txt = response.read(2_000_000).decode("utf-8", "replace")
                        cached = {"url": url, "etag": response.headers.get("ETag"),
                                  "sha256": hashlib.sha256(txt.encode()).hexdigest(), "text": txt}
                        cache_file.write_text(json.dumps(cached, ensure_ascii=False), encoding="utf-8")
                    break
                except urllib.error.HTTPError as e:
                    if e.code == 304 and cached.get("text"):
                        txt = cached["text"]
                        break
                except (OSError, TimeoutError):
                    continue
            f.write(f"===== KEY {i['key']} {i['repo']} {'OK' if txt else 'FAIL'}\n")
            if txt:
                raw = cache_dir / (i["key"] + ".md")
                raw.write_text(txt, encoding="utf-8")
                # Extract overview and relevant sections, instead of only README's first 2600 chars.
                sections = []
                current = []
                fence = None
                for line in txt.splitlines():
                    marker = re.match(r"^\s*(`{3,}|~{3,})", line)
                    if marker:
                        char = marker.group(1)[0]
                        if fence is None:
                            fence = char
                        elif fence == char:
                            fence = None
                    if fence is None and re.match(r"^#{1,3} ", line) and current:
                        sections.append("\n".join(current))
                        current = []
                    current.append(line)
                sections.append("\n".join(current))
                selected = [txt[:900]]
                for sec in sections:
                    heading = sec.split("\n", 1)[0]
                    if re.search(r"install|quick|start|usage|demo|cloud|license|deprecat|archiv|部署|使用|安裝|安装|授權|许可", heading, re.I):
                        selected.append(sec[:1800])
                excerpt = "\n\n".join(selected)[:6500]
                f.write(f"來源：{cached.get('url')}\n完整原文：{raw}\n")
                f.write(excerpt + "\n[以上為節錄；未找到安裝或授權資訊時，請查完整原文，不要臆測。]\n")
            else:
                fails.append(i["repo"])
    out(f"已抓 {len(items) - len(fails)}/{len(items)} 筆 → {WORK / 'readmes.txt'}")
    if fails:
        out("抓不到，保留待辦：" + ", ".join(fails))


def cmd_check(kind: str) -> int:
    lo, hi, hard = LIMITS[kind]
    path = SHARE / f"{kind}_additions.json"
    pend_name = "pending_plain.json" if kind == "plain" else "pending_usage.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        out(f"✗ {path.name} 不是合法 JSON：{e}")
        return 1
    pending_keys = {i["key"] for i in load(pend_name).get("items", [])}
    bad = 0
    hard_bad = 0
    if not isinstance(data, dict):
        out("✗ additions 必須是 JSON 物件")
        return 1
    for k, v in data.items():
        problems = []
        if not re.fullmatch(r"[0-9a-f]{16}", str(k)):
            problems.append("key 格式錯")
        elif k not in pending_keys:
            problems.append("key 不在本週待辦（可能抄錯）")
        if not isinstance(v, str) or not v.strip():
            problems.append("內容空白")
        else:
            n = len(v.strip())
            if n > hard:
                problems.append(f"{n} 字，超過硬上限 {hard}（會被拒收）")
            elif n > hi or n < lo:
                problems.append(f"{n} 字，建議 {lo}～{hi} 字")
            if re.search(r"[们这个为说视频码开项发应软载]", v):
                problems.append("疑似含簡體字")
        if (k not in pending_keys or not re.fullmatch(r"[0-9a-f]{16}", str(k))
                or not isinstance(v, str) or not v.strip() or len(v.strip()) > hard):
            hard_bad += 1
        if problems:
            bad += 1
            out(f"! {k}：{'；'.join(problems)}")
    out(f"共 {len(data)} 筆，需注意 {bad} 筆（key 格式錯、超過 {hard} 字的會被程式拒收，其餘為提醒）")
    return 1 if hard_bad else 0


def main() -> int:
    if len(sys.argv) < 2:
        out(__doc__)
        return 1
    c = sys.argv[1]
    if c == "status":
        cmd_status()
    elif c == "pending":
        cmd_pending()
    elif c == "readmes":
        cmd_readmes(int(sys.argv[2]) if len(sys.argv) > 2 else 30)
    elif c == "check" and len(sys.argv) > 2 and sys.argv[2] in LIMITS:
        return cmd_check(sys.argv[2])
    else:
        out(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
