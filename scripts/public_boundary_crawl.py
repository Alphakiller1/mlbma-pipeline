#!/usr/bin/env python3
"""Phase 6 boundary proof: crawl every public route with a real browser.

The static validator reads files. This watches a running page and asserts the
prohibition against two things the files cannot show:

  1. Every network payload the page actually receives - not merely what it
     renders. A field that arrives and is left unrendered has still been
     published to the reader's machine.
  2. The rendered text of every section, after the evidence stack has resolved.

It also pins the three structural rules the handoff closes on: Model Center is
the only route that requests an entitled artifact, the parked sports appear in
neither navigation nor content, and past results are not a destination.

Usage:  python scripts/public_boundary_crawl.py [base_url]
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError, sync_playwright

ROOT = Path(__file__).resolve().parent.parent

# Same guard as scripts/public_site_runtime_diag.py: wrangler's dev server
# drops a connection now and then, and a dropped connection is not a finding
# about the site. Kept local rather than imported, because this runs as a
# script and a broken import in a deploy gate is the problem, not the cure.
TRANSIENT_READ = ("ECONNRESET", "ECONNREFUSED", "EPIPE", "socket hang up",
                  "Connection closed", "connection was reset")


def fetch(page, url: str, attempts: int = 4, **options):
    for attempt in range(attempts):
        try:
            return page.request.get(url, **options)
        except PlaywrightError as error:
            if attempt == attempts - 1 or not any(t in str(error) for t in TRANSIENT_READ):
                raise
            time.sleep(0.4 * (attempt + 1))

SPEC = json.loads((ROOT / "design" / "public_metric_classification.json")
                  .read_text(encoding="utf-8"))
PRIVATE_CLASSES = {n for n, m in SPEC["classes"].items() if not m["public"]}
PRIVATE_KEYS = {k for name in PRIVATE_CLASSES for k in SPEC.get(name, [])}

# `rank` and `note` are private only in the wrong position, and the payload
# check is a blunt key-name scan, so the path-sensitive ones are checked by
# the classifier instead (scripts/validate_public_fields.py).
PATH_SENSITIVE = {"rank", "note", "teams", "evidence", "constants", "value", "count"}
PAYLOAD_BANNED = sorted(PRIVATE_KEYS - PATH_SENSITIVE)
# Exact places the classification declares public although the bare key is not
# (a coach's `.philosophy.metrics`, read since the home page loads the NBA slate).
PUBLIC_PATHS = [re.compile(re.escape(suffix).replace(r"\*", r"[^.\[\]]+") + "$")
                for suffix, name in SPEC["path_overrides"]["suffixes"].items()
                if name not in PRIVATE_CLASSES]


def is_private(key: str, where: str) -> bool:
    return key in PAYLOAD_BANNED and not any(p.search(where) for p in PUBLIC_PATHS)

# Phrases that would give a factual page a betting voice.
PROHIBITED_TEXT = re.compile(
    r"\b(?:model (?:vs\.?|versus) market|projected (?:score|runs|points|total)|"
    r"win probability|betting edge|model edge|confidence score|"
    r"recommended pick|our pick|best bet|lean(?:s|ing)? (?:to|toward)|"
    r"against the spread|moneyline|implied probability)\b", re.I)

# Hosts that serve an entitled artifact. Only Model Center may talk to one.
ENTITLED = ("/api/model-center/", "alphakiller1.github.io")


def routes(base: str, slates: dict) -> list[tuple[str, str]]:
    out = [("home", f"{base}/"),
           ("cbb slate", f"{base}/cbb/"),
           ("cbb matchups", f"{base}/cbb/matchups.html"),
           ("nfl slate", f"{base}/nfl/"),
           ("nfl matchups", f"{base}/nfl/matchups.html"),
           ("glossary", f"{base}/dashboard/glossary.html")]
    cbb = (slates.get("cbb") or {}).get("games") or []
    nfl = (slates.get("nfl") or {}).get("games") or []
    if cbb:
        out.append(("cbb matchup analysis",
                    f"{base}/cbb/matchup.html?game=401909564"))
    if nfl:
        out.append(("nfl matchup analysis", f"{base}/nfl/matchup.html?game={nfl[0]['id']}"))
    return out


def payload_keys(obj, path="$"):
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            found.append((key, f"{path}.{key}"))
            found.extend(payload_keys(value, f"{path}.{key}"))
    elif isinstance(obj, list):
        for value in obj[:40]:
            found.extend(payload_keys(value, f"{path}[]"))
    return found


def main(argv: list[str]) -> int:
    base = (argv[1] if len(argv) > 1 else "http://127.0.0.1:8765").rstrip("/")
    slates = {}
    for sport in ("cbb", "nfl"):
        path = ROOT / "data" / "public" / sport / "slate.json"
        if path.is_file():
            slates[sport] = json.loads(path.read_text(encoding="utf-8"))

    failures: list[str] = []
    checks = 0

    def check(label: str, ok: bool, detail: str = "") -> None:
        nonlocal checks
        checks += 1
        print(f"{'PASS' if ok else 'FAIL'} | {label}" + (f" | {detail}" if detail else ""))
        if not ok:
            failures.append(f"{label}{': ' + detail if detail else ''}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()

        for name, url in routes(base, slates):
            leaks: list[str] = []
            entitled_calls: list[str] = []
            console: list[str] = []

            def on_response(response, leaks=leaks):
                if response.request.resource_type not in {"fetch", "xhr", "document"}:
                    return
                ctype = (response.headers or {}).get("content-type", "")
                if "json" not in ctype:
                    return
                try:
                    body = response.json()
                except Exception:
                    return
                for key, where in payload_keys(body):
                    if is_private(key, where):
                        leaks.append(f"{key} at {where} from {response.url.split('?')[0]}")

            def on_request(request, calls=entitled_calls):
                if any(token in request.url for token in ENTITLED):
                    calls.append(request.url.split("?")[0])

            page.on("response", on_response)
            page.on("request", on_request)
            page.on("pageerror", lambda e: console.append(str(e)[:160]))
            # Public pages may keep a third-party status or model request open.
            # Waiting for global network idleness makes the boundary gate depend
            # on those unrelated hosts and has produced false CI timeouts. The
            # route-specific wait below gives the page time to resolve its
            # evidence while keeping the gate deterministic.
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(9000 if "matchup.html" in url else 4000)

            text = page.locator("main").inner_text() if page.locator("main").count() else ""
            match = PROHIBITED_TEXT.search(text)
            check(f"{name}: no betting voice in rendered copy", match is None,
                  match.group(0) if match else "")
            check(f"{name}: no private field in any payload", not leaks,
                  "; ".join(sorted(set(leaks))[:3]))
            check(f"{name}: requests no entitled artifact", not entitled_calls,
                  "; ".join(sorted(set(entitled_calls))[:2]))
            check(f"{name}: no page errors", not console, "; ".join(console[:2]))
            html = page.content().lower()
            parked = [s for s in ("/wnba/",) if s in html]
            check(f"{name}: parked sports absent", not parked, ", ".join(parked))
            page.remove_listener("response", on_response)
            page.remove_listener("request", on_request)

        # Past results are not a public destination.
        retired = fetch(page, f"{base}/mlb/results.html", max_redirects=0)
        check("mlb: retired section redirects home", retired.status == 301 and retired.headers.get("location") == "/",
              f"status={retired.status}, destination={retired.headers.get('location')}")
        for sport in ("cbb", "nfl", "wnba", "cfb"):
            status = fetch(page, f"{base}/{sport}/results.html").status
            check(f"{sport}: results route is gone", status == 404, f"status={status}")

        # Model Center is public and loads its read-only board directly. It must
        # not make an auth/profile request or wait on an entitled session.
        mc_calls: list[str] = []
        page.on("request", lambda r: mc_calls.append(r.url.split("?")[0])
                if ("/api/me" in r.url or "/api/model-center/" in r.url) else None)
        page.goto(f"{base}/model-center/", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)
        check("model center: skips sign-in",
              not any(url.endswith("/api/me") for url in mc_calls),
              f"calls={sorted(set(mc_calls))}")
        check("model center: requests the public board",
              any("/api/model-center/board" in url for url in mc_calls))

        browser.close()

    print("---")
    print(f"TOTAL {checks} PASS {checks - len(failures)} FAIL {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
