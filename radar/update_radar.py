# -*- coding: utf-8 -*-
"""
GitHub 趨勢雷達 — 每週資料更新腳本（行銷四課）
================================================
用途：抓取 GitHub 上與追蹤關鍵字相關的專案，產出 data.js 供 index.html 顯示。

篩選條件（對應需求）：
  1. 本週爆紅：過去一週星星增加 >= 100（來源：Trending 週榜 / 新專案推算 / 每週快照比對）
  2. 近一個月仍有維護：最後 push / commit 在 30 天內
  3. 千星專案：非本週爆紅、但累積星星 >= 1000
  4. 全部專案至少命中一個追蹤關鍵字（見 KEYWORDS，可自行增減）

設計重點：
  - 只用 Python 內建函式庫，不需安裝任何套件。
  - 無 GitHub token 也能執行（公司網路共用匿名額度，已做節流與降級）；
    設定環境變數 GITHUB_TOKEN 後會自動加速並提高額度。
  - 每次更新留下星數快照；只比較相隔正好 7 天的快照。

執行：python radar/update_radar.py（在專案根目錄；只建置，不自動推送）
"""

import hashlib
import html as html_mod
import json
import os
import re
import shutil
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------- 基本設定

# 追蹤關鍵字（要調整清單改這裡即可；中英文皆可）
KEYWORDS = [
    "Skill", "AI", "Codex", "Claude", "Plugin", "MCP", "awesome", "Influencer",
    "理財", "股票", "期貨", "行銷", "內容行銷", "SEO", "品牌", "社群", "KOL",
    "廣告", "商業", "分析", "統計", "電商", "內容製作", "生活應用",
]

# 同義詞（搜尋與比對都會套用，顯示時仍歸到左邊的主關鍵字）
# 關鍵字不分語言：繁中／簡中／英文語意對應到就算命中。
# 注意：繁簡是不同字元必須各列一次；英文同義詞挑「精準」的，太廣的會抓進雜訊
# （例：期貨不能用 futures，程式語言的非同步 futures 會全部誤中）。
SEARCH_ALIASES = {
    "內容製作": ["內容製作", "内容创作", "视频剪辑", "content creation", "video editor",
                 "video generation", "podcast", "subtitles", "copywriting", "image editor"],
    "生活應用": ["生活應用", "生活助手", "记账", "habit tracker", "meal planner",
                 "recipe manager", "home automation", "travel planner", "todo app", "fitness tracker"],
    "Skill": ["Skill", "Skills"],
    "AI": ["AI", "人工智能"],
    "Plugin": ["Plugin", "Plugins", "插件"],
    "MCP": ["MCP", "Model Context Protocol"],
    "SEO": ["SEO", "search engine optimization", "AEO"],
    "品牌": ["品牌", "branding", "brand identity", "brand guidelines"],
    "Influencer": ["Influencer", "網紅", "网红"],
    "理財": ["理財", "理财", "personal finance", "budgeting"],
    "股票": ["股票", "stock"],
    "期貨": ["期貨", "期货", "futures trading"],
    "行銷": ["行銷", "行销", "营销", "marketing"],
    "內容行銷": ["內容行銷", "内容营销", "content marketing"],
    "社群": ["社群", "social media"],
    "KOL": ["KOL"],
    "廣告": ["廣告", "广告", "advertising", "ads"],
    "商業": ["商業", "商业", "business"],
    "分析": ["分析", "analytics", "analysis"],
    "統計": ["統計", "统计", "statistics", "stats"],
    "電商": ["電商", "电商", "e-commerce", "ecommerce"],
}

# 內容型態分類：由上而下比對訊號詞，取第一個命中的分類（都沒中歸「其他」）。
# 順序即優先權——例如「用 LLM 做量化交易」會先被歸進金融投資，而不是模型框架。
EXTRA_KEYWORDS = {"create": "內容製作", "life": "生活應用"}
CATEGORIES = [
    ("create", "🎬 內容製作", SEARCH_ALIASES["內容製作"] + [
        "內容創作", "内容制作", "影片剪輯", "影片生成", "影片製作", "剪映", "视频生成", "短视频",
        "字幕", "配音", "文案", "播客", "寫作助手", "写作助手", "video editing", "video production",
        "video generator", "audio editor", "image editing", "text to video", "video maker",
        "voice cloning", "dubbing", "screen recorder", "writing assistant", "speech synthesis"]),
    ("life", "🏡 生活應用", SEARCH_ALIASES["生活應用"] + [
        "生活应用", "記帳", "習慣追蹤", "习惯养成", "食譜", "菜谱", "待辦事項", "待办事项",
        "居家自動化", "智能家居", "智慧家庭", "健身", "旅行规划", "行程規劃", "日記", "日记",
        "smart home", "home assistant", "meal planning", "grocery list", "shopping list",
        "habit tracking", "sleep tracker", "gym log", "workout tracker", "workout", "fitness tracking", "to do list", "todo list",
        "journaling", "diary", "expense tracker", "personal finance", "trip planner", "travel planning"]),
    ("list",  "📚 清單／學習資源", [
        "awesome", "curated", "collection", "tutorial", "course", "roadmap",
        "cheatsheet", "cheat sheet", "interview", "handbook", "cookbook",
        "examples", "resources", "papers", "guide", "book", "ebook",
        "教程", "指南", "合集", "资源", "清單", "清单", "面试", "学习", "學習",
        "全书", "电子书", "電子書", "一本"]),
    ("fin",   "💹 金融投資", [
        "trading", "quant", "stock", "backtest", "portfolio", "invest",
        "investment", "finance", "financial", "fintech", "budget", "budgeting",
        "crypto", "股票", "量化", "交易", "理财", "理財", "期货", "期貨",
        "金融", "投资", "基金"]),
    ("mkt",   "📣 行銷社群", [
        "marketing", "seo", "crm", "social media", "influencer", "kol",
        "newsletter", "email campaign", "growth hacking", "advertising",
        "e-commerce", "ecommerce",
        "营销", "行销", "行銷", "社群", "自媒体", "获客", "增长", "粉丝",
        "廣告", "广告", "電商", "电商"]),
    ("eco",   "🧩 AI 助手擴充", [
        "mcp", "claude code", "skill", "plugin", "extension", "add-on",
        "addon", "copilot", "cursor", "codex", "vscode",
        "插件", "扩展", "擴充"]),
    ("agent", "🤖 代理／自動化", [
        "agent", "agentic", "autonomous", "automation", "workflow",
        "orchestration", "multi-agent", "rpa", "browser use", "computer use",
        "bot", "chatbot", "assistant", "自动化", "智能体", "助手"]),
    ("model", "🧠 模型／LLM 框架", [
        "llm", "gpt", "language model", "inference", "fine-tuning",
        "finetuning", "rag", "retrieval", "embedding", "vector database",
        "diffusion", "transformer", "大模型", "模型"]),
    ("dev",   "🛠️ 開發工具", [
        "cli", "command line", "terminal", "ide", "editor", "devops",
        "deploy", "docker", "kubernetes", "database", "testing", "debug",
        "git", "code review", "sdk", "开发工具"]),
    ("app",   "📱 應用產品", [
        "app", "application", "self-hosted", "dashboard", "client",
        "desktop", "android", "ios", "笔记", "应用"]),
]
OTHER_CATEGORY = {"id": "other", "label": "🗂️ 其他"}

# 「用法」提示：告訴非工程背景的讀者拿到這個專案後該怎麼用（依分類＋訊號詞判斷）
USAGE_LABELS = {
    "ai":       "複製專案連結貼給 Codex 等 AI 助手，請它安裝使用",
    "read":     "點開 GitHub 網頁直接閱讀，免安裝",
    "download": "到專案頁 Releases 區下載安裝檔使用",
    "selfhost": "自架服務——請 IT／工程協助架設後，用瀏覽器使用",
    "dev":      "工程開發用——需寫程式或安裝執行環境（可請工程師評估）",
    "readme":   "開啟 GitHub 專案頁，照 README 說明操作",
}
SELFHOST_SIGNALS = ["self-hosted", "self hosted", "selfhosted",
                    "docker compose", "docker-compose", "自托管", "私有化部署"]
DESKTOP_SIGNALS = ["desktop", "electron", "客户端", "安装包"]

# Trending 週榜要掃哪些語言（"" = 全語言總榜）
TRENDING_LANGS = ["", "python", "typescript", "javascript", "go", "rust"]

MIN_WEEKLY_GAIN = 100      # 條件 1：週增星數門檻
MIN_ESTABLISHED_STARS = 1000  # 條件 3：累積星數門檻
MAINTAINED_DAYS_FAST = 30  # 條件 2：爆紅專案需近一個月內有維護
MAINTAINED_DAYS_ESTABLISHED = 90  # 千星專案放寬：近三個月內有維護即可
MAX_FAST = 80              # 「本週爆紅」最多顯示筆數
ATOM_BACKFILL_CAP = 40     # 用 commits.atom 補查維護日期的上限（避免跑太久）

BASE = Path(__file__).resolve().parent
DATA_JS = BASE / "data.js"
DATA_PREV = BASE / "data_prev.js"
SHARE_DIR = BASE / "share"

SITE_HTML = BASE.parent / "index.html"

# 原始資料與累積快取保存在同一個 GitHub 專案。
HISTORY_DIR = BASE / "history"
HISTORY_FILE = HISTORY_DIR / "star_history.json"
LEGENDS_FILE = HISTORY_DIR / "legends.json"
MIN_LEGEND_STARS = 15000
PLAIN_FILE = HISTORY_DIR / "plain_zh.json"        # 白話化中譯覆寫（每週 Codex 排程工作維護）
PENDING_PLAIN = SHARE_DIR / "pending_plain.json"  # 待白話化清單（給週報工作讀取）
USAGE_FILE = HISTORY_DIR / "usage_zh.json"        # README 導讀覆寫：具體安裝／使用方式（每週 Codex 排程工作維護）
PENDING_USAGE = SHARE_DIR / "pending_usage.json"  # 待補用法清單（給週報工作讀取，讀 README 後撰寫）
LOG_DIR = BASE / "logs"

TPE = timezone(timedelta(hours=8), "Asia/Taipei")
NOW = datetime.now(TPE)
TODAY = NOW.date()
FAST_CUT = NOW - timedelta(days=MAINTAINED_DAYS_FAST)
EST_CUT = NOW - timedelta(days=MAINTAINED_DAYS_ESTABLISHED)
NEW_REPO_CUT = NOW - timedelta(days=7)          # 建立不足 7 天 → 星數視為本週增量
CREATED_CUT = (NOW - timedelta(days=45)).date()  # 「新竄起候選」搜尋範圍

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MKT4-TrendRadar/1.0"

WARNINGS: list[str] = []


def log(msg: str) -> None:
    print(f"[{datetime.now(TPE):%H:%M:%S}] {msg}", flush=True)


def warn(msg: str) -> None:
    WARNINGS.append(msg)
    log(f"⚠ {msg}")


# ---------------------------------------------------------------- HTTP 工具

def get_token() -> str | None:
    """只從環境取得憑證；沒有就使用匿名額度，不輸出憑證。"""
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok.strip()

    return None


TOKEN = get_token()
SEARCH_SLEEP = 2.2 if TOKEN else 6.5  # search API：有 token 30 次/分，匿名 10 次/分


def http_get(url: str, api: bool = False, retries: int = 1) -> str:
    """GET 一個網址；遇到速率限制（403/429）等待後重試一次。"""
    headers = {"User-Agent": UA}
    if api:
        headers["Accept"] = "application/vnd.github+json"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
        if TOKEN:
            headers["Authorization"] = f"Bearer {TOKEN}"
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (500, 502, 503, 504) and attempt < retries:
                log(f"  …GitHub 暫時錯誤（HTTP {e.code}），重試此請求")
                time.sleep(2 ** (attempt + 1))
                continue
            if e.code in (403, 429) and attempt < retries:
                wait = 70
                ra = e.headers.get("Retry-After", "")
                if ra.isdigit():
                    wait = min(int(ra) + 2, 180)
                log(f"  …速率限制（HTTP {e.code}），等待 {wait} 秒後重試")
                time.sleep(wait)
                continue
            raise
        except urllib.error.URLError as e:
            last_err = e
            if attempt < retries:
                time.sleep(8)
                continue
            raise
    raise last_err  # type: ignore[misc]


# ---------------------------------------------------------------- 來源 1：Trending 週榜

def strip_tags(s: str) -> str:
    return html_mod.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_int(s: str) -> int:
    return int(s.replace(",", "").strip())


def fetch_trending() -> dict[str, dict]:
    """抓 GitHub Trending 週榜（總榜＋主要語言榜），取得每週星數增量。"""
    out: dict[str, dict] = {}
    ok_pages = 0
    for lang in TRENDING_LANGS:
        url = "https://github.com/trending"
        if lang:
            url += "/" + urllib.parse.quote(lang)
        url += "?since=weekly"
        try:
            page = http_get(url)
        except Exception as e:
            warn(f"Trending 頁面抓取失敗（{lang or '總榜'}）：{e}")
            continue
        blocks = re.findall(r'<article class="Box-row">(.*?)</article>', page, re.S)
        if not blocks:
            warn(f"Trending 頁面（{lang or '總榜'}）解析到 0 筆，版面可能改版")
            continue
        ok_pages += 1
        for b in blocks:
            m_name = re.search(r'<h2[^>]*>.*?<a[^>]*href="/([^"]+?)"', b, re.S)
            if not m_name:
                continue
            full = m_name.group(1).strip("/")
            if full.count("/") != 1:
                continue
            m_week = re.search(r"([\d,]+)\s+stars this week", b)
            m_star = re.search(r'href="/[^"]+/stargazers"[^>]*>(.*?)</a>', b, re.S)
            m_lang = re.search(r'itemprop="programmingLanguage">([^<]+)<', b)
            m_desc = re.search(r'<p class="col-9[^"]*">(.*?)</p>', b, re.S)
            rec = out.setdefault(full, {})
            if m_week:
                rec["trend_gain"] = max(rec.get("trend_gain", 0), parse_int(m_week.group(1)))
            if m_star:
                rec["stars"] = parse_int(strip_tags(m_star.group(1)))
            if m_lang:
                rec.setdefault("language", m_lang.group(1).strip())
            if m_desc:
                rec.setdefault("description", strip_tags(m_desc.group(1)))
        time.sleep(1.2)
    log(f"Trending：成功 {ok_pages}/{len(TRENDING_LANGS)} 頁，共 {len(out)} 個不重複專案")
    return out


# ---------------------------------------------------------------- 來源 2：Search API

def quote_kw(kw: str) -> str:
    """中文或含空白的關鍵字加引號，避免被拆詞。"""
    if re.search(r"[一-鿿]", kw) or " " in kw:
        return f'"{kw}"'
    return kw


def search_repos(query: str) -> list[dict]:
    q = urllib.parse.quote(query, safe="")
    url = (f"https://api.github.com/search/repositories?q={q}"
           f"&sort=stars&order=desc&per_page=40")
    body = http_get(url, api=True, retries=2)
    result = json.loads(body)
    if result.get("incomplete_results"):
        raise RuntimeError("GitHub 搜尋逾時，結果不完整")
    return result.get("items", [])


def run_searches() -> tuple[dict[str, dict], int, int]:
    """對每個關鍵字搜尋：千星維護中 / 萬五星發現 / 近期新竄起。回傳 (結果, 成功數, 失敗數)。"""
    pool: dict[str, dict] = {}
    est_cut = EST_CUT.date().isoformat()
    ok = fail = 0
    consecutive_rate_fail = 0

    jobs: list[tuple[str, str, str]] = []  # (主關鍵字, 查詢字串, 種類)
    for kw in KEYWORDS:
        for alias in SEARCH_ALIASES.get(kw, [kw]):
            t = quote_kw(alias)
            jobs.append((kw, f"{t} in:name,description,topics archived:false "
                             f"stars:{MIN_ESTABLISHED_STARS}..14999 pushed:>={est_cut}", "千星"))
            jobs.append((kw, f"{t} in:name,description,topics stars:>=15000", "萬五星發現"))
            jobs.append((kw, f"{t} in:name,description,topics archived:false "
                             f"stars:>=100 created:>={CREATED_CUT.isoformat()}", "新竄起"))

    for i, (kw, query, kind) in enumerate(jobs):
        if consecutive_rate_fail >= 2:
            warn("Search API 額度連續耗盡，其餘關鍵字查詢先略過（下次排程會自動補齊）")
            fail += len(jobs) - i
            break
        try:
            items = search_repos(query)
            ok += 1
            consecutive_rate_fail = 0
            log(f"Search [{kind}] {kw}：{len(items)} 筆")
            for it in items:
                full = it.get("full_name")
                if not full:
                    continue
                rec = pool.setdefault(full, {"found_by": set()})
                rec["found_by"].add(kw)
                rec["stars"] = it.get("stargazers_count", 0)
                rec["description"] = (it.get("description") or "").strip()
                rec["language"] = it.get("language")
                rec["pushed_at"] = it.get("pushed_at")
                rec["created_at"] = it.get("created_at")
                rec["topics"] = it.get("topics") or []
        except urllib.error.HTTPError as e:
            fail += 1
            if e.code in (403, 429):
                consecutive_rate_fail += 1
                warn(f"Search [{kind}] {kw}：API 額度不足（HTTP {e.code}）")
            else:
                warn(f"Search [{kind}] {kw}：查詢失敗（HTTP {e.code}）")
        except Exception as e:
            fail += 1
            warn(f"Search [{kind}] {kw}：{e}")
        time.sleep(SEARCH_SLEEP)
    return pool, ok, fail


# ---------------------------------------------------------------- 來源 3：commits.atom（維護日期補查）

def fetch_last_commit(full_name: str) -> str | None:
    """用公開 atom feed 取得預設分支最後 commit 時間（不吃 API 額度）。"""
    try:
        atom = http_get(f"https://github.com/{full_name}/commits.atom")
        m = re.search(r"<updated>([^<]+)</updated>", atom)
        return m.group(1) if m else None
    except Exception:
        return None


# ---------------------------------------------------------------- 關鍵字比對

def term_matches(term: str, text: str, low: str) -> bool:
    """單一詞彙比對：中文用子字串；英文限定字邊界（允許複數 s），
    多字詞（如 content marketing）允許以空白／連字號／底線相連，
    避免 AI 誤中 email、maintain 這類字。"""
    if re.search(r"[一-鿿]", term):
        return term in text
    words = [re.escape(w) for w in term.lower().split()]
    pat = r"(?<![a-z0-9])" + r"[\s_\-]+".join(words) + r"s?(?![a-z0-9])"
    return re.search(pat, low) is not None


def repo_text(rec: dict) -> tuple[str, str]:
    text = " ".join([
        rec.get("full_name", ""),
        rec.get("description") or "",
        " ".join(rec.get("topics") or []),
    ])
    return text, text.lower()


def match_keywords(rec: dict) -> list[str]:
    text, low = repo_text(rec)
    hits = []
    for kw in KEYWORDS:
        for alias in SEARCH_ALIASES.get(kw, [kw]):
            if term_matches(alias, text, low):
                hits.append(kw)
                break
    for cid, _, signals in CATEGORIES:
        if cid not in EXTRA_KEYWORDS:
            continue
        keyword = EXTRA_KEYWORDS[cid]
        if keyword not in hits and any(term_matches(t, text, low) for t in signals):
            hits.append(keyword)
    return hits


def classify_category(rec: dict) -> str:
    """依內容／使用方式自動分類（取 CATEGORIES 中第一個命中者）。"""
    text, low = repo_text(rec)
    for cid, _label, signals in CATEGORIES:
        for s in signals:
            if term_matches(s, text, low):
                return cid
    for category, label in EXTRA_KEYWORDS.items():
        if label in rec.get("found_by", []):
            return category
    return OTHER_CATEGORY["id"]


def category_meta() -> list[dict]:
    return ([{"id": cid, "label": label} for cid, label, _ in CATEGORIES]
            + [dict(OTHER_CATEGORY)])


def classify_usage(rec: dict, cat: str) -> str:
    """判斷「拿到這個專案後怎麼用」的白話提示。"""
    text, low = repo_text(rec)
    if cat == "eco":
        return USAGE_LABELS["ai"]
    if cat == "list":
        return USAGE_LABELS["read"]
    for s in SELFHOST_SIGNALS:
        if term_matches(s, text, low):
            return USAGE_LABELS["selfhost"]
    for s in DESKTOP_SIGNALS:
        if term_matches(s, text, low):
            return USAGE_LABELS["download"]
    if cat in ("dev", "model", "agent"):
        return USAGE_LABELS["dev"]
    return USAGE_LABELS["readme"]


# ---------------------------------------------------------------- 快照（週增量精確計算）

def load_history() -> dict:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except (ValueError, OSError) as e:
            raise RuntimeError("歷史快照損壞，停止更新以保留資料") from e
    return {}


def load_legends() -> dict:
    if LEGENDS_FILE.exists():
        try:
            records = json.loads(LEGENDS_FILE.read_text(encoding="utf-8"))
            if not isinstance(records, dict) or any(not isinstance(v, dict) or v.get("full_name") != k for k, v in records.items()):
                raise ValueError("invalid archive")
            return records
        except (ValueError, OSError) as e:
            raise RuntimeError("永久榜資料損壞，停止更新") from e
    # 首次升級保留已公開且達標的項目。
    if DATA_JS.exists():
        data = json.loads(DATA_JS.read_text().split("=", 1)[1].strip().rstrip(";"))
        return {r["full_name"]: {**r, "section": "legends", "qualified_at": data["meta"]["generated_at"],
                "checked_at": data["meta"]["generated_at"], "gain": None, "gain_days": None, "gain_source": None} for r in data["repos"] if r["stars"] >= MIN_LEGEND_STARS}
    return {}


def inactive(item: dict, today: date) -> bool:
    """比對台北日曆日。缺少推送時間不推定為過期。"""
    pushed = parse_iso(item.get("pushed_at"))
    if not pushed:
        return False
    try:
        cutoff = today.replace(year=today.year - 2)
    except ValueError:  # 2 月 29 日
        cutoff = today.replace(year=today.year - 2, day=28)
    return pushed.astimezone(TPE).date() < cutoff


def visible_legends(archive: dict) -> list[dict]:
    rows = []
    for item in archive.values():
        if inactive(item, TODAY):
            continue
        # 歷史快取可能沿用新增分類前的資料。只更新顯示副本。
        rec = {**item, "description": item.get("desc", "")}
        category = classify_category(rec)
        row = dict(item)
        if category in ("create", "life"):
            row["category"] = category
            row["keywords"] = list(dict.fromkeys(item.get("keywords", []) + match_keywords(rec)))
        rows.append(row)
    return sorted(rows, key=lambda r: -r["stars"])


def retain_legend(archive: dict, item: dict) -> bool:
    name = item["full_name"]
    if item["stars"] < MIN_LEGEND_STARS and name not in archive:
        return False
    first = archive.get(name, {}).get("qualified_at", NOW.isoformat(timespec="seconds"))
    archive[name] = {**item, "section": "legends", "qualified_at": first,
                     "checked_at": NOW.isoformat(timespec="seconds"),
                     "gain": None, "gain_days": None, "gain_source": None}
    return True


def baseline_from_history(hist: dict, full: str) -> tuple[int, int] | None:
    """只使用正好 7 天前的快照；其他日期不可冒充週增量。回傳 (當時星數, 相隔天數)。"""
    best = None
    for ds, stars in (hist.get(full) or {}).items():
        try:
            days = (TODAY - date.fromisoformat(ds)).days
        except ValueError:
            continue
        if days == 7:
            score = abs(days - 7)
            if best is None or score < best[0]:
                best = (score, stars, days)
    return (best[1], best[2]) if best else None


def save_history(hist: dict, pool: dict) -> None:
    today_key = TODAY.isoformat()
    for full, rec in pool.items():
        if not rec.get("keywords"):
            continue
        stars = rec.get("stars")
        if stars is None:
            continue
        hist.setdefault(full, {})[today_key] = stars
    # 清理：只留 100 天內的快照；60 天沒再出現的專案整筆移除
    cut_old = TODAY - timedelta(days=100)
    cut_gone = TODAY - timedelta(days=60)
    for full in list(hist.keys()):
        snaps = {d: s for d, s in hist[full].items()
                 if date.fromisoformat(d) >= cut_old}
        if not snaps or max(date.fromisoformat(d) for d in snaps) < cut_gone:
            del hist[full]
        else:
            hist[full] = snaps
    HISTORY_DIR.mkdir(exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(hist, ensure_ascii=False),
                            encoding="utf-8")
    log(f"快照已更新：追蹤 {len(hist)} 個專案（下週起可精確計算週增量）")


# ---------------------------------------------------------------- 中文翻譯（卡片描述補中譯）

TRANSLATIONS_FILE = HISTORY_DIR / "translations.json"
TRANSLATE_SLEEP = 0.6
# Codex 會直接依原文白話化，預設不重複呼叫外部機器翻譯；保留既有快取。
MACHINE_TRANSLATION = os.environ.get("RADAR_MACHINE_TRANSLATION") == "1"


def gtx_translate(text: str) -> str | None:
    """免金鑰 Google 翻譯端點（譯成繁中）；失敗回 None，顯示原文即可。"""
    try:
        q = urllib.parse.quote(text)
        url = ("https://translate.googleapis.com/translate_a/single"
               "?client=gtx&sl=auto&tl=zh-TW&dt=t&q=" + q)
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        zh = "".join(seg[0] for seg in data[0] if seg and seg[0]).strip()
        return zh or None
    except Exception:
        return None


# 無 GitHub 簡述時，依各專案 README 補充，不共用空字串的描述雜湊。
README_BRIEFS = {
    "MiniMax-AI/skills": "提供 AI 程式助理開發網頁、手機應用與圖形效果的操作指引，適合想讓助理依固定步驟開發的人。",
    "android/skills": "把 Android 官方開發建議整理成 AI 助理可用的任務指引，協助開發者依照平台慣例製作應用程式。",
    "charlie947/social-media-skills": "提供 Codex 和 Claude 使用的社群內容工具，涵蓋貼文語氣、LinkedIn 寫作、短片腳本與圖片提示詞。",
    "MiniMax-AI/MFlashKV": "讓運算加速器批次讀寫固態硬碟上的小區塊資料，供工程師研究如何在運算過程中安排資料傳輸。",
    "deepseek-ai/DeepSeek-V3": "DeepSeek 的大型語言模型。每次產生文字時只動用部分模型參數，讓研究者探索如何降低運算需求。",
}


def plain_queue(pending: list[dict]) -> list[dict]:
    # 先處理尚無任何中譯的項目，避免被已有機譯的待辦擠出。
    unique = {item["key"]: item for item in pending}
    return sorted(unique.values(), key=lambda item: bool(item.get("zh_machine")))[:400]


def translate_descriptions(repos: list[dict]) -> None:
    """為顯示清單的描述補中譯：先查本地快取，沒有才連線翻譯。
    服務異常時自動放棄剩餘翻譯（顯示原文），下次執行會補譯。"""
    try:
        cache = json.loads(TRANSLATIONS_FILE.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    try:
        plain = json.loads(PLAIN_FILE.read_text(encoding="utf-8"))
    except Exception:
        plain = {}
    today_key = TODAY.isoformat()
    new_cnt = hit_cnt = plain_cnt = 0
    consecutive_fail = 0
    pending: list[dict] = []
    for r in repos:
        r["desc_zh"] = None
        d = (r.get("desc") or "").strip()
        if not d:
            r["desc_zh"] = README_BRIEFS.get(r.get("full_name"))
            continue
        key = hashlib.md5(d.encode("utf-8")).hexdigest()[:16]
        # 原文已是中文（多為簡體）不必機器翻譯，但仍要走白話化（可轉繁體台灣用語）
        if key not in plain and (key in cache or not re.search(r"[一-鿿]", d)):
            ent = cache.get(key)
            if ent:
                ent["t"] = today_key  # 標記仍在使用，避免被清掉
                r["desc_zh"] = ent["zh"]
                hit_cnt += 1
            elif MACHINE_TRANSLATION and consecutive_fail < 3:
                zh = gtx_translate(d)
                if zh is None:
                    consecutive_fail += 1
                else:
                    consecutive_fail = 0
                    if zh != d:
                        cache[key] = {"zh": zh, "t": today_key}
                        r["desc_zh"] = zh
                        new_cnt += 1
                time.sleep(TRANSLATE_SLEEP)
        # 白話化覆寫（每週 Codex 排程工作撰寫，優先於機器直譯）。
        # 不論機器翻譯成功與否都要套用，否則翻譯服務斷線時會把既有白話化一起弄掉。
        if r.get("desc_zh") and key not in plain:
            r["machine_zh"] = True
        else:
            r.pop("machine_zh", None)
        p = plain.get(key)
        if p:
            p["t"] = today_key
            r["desc_zh"] = p["zh"]
            plain_cnt += 1
        else:
            # 沒有白話化覆寫就一律列入待辦，涵蓋「機器翻譯失敗（zh_machine 空白）」
            # 與「原文為簡體中文」兩種情況，避免靜默漏掉。
            pending.append({"key": key, "desc": d,
                            "zh_machine": r["desc_zh"] or ""})
    if consecutive_fail >= 3:
        warn("翻譯服務連線異常，部分描述暫時只顯示原文（下次更新會自動補譯）")
    # 清理 180 天沒再用到的翻譯快取；白話化覆寫保留一年
    cut = (TODAY - timedelta(days=180)).isoformat()
    cache = {k: v for k, v in cache.items() if v.get("t", today_key) >= cut}
    cut_plain = (TODAY - timedelta(days=365)).isoformat()
    plain = {k: v for k, v in plain.items() if v.get("t", today_key) >= cut_plain}
    HISTORY_DIR.mkdir(exist_ok=True)
    TRANSLATIONS_FILE.write_text(json.dumps(cache, ensure_ascii=False),
                                 encoding="utf-8")
    PLAIN_FILE.write_text(json.dumps(plain, ensure_ascii=False),
                          encoding="utf-8")
    SHARE_DIR.mkdir(exist_ok=True)
    PENDING_PLAIN.write_text(json.dumps(
        {"generated_at": NOW.isoformat(timespec="seconds"),
         "items": plain_queue(pending)}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    log(f"中文翻譯：新譯 {new_cnt} 筆、快取命中 {hit_cnt} 筆、"
        f"白話化 {plain_cnt} 筆、待白話化 {len(pending)} 筆")


def apply_quality_flags(repos: list[dict]) -> None:
    """多重可觀察訊號的下載宣傳待查證標籤；不是惡意程式判定。"""
    for r in repos:
        desc = r.get("desc") or ""
        topics = r.get("topics") or []
        download_tags = sum(bool(re.search(r"(?:^|-)(?:download|free|installer|setup)(?:-|$)", t, re.I)) for t in topics)
        promotional = bool(re.search(r"Windows 10/11", desc))
        if promotional and download_tags >= 2:
            r["review_required"] = "下載宣傳：來源與授權待查證"
        elif promotional:
            # 同批模板常以泛用標籤掩蓋下載標籤；文案＋近期建立再交叉判斷。
            created = parse_iso(r.get("created_at"))
            if created and 0 <= (NOW-created).days <= 7:
                r["review_required"] = "下載宣傳：來源與授權待查證"
        if r.get("review_required"):
            r["usage"] = "來源與授權尚待查證，請先核對官方網站；這裡不提供安裝建議。"


def apply_usage_overrides(repos: list[dict]) -> None:
    """套用 Codex 撰寫的「README 導讀」用法覆寫（history/usage_zh.json，key=repo 全名的 md5），
    並把 usage 仍是保底句（照 README 操作）的專案寫進待辦清單
    share/pending_usage.json，供每週排程工作讀 README 後補寫。"""
    try:
        overrides = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except Exception:
        overrides = {}
    today_key = TODAY.isoformat()
    applied = 0
    pending: list[dict] = []
    for r in repos:
        if r.get("review_required"):
            continue
        key = hashlib.md5(r["full_name"].encode("utf-8")).hexdigest()[:16]
        ent = overrides.get(key)
        if ent:
            ent["t"] = today_key  # 標記仍在使用，避免被清掉
            r["usage"] = ent["zh"]
            applied += 1
        elif r.get("usage") == USAGE_LABELS["readme"]:
            pending.append({"key": key, "repo": r["full_name"],
                            "url": r["url"], "desc": (r.get("desc") or "")[:200]})
    # 一年沒再用到的覆寫才清掉（專案可能隔幾週重回榜單）
    cut = (TODAY - timedelta(days=365)).isoformat()
    overrides = {k: v for k, v in overrides.items()
                 if v.get("t", today_key) >= cut}
    HISTORY_DIR.mkdir(exist_ok=True)
    USAGE_FILE.write_text(json.dumps(overrides, ensure_ascii=False),
                          encoding="utf-8")
    SHARE_DIR.mkdir(exist_ok=True)
    PENDING_USAGE.write_text(json.dumps(
        {"generated_at": NOW.isoformat(timespec="seconds"),
         "items": list({item["key"]: item for item in pending}.values())[:200]}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    log(f"README 導讀：套用 {applied} 筆、待補寫 {len(pending)} 筆")


# ---------------------------------------------------------------- 白話化覆寫工具
# （每週一 13:30 的 Codex 排程工作使用：--merge-plain 合併白話翻譯並重新發佈）

def apply_plain_and_republish() -> None:
    """把 history/plain_zh.json 的白話化覆寫套進現有 data.js，
    重算待辦清單並重建網站；不更動資料擷取日期。"""
    raw = DATA_JS.read_text(encoding="utf-8")
    payload = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    try:
        plain = json.loads(PLAIN_FILE.read_text(encoding="utf-8"))
    except Exception:
        plain = {}
    applied = 0
    pending: list[dict] = []
    for r in payload.get("repos", []):
        d = (r.get("desc") or "").strip()
        if not d:
            r["desc_zh"] = README_BRIEFS.get(r.get("full_name"))
            continue
        key = hashlib.md5(d.encode("utf-8")).hexdigest()[:16]
        ent = plain.get(key)
        if ent:
            r.pop("machine_zh", None)
            if r.get("desc_zh") != ent["zh"]:
                r["desc_zh"] = ent["zh"]
                applied += 1
        else:
            # 涵蓋「無中譯」與「原文為簡體中文」，兩者都該列入待辦而非靜默跳過
            pending.append({"key": key, "desc": d,
                            "zh_machine": r.get("desc_zh") or ""})
    apply_quality_flags(payload.get("repos", []))
    apply_usage_overrides(payload.get("repos", []))
    DATA_JS.write_text("window.RADAR_DATA = "
                       + json.dumps(payload, ensure_ascii=False, indent=1).replace("<", "\\u003c")
                       + ";\n", encoding="utf-8")
    SHARE_DIR.mkdir(exist_ok=True)
    PENDING_PLAIN.write_text(json.dumps(
        {"generated_at": NOW.isoformat(timespec="seconds"),
         "items": plain_queue(pending)}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    write_share_file()
    log(f"白話化套用完成：本次更新 {applied} 筆、剩餘待白話化 {len(pending)} 筆")


def read_additions(path: str) -> dict:
    additions = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(additions, dict) or any(
        not isinstance(k, str) or not re.fullmatch(r"[0-9a-f]{16}", k)
        or not isinstance(v, str) or not 0 < len(v.strip()) <= 400
        for k, v in additions.items()
    ):
        raise ValueError("additions 格式或字數錯誤；未寫入任何合併資料")
    return additions


def merge_plain(path: str) -> None:
    """合併 Codex 產出的白話化 JSON（格式：{key: 白話文字}）後套用並發佈。"""
    additions = read_additions(path)
    try:
        plain = json.loads(PLAIN_FILE.read_text(encoding="utf-8"))
    except Exception:
        plain = {}
    today_key = TODAY.isoformat()
    n = 0
    for k, v in additions.items():
        if (isinstance(k, str) and re.fullmatch(r"[0-9a-f]{16}", k)
                and isinstance(v, str) and 0 < len(v.strip()) <= 400):
            plain[k] = {"zh": v.strip(), "t": today_key}
            n += 1
    HISTORY_DIR.mkdir(exist_ok=True)
    PLAIN_FILE.write_text(json.dumps(plain, ensure_ascii=False),
                          encoding="utf-8")
    log(f"已合併 {n} 筆白話化翻譯")
    apply_plain_and_republish()


def merge_usage(path: str) -> None:
    """合併 Codex 產出的 README 導讀 JSON（格式：{key: 用法文字}）後套用並發佈。"""
    additions = read_additions(path)
    try:
        overrides = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except Exception:
        overrides = {}
    today_key = TODAY.isoformat()
    n = 0
    for k, v in additions.items():
        if (isinstance(k, str) and re.fullmatch(r"[0-9a-f]{16}", k)
                and isinstance(v, str) and 0 < len(v.strip()) <= 400):
            overrides[k] = {"zh": v.strip(), "t": today_key}
            n += 1
    HISTORY_DIR.mkdir(exist_ok=True)
    USAGE_FILE.write_text(json.dumps(overrides, ensure_ascii=False),
                          encoding="utf-8")
    log(f"已合併 {n} 筆 README 導讀")
    apply_plain_and_republish()


# ---------------------------------------------------------------- 單檔分享版

def write_share_file() -> None:
    """把 index.html 與 data.js 合併成單一 HTML（資料內嵌），
    產出到 share/ 與儲存庫首頁，內嵌資料及前端程式。"""
    try:
        html = (BASE / "index.html").read_text(encoding="utf-8")
        start = html.index("<!-- DATA-LOADER-START")
        end = html.index("<!-- DATA-LOADER-END -->") + len("<!-- DATA-LOADER-END -->")
        data_js = DATA_JS.read_text(encoding="utf-8")
        inline = ("<script>\n" + data_js +
                  '\ndocument.addEventListener("DOMContentLoaded", '
                  "function () { window.__radarInit(); });\n</script>")
        SHARE_DIR.mkdir(exist_ok=True)
        merged = html[:start] + inline + html[end:]
        (SHARE_DIR / "GitHub趨勢雷達_分享版.html").write_text(merged, encoding="utf-8")
        # 通訊軟體傳輸版：純英文檔名＋自行打包 zip。
        # LINE 等軟體會把 HTML 自動壓縮，遇到中文檔名常在對方電腦解壓失敗，
        # 因此固定提供一個 ASCII 檔名的 zip 直接傳送。
        ascii_html = SHARE_DIR / "github-trend-radar.html"
        ascii_html.write_text(merged, encoding="utf-8")
        with zipfile.ZipFile(SHARE_DIR / "github-trend-radar.zip", "w",
                             zipfile.ZIP_DEFLATED) as z:
            z.write(ascii_html, "github-trend-radar.html")
        log("已產出單檔分享版：share/（中文版 html＋LINE 傳輸用 github-trend-radar.zip）")
        SITE_HTML.write_text(merged, encoding="utf-8")
        log("網站已建置：index.html（尚未推送）")
    except Exception as e:
        raise RuntimeError("網站建置失敗；不可發佈") from e


# ---------------------------------------------------------------- 主流程

def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def main() -> int:
    log(f"=== GitHub 趨勢雷達更新開始（token：{'有' if TOKEN else '無，使用匿名額度'}）===")
    LOG_DIR.mkdir(exist_ok=True)
    history = load_history()
    first_run = not history

    # 1. 抓資料
    trending = fetch_trending()
    searched, search_ok, search_fail = run_searches()

    if search_fail or not searched:
        log("❌ 搜尋未完整成功，保留既有資料與歷史快照不覆蓋")
        return 2

    legends = load_legends()

    # 2. 合併（search 資料較完整，優先；trending 補週增量）
    pool: dict[str, dict] = {}
    for full, rec in searched.items():
        pool[full] = {"full_name": full, **rec}
    for full, rec in trending.items():
        dst = pool.setdefault(full, {"full_name": full, "found_by": set()})
        dst["trend_gain"] = rec.get("trend_gain")
        for k in ("stars", "description", "language"):
            dst.setdefault(k, rec.get(k))

    # 3. 關鍵字比對（名稱＋描述＋topics；並保留搜尋命中的關鍵字）
    for rec in pool.values():
        local = match_keywords(rec)
        rec["keywords"] = sorted(set(local) | set(rec.get("found_by") or set()),
                                 key=lambda k: KEYWORDS.index(k))
    matched = {f: r for f, r in pool.items() if r["keywords"]}
    log(f"合併後共 {len(pool)} 個專案，命中關鍵字 {len(matched)} 個")

    # 4. 對缺少維護日期的爆紅候選，用 commits.atom 補查（不吃 API 額度）
    need_atom = [r for r in matched.values()
                 if not r.get("pushed_at") and (r.get("trend_gain") or 0) >= MIN_WEEKLY_GAIN]
    for i, rec in enumerate(need_atom[:ATOM_BACKFILL_CAP]):
        ts = fetch_last_commit(rec["full_name"])
        if ts:
            rec["pushed_at"] = ts
        time.sleep(0.8)
    if need_atom:
        log(f"用 commits.atom 補查維護日期：{min(len(need_atom), ATOM_BACKFILL_CAP)} 筆")

    # 5. 計算週增量（快照比對 > Trending 週榜 > 新專案推算）＋ 分類
    fast, established = [], []
    for full, rec in sorted(matched.items()):
        stars = rec.get("stars") or 0
        pushed = parse_iso(rec.get("pushed_at"))
        created = parse_iso(rec.get("created_at"))

        gain = None
        gain_days = None
        gain_source = None
        base = baseline_from_history(history, full)
        if base is not None:
            gain = stars - base[0]
            gain_days = base[1]
            gain_source = "snapshot"
        elif rec.get("trend_gain") is not None:
            gain = rec["trend_gain"]
            gain_days = 7
            gain_source = "trending"
        elif created is not None and created >= NEW_REPO_CUT:
            gain = stars
            gain_days = max((NOW - created).days, 1)
            gain_source = "new"

        maintained_fast = (pushed >= FAST_CUT) if pushed else None
        maintained_est = (pushed >= EST_CUT) if pushed else None

        cat = classify_category(rec)
        item = {
            "full_name": full,
            "url": f"https://github.com/{full}",
            "desc": (rec.get("description") or "")[:300],
            "lang": rec.get("language"),
            "stars": stars,
            "gain": gain,
            "gain_days": gain_days,
            "gain_source": gain_source,
            "pushed_at": rec.get("pushed_at"),
            "created_at": rec.get("created_at"),
            "keywords": rec["keywords"],
            "category": cat,
            "usage": classify_usage(rec, cat),
            "topics": (rec.get("topics") or [])[:6],
        }
        if maintained_fast is None:
            item["maint_unknown"] = True

        if retain_legend(legends, item):
            continue  # 永久榜優先，未達快榜上限前就排除重複項目
        if gain is not None and gain >= MIN_WEEKLY_GAIN and maintained_fast is True:
            item["section"] = "fast"
            fast.append(item)
        elif stars >= MIN_ESTABLISHED_STARS and maintained_est:
            item["section"] = "established"  # 千星專案放寬：近三個月有維護即可
            established.append(item)
        # 其餘（星數不足門檻）不顯示，但仍寫入快照供下週比對

    fast.sort(key=lambda r: (-(r["gain"] or 0), -r["stars"]))
    established.sort(key=lambda r: -r["stars"])
    total_fast, total_est = len(fast), len(established)
    fast = fast[:MAX_FAST]
    # 收錄全部已發現的合格候選，不再用軟上限裁切。
    log(f"分類結果：本週爆紅 {total_fast} 筆（顯示 {len(fast)}）、"
        f"千星專案 {total_est} 筆（顯示 {len(established)}）")

    legend_rows = visible_legends(legends)
    repos = fast + established + legend_rows
    if not repos and DATA_JS.exists():
        log("❌ 本次結果為空，保留舊 data.js 不覆蓋")
        return 3

    # 為顯示清單補中文翻譯（有本地快取，通常只有新專案需要連線翻譯）
    apply_quality_flags(repos)
    translate_descriptions(repos)
    # 套用 README 導讀覆寫，並產出待補寫清單（每週 Codex 排程工作讀 README 補寫）
    apply_usage_overrides(repos)

    # 6. 輸出 data.js（index.html 直接讀這個檔）
    kw_hit = sorted({k for r in repos for k in r["keywords"]},
                    key=lambda k: KEYWORDS.index(k))
    payload = {
        "meta": {
            "generated_at": NOW.isoformat(timespec="seconds"),
            "window_from": (TODAY - timedelta(days=7)).isoformat(),
            "window_to": TODAY.isoformat(),
            "token_used": bool(TOKEN),
            "first_run": first_run,
            "keywords": KEYWORDS,
            "keywords_hit": kw_hit,
            "categories": category_meta(),
            "generic_usage": list(USAGE_LABELS.values()),
            "inactive_names": [k for k, v in legends.items() if inactive(v, TODAY)],
            "counts": {"fast": len(fast), "established": len(established), "legends": len(legend_rows)},
            "totals": {"fast": total_fast, "established": total_est, "legends": len(legend_rows)},
            "rules": {
                "min_weekly_gain": MIN_WEEKLY_GAIN,
                "min_legend_stars": MIN_LEGEND_STARS,
                "min_established_stars": MIN_ESTABLISHED_STARS,
                "maintained_days_fast": MAINTAINED_DAYS_FAST,
                "maintained_days_established": MAINTAINED_DAYS_ESTABLISHED,
            },
            "search_ok": search_ok,
            "search_fail": search_fail,
            "warnings": WARNINGS,
            "schedule": "每週一 13:30（台北時間）由 Codex 開始更新",
            "snapshot_policy": "exact_7_days",
        },
        "repos": repos,
    }
    if DATA_JS.exists():
        shutil.copyfile(DATA_JS, DATA_PREV)  # 保留上一版，出問題可救回
    DATA_JS.write_text("window.RADAR_DATA = "
                       + json.dumps(payload, ensure_ascii=False, indent=1).replace("<", "\\u003c")
                       + ";\n", encoding="utf-8")
    log(f"已寫入 {DATA_JS.name}")
    write_share_file()

    # 7. 存快照（含未達顯示門檻的候選，讓下週能精確算週增量）
    save_history(history, matched)
    LEGENDS_FILE.write_text(json.dumps(legends, ensure_ascii=False, indent=1), encoding="utf-8")

    log("=== 更新完成 ===")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        if len(sys.argv) >= 3 and sys.argv[1] == "--merge-plain":
            merge_plain(sys.argv[2])
            sys.exit(0)
        if len(sys.argv) >= 3 and sys.argv[1] == "--merge-usage":
            merge_usage(sys.argv[2])
            sys.exit(0)
        if len(sys.argv) >= 2 and sys.argv[1] == "--republish":
            apply_plain_and_republish()
            sys.exit(0)
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
