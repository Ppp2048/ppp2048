#!/usr/bin/env python3
"""Sync live upstream PR counts, Shields.io endpoint JSONs, and README tables for Ppp2048."""

import json
import os
import re
import subprocess
import sys
import time

GITHUB_USER = "Ppp2048"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    pullRequests(first: 1) { totalCount }
    mergedPRs: pullRequests(states: MERGED) { totalCount }
    openPRs: pullRequests(states: OPEN) { totalCount }
  }
}
""".strip()


def run_gh_json(args, retries=3):
    """Run a gh CLI command and parse JSON output with short retries."""
    for attempt in range(retries):
        try:
            output = subprocess.check_output(["gh", *args], text=True)
            return json.loads(output)
        except Exception as exc:
            if attempt < retries - 1:
                time.sleep(2)
                continue
            print(f"Error running gh {' '.join(args)}: {exc}", file=sys.stderr)
            return None


def is_external_pr(pr, username=GITHUB_USER):
    """Return True if the PR targets a repository outside the user's namespace."""
    repo_name = pr.get("repository", {}).get("nameWithOwner", "")
    return bool(repo_name) and not repo_name.lower().startswith(f"{username.lower()}/")


def fetch_external_prs(state="merged", username=GITHUB_USER):
    """Fetch external PRs for a given state ('merged' or 'open')."""
    args = [
        "search",
        "prs",
        "--author",
        username,
        "--limit",
        "100",
        "--json",
        "repository,title,url,closedAt,createdAt,number,isDraft",
    ]
    if state == "merged":
        args.append("--merged")
    elif state == "open":
        args.extend(["--state", "open"])
    else:
        raise ValueError(f"Unsupported PR state: {state}")

    prs = run_gh_json(args)
    if prs is None:
        return None

    external = [p for p in prs if is_external_pr(p, username=username)]
    sort_field = "closedAt" if state == "merged" else "createdAt"
    external.sort(key=lambda p: p.get(sort_field) or "", reverse=True)
    return external


def fetch_total_pr_counts(username=GITHUB_USER):
    """Fetch total GitHub PR counts (all repos) via GraphQL."""
    data = run_gh_json(
        [
            "api",
            "graphql",
            "-f",
            f"query={GRAPHQL_QUERY}",
            "-F",
            f"login={username}",
        ]
    )
    if not data:
        return None
    user_data = data.get("data", {}).get("user", {})
    return {
        "total": user_data.get("pullRequests", {}).get("totalCount", 0),
        "merged": user_data.get("mergedPRs", {}).get("totalCount", 0),
        "open": user_data.get("openPRs", {}).get("totalCount", 0),
    }


def escape_md(text):
    """Escape markdown table pipe characters cleanly."""
    return text.replace("|", "\\|").strip()


def format_merged_row(pr):
    repo = pr["repository"]["nameWithOwner"]
    title = escape_md(pr["title"])
    url = pr["url"]
    num = pr["number"]
    date = pr["closedAt"][:10] if pr.get("closedAt") else "N/A"
    badge = '<img src="https://img.shields.io/badge/Merged-8957e5?style=flat-square&logo=git&logoColor=white" alt="Merged" />'
    return f"| **{repo}** | {title} | [#{num}]({url}) | `{date}` | {badge} |"


def format_open_row(pr):
    repo = pr["repository"]["nameWithOwner"]
    title = escape_md(pr["title"])
    url = pr["url"]
    num = pr["number"]
    date = pr["createdAt"][:10] if pr.get("createdAt") else "N/A"
    if pr.get("isDraft"):
        badge = '<img src="https://img.shields.io/badge/Draft-6e7681?style=flat-square&logo=github&logoColor=white" alt="Draft" />'
    else:
        badge = '<img src="https://img.shields.io/badge/In_Review-38bdf8?style=flat-square&logo=github&logoColor=white" alt="In Review" />'
    return f"| **{repo}** | {title} | [#{num}]({url}) | `{date}` | {badge} |"


def format_pr_table(prs, kind="merged", top_k=5):
    """Render a markdown table (with collapsible <details> if more than top_k)."""
    if kind == "merged":
        header = [
            "| Repository | Contribution Highlight | Pull Request | Merged Date | Status |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
        row_fn = format_merged_row
        more_label = "Merged PRs"
        empty_msg = "_No merged upstream PRs found yet._"
    else:
        header = [
            "| Repository | Contribution Highlight | Pull Request | Opened Date | Status |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ]
        row_fn = format_open_row
        more_label = "Open PRs"
        empty_msg = "_No open upstream PRs at the moment._"

    if not prs:
        return empty_msg

    if len(prs) <= top_k:
        return "\n".join([*header, *(row_fn(p) for p in prs)])

    top_lines = [*header, *(row_fn(p) for p in prs[:top_k])]
    more_lines = [*header, *(row_fn(p) for p in prs[top_k:])]
    remaining = len(prs) - top_k
    details = (
        f"<details>\n"
        f"<summary><b>Show More Upstream Contributions (Expand {remaining} Additional {more_label})</b></summary>\n"
        f"<br />\n\n"
        f"{chr(10).join(more_lines)}\n\n"
        f"</details>"
    )
    return "\n".join(top_lines) + "\n\n" + details


def replace_marker_block(content, marker_prefix, body):
    """Replace content between <!-- PREFIX_START --> and <!-- PREFIX_END -->."""
    pattern = rf"(<!-- {marker_prefix}_START -->)(.*?)(<!-- {marker_prefix}_END -->)"
    if not re.search(pattern, content, flags=re.DOTALL):
        return content, False
    updated = re.sub(
        pattern,
        lambda m: f"{m.group(1)}\n\n{body}\n\n{m.group(3)}",
        content,
        flags=re.DOTALL,
    )
    return updated, True


def write_badge_json(path, label, message, color, logo="github"):
    """Write a Shields.io endpoint JSON file if content changed."""
    payload = {
        "schemaVersion": 1,
        "label": label,
        "message": message,
        "color": color,
        "namedLogo": logo,
        "logoColor": "white",
    }
    serialized = json.dumps(payload, indent=2) + "\n"
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            if f.read() == serialized:
                return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(serialized)
    return True


def sync_all(repo_dir=None):
    """Fetch PR metrics and update badges + README.md."""
    if repo_dir is None:
        repo_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    readme_path = os.path.join(repo_dir, "README.md")
    badges_dir = os.path.join(repo_dir, ".github", "badges")

    merged_prs = fetch_external_prs("merged")
    open_prs = fetch_external_prs("open")
    totals = fetch_total_pr_counts()

    if merged_prs is None or open_prs is None:
        print("Failed to retrieve PR lists from GitHub.", file=sys.stderr)
        return False

    repos_touched = sorted(
        {p["repository"]["nameWithOwner"] for p in [*merged_prs, *open_prs]}
    )
    total_all_prs = totals["total"] if totals else (len(merged_prs) + len(open_prs))

    changed = False
    changed |= write_badge_json(
        os.path.join(badges_dir, "merged-prs.json"),
        "Merged Upstream PRs",
        f"{len(merged_prs)} merged",
        "8957e5",
        logo="git",
    )
    changed |= write_badge_json(
        os.path.join(badges_dir, "open-prs.json"),
        "Open Upstream PRs",
        f"{len(open_prs)} in review",
        "38bdf8",
        logo="github",
    )
    changed |= write_badge_json(
        os.path.join(badges_dir, "total-prs.json"),
        "Total GitHub PRs",
        f"{total_all_prs} total",
        "238636",
        logo="github",
    )
    changed |= write_badge_json(
        os.path.join(badges_dir, "oss-repos.json"),
        "Upstream Repositories",
        f"{len(repos_touched)} active",
        "0ea5e9",
        logo="git",
    )

    if not os.path.exists(readme_path):
        print(f"README not found at {readme_path}", file=sys.stderr)
        return changed

    with open(readme_path, "r", encoding="utf-8") as f:
        content = f.read()

    summary_line = (
        f"> **Live Tracker:** `{len(merged_prs)}` merged upstream · "
        f"`{len(open_prs)}` active in review across `{len(repos_touched)}` external repositories · "
        f"`{total_all_prs}` total PRs authored on GitHub *(auto-synced every 6h)*"
    )
    merged_table = format_pr_table(merged_prs, kind="merged", top_k=5)
    open_table = format_pr_table(open_prs, kind="open", top_k=5)

    updated = content
    updated, ok_summary = replace_marker_block(updated, "PR_SUMMARY_LINE", summary_line)
    updated, ok_merged = replace_marker_block(updated, "MERGED_PRS", merged_table)
    updated, ok_open = replace_marker_block(updated, "OPEN_PRS", open_table)

    if not (ok_summary and ok_merged and ok_open):
        print("One or more README sync markers were not found.", file=sys.stderr)

    if updated != content:
        with open(readme_path, "w", encoding="utf-8") as f:
            f.write(updated)
        changed = True
        print("README.md and live badges updated.")
    elif changed:
        print("Live badge JSONs updated; README.md unchanged.")
    else:
        print("Everything already up to date.")

    return changed


if __name__ == "__main__":
    sync_all()
