"""
health_gate.py
Comprehensive smoke-test & static-analysis tool for your Flask e-commerce.
Usage (from project root):
    >>> from health_gate import run_all_checks
    >>> run_all_checks()
"""

import os
import sys
import json
import time
import requests
import subprocess
import traceback
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Tuple

###############################################################################
# CONFIGURATION – adjust to fit your dev / staging server
###############################################################################
BASE_URL = os.getenv("TEST_BASE_URL", "http://127.0.0.1:5000")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "suleman")
SESSION = requests.Session()          # keeps cookies across requests
TIMEOUT = 10
THREADS = 8

###############################################################################
# A simple coloured console helper
###############################################################################
class b:
    OK   = "\033[92m"
    FAIL = "\033[91m"
    WARN = "\033[93m"
    END  = "\033[0m"

###############################################################################
# 1. Discover routes by parsing @app.route decorators
###############################################################################
def _collect_routes_from_source() -> List[str]:
    """Greedy regex to pull out every route string in app.py"""
    import re, pathlib
    src = pathlib.Path("app.py").read_text()
    raw = re.findall(r"@app\.route\s*\(\s*['\"]([^'\"]*)", src)
    # handle <int:id> and trailing slashes
    routes = []
    for r in raw:
        r = re.sub(r"<[^>]+>", "1", r)          # replace <int:product_id> with 1
        routes.append(r.rstrip("/"))
    return list(set(routes))

###############################################################################
# 2. Simple web-crawler
###############################################################################
def _crawl(url: str) -> Tuple[str, int, str, List[str]]:
    """Return tuple: url, status_code, short error, child links"""
    try:
        r = SESSION.get(url, timeout=TIMEOUT)
        soup = BeautifulSoup(r.text, "lxml")
        links = [a.get("href") for a in soup.find_all("a", href=True)]
        return url, r.status_code, "", links
    except Exception as e:
        return url, 0, str(e)[:120], []

def crawl_site() -> Dict[str, Dict]:
    routes = _collect_routes_from_source()
    discovered = set()
    to_visit = {BASE_URL + r for r in routes}
    results = {}

    while to_visit:
        next_batch, to_visit = to_visit, set()
        with ThreadPoolExecutor(max_workers=THREADS) as ex:
            futures = {ex.submit(_crawl, u): u for u in next_batch}
            for f in as_completed(futures):
                url, status, err, links = f.result()
                results[url] = {"status": status, "error": err}
                for link in links:
                    absolute = requests.compat.urljoin(url, link)
                    if absolute.startswith(BASE_URL) and absolute not in results:
                        discovered.add(absolute)
                        to_visit.add(absolute)
    return results

###############################################################################
# 3. Admin login & admin-only endpoint checks
###############################################################################
def admin_smoke() -> Dict[str, str]:
    login_url = f"{BASE_URL}/admin/login"
    try:
        SESSION.post(login_url, data={"password": ADMIN_PASSWORD}, timeout=TIMEOUT)
    except Exception as e:
        return {"admin_login": f"fail: {e}"}

    admin_routes = [
        "/admin/dashboard",
        "/admin/analytics",
        "/admin/add_product",
        "/admin/promotions",
        "/admin/seo_analytics"
    ]
    report = {}
    for r in admin_routes:
        try:
            r = SESSION.get(BASE_URL + r, timeout=TIMEOUT)
            report[r.url] = "ok" if r.status_code == 200 else f"{r.status_code}"
        except Exception as e:
            report[r] = f"error: {e}"
    return report

###############################################################################
# 4. Static analysis & linting
###############################################################################
def static_analysis() -> Dict[str, List[str]]:
    """Run flake8 & mypy on the backend and list critical findings"""
    issues = {}
    for cmd, name in [
        ([sys.executable, "-m", "flake8", "--max-line-length=120", "app.py"], "flake8"),
        ([sys.executable, "-m", "mypy", "--ignore-missing-imports", "app.py"], "mypy"),
    ]:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if out.stdout.strip():
                issues[name] = out.stdout.strip().splitlines()
        except Exception as e:
            issues[name] = [str(e)]
    return issues

###############################################################################
# 5. DB sanity checks
###############################################################################
def db_sanity() -> Dict[str, str]:
    try:
        import sqlite3, pathlib
        db_file = pathlib.Path("site.db")
        if not db_file.exists():
            return {"db_exists": "❌ site.db not found"}
        conn = sqlite3.connect("site.db")
        cur = conn.cursor()
        tables = ["user", "product", "order", "review", "wishlist"]
        counts = {}
        for t in tables:
            cur.execute(f"SELECT COUNT(*) FROM {t}")
            counts[t] = cur.fetchone()[0]
        conn.close()
        counts["db_ok"] = "✅"
        return counts
    except Exception as e:
        return {"db_error": str(e)}

###############################################################################
# 6. Pretty markdown report
###############################################################################
def _markdown_report(web: Dict, admin: Dict, static: Dict, db: Dict) -> str:
    lines = ["# 🩺 Health-Gate Report\n"]
    lines.append("> Generated at " + time.strftime("%c") + "\n")

    # Web routes
    lines.append("## 🌐 HTTP endpoints")
    for url, info in web.items():
        status = info["status"]
        emoji = "✅" if 200 <= status < 300 else "❌"
        lines.append(f"{emoji} `{status}` – {url}")
        if info["error"]:
            lines.append(f"    > {info['error']}")

    # Admin
    lines.append("\n## 🔐 Admin endpoints")
    for route, res in admin.items():
        emoji = "✅" if res == "ok" else "❌"
        lines.append(f"{emoji} {route} – {res}")

    # DB
    lines.append("\n## 🗃️  Database")
    for k, v in db.items():
        lines.append(f"- `{k}`: {v}")

    # Static
    lines.append("\n## 🧹 Static Analysis")
    for tool, errs in static.items():
        lines.append(f"### {tool}")
        if errs:
            for e in errs[:10]:
                lines.append(f"- {e}")
            if len(errs) > 10:
                lines.append(f"- … and {len(errs)-10} more")
        else:
            lines.append("- clean")

    return "\n".join(lines)

###############################################################################
# Public API
###############################################################################
def run_all_checks() -> str:
    """Run every check and return markdown report string"""
    print(b.WARN + "🔎 Starting full scan …" + b.END)
    try:
        web   = crawl_site()
        admin = admin_smoke()
        db    = db_sanity()
        static= static_analysis()
        report = _markdown_report(web, admin, static, db)
        print(b.OK + "✅ Scan complete" + b.END)
        print(report)
        return report
    except Exception as e:
        tb = traceback.format_exc()
        print(b.FAIL + "💥 Fatal error during scan" + b.END)
        print(tb)
        return f"# Fatal error\n```\n{tb}\n```"

###############################################################################
# Allow direct CLI usage
###############################################################################
if __name__ == "__main__":
    run_all_checks()