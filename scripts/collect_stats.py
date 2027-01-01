#!/usr/bin/env python3
"""Collect contribution stats for an organization (private repos included).

Walks every non-fork repository in the organization, fetches all commits on
each repository's default branch via the GitHub REST API, and emits a compact
stats.json (totals, per-year/month/day buckets, contributors, languages).

Usage:
    GH_TOKEN=... python collect_stats.py [stats.json]
Env:
    ORG   organization login (default: wang-website)
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ORG = os.environ.get("ORG", "wang-website")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
OUT = sys.argv[1] if len(sys.argv) > 1 else "stats.json"
TZ = timezone(timedelta(hours=8))  # Asia/Hong_Kong (no DST)


def api(url, retries=5):
    """Return (headers, parsed_json_or_body_bytes) with retries on transient errors."""
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + TOKEN,
            "Accept": "application/vnd.github+json",
            "User-Agent": "wang-website-profile-stats",
        },
    )
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                headers = dict(r.headers.items())
                raw = r.read()
            return headers, json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt < retries - 1:
                reset = e.headers.get("X-RateLimit-Reset")
                wait = max(1, int(reset) - int(time.time()) + 1) if reset else 30
                print(f"rate limited ({e.code}), sleeping {min(wait, 120)}s", file=sys.stderr)
                time.sleep(min(wait, 120))
                continue
            if e.code >= 500 and attempt < retries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            raise
        except Exception as e:  # IncompleteRead, timeout, connection reset...
            if attempt < retries - 1:
                print(f"retry after {type(e).__name__}: {e}", file=sys.stderr)
                time.sleep(3 * (attempt + 1))
                continue
            raise


def get_json(url):
    return api(url)[1]


def main():
    org = get_json(f"https://api.github.com/orgs/{ORG}")
    repos = []
    page = 1
    while True:
        batch = get_json(
            f"https://api.github.com/orgs/{ORG}/repos?per_page=100&page={page}&sort=updated"
        )
        if not batch:
            break
        repos.extend(batch)
        page += 1

    now = datetime.now(TZ)
    today = now.date()
    week_start = today - timedelta(days=today.weekday())
    first_week = week_start - timedelta(weeks=52)
    day_counts = {}
    year_counts = {}
    month_counts = {}
    authors = {}
    commit_rows = []
    lang_counts = {}

    nonfork = [r for r in repos if not r["fork"]]
    for i, repo in enumerate(sorted(nonfork, key=lambda x: x["name"].lower()), 1):
        name = repo["name"]
        branch = repo["default_branch"]
        url = f"https://api.github.com/repos/{ORG}/{name}/commits?sha={branch}&per_page=100"
        n = 0
        while url:
            headers, commits = api(url)
            link = headers.get("Link") or headers.get("link") or ""
            for c in commits:
                commit = c.get("commit", {})
                author = commit.get("author") or {}
                date_s = author.get("date") or commit.get("committer", {}).get("date") or ""
                if not date_s:
                    continue
                dt = datetime.fromisoformat(date_s.replace("Z", "+00:00")).astimezone(TZ)
                d = dt.date()
                day_counts[d.isoformat()] = day_counts.get(d.isoformat(), 0) + 1
                year_counts[dt.year] = year_counts.get(dt.year, 0) + 1
                month_counts[dt.strftime("%Y-%m")] = month_counts.get(dt.strftime("%Y-%m"), 0) + 1
                gh_author = c.get("author") or {}
                key = ("gh:" + gh_author["login"]) if gh_author and gh_author.get("login") else ("mail:" + (author.get("email") or "").lower())
                authors[key] = authors.get(key, 0) + 1
                n += 1
            link_next = ""
            for part in link.split(","):
                if 'rel="next"' in part:
                    link_next = part.split(";")[0].strip().strip("<>")
            url = link_next
        commit_rows.append({"name": name, "commits": n, "lang": repo.get("language"), "pushed": (repo.get("pushed_at") or "")[:10]})
        if repo.get("language"):
            lang_counts[repo["language"]] = lang_counts.get(repo["language"], 0) + 1
        print(f"[{i}/{len(nonfork)}] {name}: {n} commits", file=sys.stderr)

    last_90 = (now - timedelta(days=90)).date()
    active_90 = sum(
        1
        for r in nonfork
        if (r.get("pushed_at") or "")[:10] >= last_90.isoformat()
    )

    stats = {
        "org": {
            "login": org.get("login"),
            "name": org.get("name"),
            "description": org.get("description"),
            "blog": org.get("blog"),
        },
        "generated_at": now.isoformat(timespec="seconds"),
        "repos": {
            "total": len(repos),
            "nonfork": len(nonfork),
            "forks": sum(1 for r in repos if r["fork"]),
            "private": sum(1 for r in repos if r["private"]),
            "public": sum(1 for r in repos if not r["private"]),
            "archived": sum(1 for r in repos if r.get("archived")),
            "active_90d": active_90,
        },
        "commits": {
            "total": sum(x["commits"] for x in commit_rows),
            "first": min(day_counts) if day_counts else None,
            "last": max(day_counts) if day_counts else None,
            "by_year": dict(sorted(year_counts.items())),
            "by_month": dict(sorted(month_counts.items())),
            "by_day": dict(sorted(day_counts.items())),
            "by_repo": sorted(commit_rows, key=lambda x: -x["commits"]),
        },
        "contributors": {
            "count": len(authors),
            "top": [
                {"author": k, "commits": v}
                for k, v in sorted(authors.items(), key=lambda kv: -kv[1])[:10]
            ],
        },
        "languages": dict(sorted(lang_counts.items(), key=lambda kv: -kv[1])),
        "heatmap": {"first_day": first_week.isoformat(), "last_day": today.isoformat()},
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=1)
    print("wrote", OUT, "total commits", stats["commits"]["total"], "contributors", stats["contributors"]["count"], file=sys.stderr)


if __name__ == "__main__":
    main()
