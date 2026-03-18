#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch GitLab MR discussions and write them into todo.md."
    )
    parser.add_argument(
        "--mr",
        required=True,
        help="Merge request IID like '123' or full MR URL.",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("GITLAB_HOST"),
        help="GitLab base URL, e.g. https://gitlab.path.com.tr. Defaults to env or git remote.",
    )
    parser.add_argument(
        "--project",
        default=os.getenv("GITLAB_PROJECT_PATH"),
        help="GitLab project path, e.g. group/project. Defaults to env or git remote.",
    )
    parser.add_argument(
        "--output",
        default="todo.md",
        help="Output markdown file path. Default: todo.md",
    )
    parser.add_argument(
        "--only-unresolved",
        action="store_true",
        help="Write only unresolved discussions.",
    )
    return parser.parse_args()


def run_git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def detect_remote() -> tuple[str | None, str | None]:
    try:
        remote = run_git("remote", "get-url", "origin")
    except Exception:
        return None, None

    ssh_match = re.match(r"git@(?P<host>[^:]+):(?P<path>.+?)(?:\.git)?$", remote)
    if ssh_match:
        return (
            f"https://{ssh_match.group('host')}",
            ssh_match.group("path").removesuffix(".git"),
        )

    https_match = re.match(r"https?://(?P<host>[^/]+)/(?P<path>.+?)(?:\.git)?$", remote)
    if https_match:
        return (
            f"https://{https_match.group('host')}",
            https_match.group("path").removesuffix(".git"),
        )

    return None, None


def parse_mr(value: str) -> tuple[str | None, str]:
    url_match = re.match(
        r"(?P<host>https?://[^/]+)/(?P<project>.+)/-/merge_requests/(?P<iid>\d+)",
        value,
    )
    if url_match:
        return url_match.group("host"), url_match.group("iid")
    if value.isdigit():
        return None, value
    raise SystemExit(f"Unsupported --mr value: {value}")


def build_request(url: str, token: str) -> urllib.request.Request:
    request = urllib.request.Request(url)
    request.add_header("PRIVATE-TOKEN", token)
    request.add_header("Accept", "application/json")
    return request


def fetch_json(url: str, token: str) -> tuple[object, dict[str, str]]:
    request = build_request(url, token)
    try:
        with urllib.request.urlopen(request) as response:
            data = json.loads(response.read().decode("utf-8"))
            headers = {k.lower(): v for k, v in response.headers.items()}
            return data, headers
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"GitLab API error {exc.code} for {url}\n{body}") from exc


def fetch_all_pages(url: str, token: str) -> list[dict]:
    items: list[dict] = []
    next_url: str | None = url

    while next_url:
        data, headers = fetch_json(next_url, token)
        if not isinstance(data, list):
            raise SystemExit(f"Expected list response from {next_url}")
        items.extend(data)
        next_page = headers.get("x-next-page")
        if next_page:
            parsed = urllib.parse.urlparse(next_url)
            query = urllib.parse.parse_qs(parsed.query)
            query["page"] = [next_page]
            next_query = urllib.parse.urlencode(query, doseq=True)
            next_url = urllib.parse.urlunparse(parsed._replace(query=next_query))
        else:
            next_url = None

    return items


def strip_markdown(text: str) -> str:
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_>#-]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def summarize_issue(body: str) -> str:
    cleaned = strip_markdown(body)
    if not cleaned:
      return "Review comment needs manual inspection."

    first_sentence = re.split(r"(?<=[.!?])\s+", cleaned, maxsplit=1)[0].strip()
    summary = first_sentence or cleaned
    if len(summary) > 180:
        summary = summary[:177].rstrip() + "..."

    if not re.match(r"^(fix|update|remove|rename|check|investigate|handle|avoid|ensure)\b", summary, re.I):
        summary = f"Review and address: {summary}"

    return summary


def extract_location(note: dict) -> tuple[str | None, str | None]:
    position = note.get("position") or {}
    file_path = position.get("new_path") or position.get("old_path")
    line = (
        position.get("new_line")
        or position.get("old_line")
        or position.get("line_range", {})
        .get("start", {})
        .get("new_line")
        or position.get("line_range", {})
        .get("start", {})
        .get("old_line")
    )
    return file_path, str(line) if line else None


def normalize_discussion(discussion: dict, host: str, project: str, mr_iid: str) -> dict | None:
    notes = [note for note in discussion.get("notes", []) if not note.get("system")]
    if not notes:
        return None

    first_note = notes[0]
    last_note = notes[-1]
    file_path, line = extract_location(first_note)
    note_id = last_note.get("id")
    note_url = None
    if note_id:
        note_url = f"{host}/{project}/-/merge_requests/{mr_iid}#note_{note_id}"

    return {
        "resolved": bool(discussion.get("resolved")),
        "author": (last_note.get("author") or {}).get("name") or "Unknown",
        "created_at": last_note.get("created_at") or "",
        "body": (last_note.get("body") or "").strip(),
        "issue": summarize_issue(last_note.get("body") or ""),
        "file_path": file_path,
        "line": line,
        "url": note_url,
    }


def format_item(index: int, item: dict) -> str:
    location = item["file_path"] or "General"
    if item["line"]:
        location = f"{location}:{item['line']}"

    lines = [
        f"{index}. [{location}] {item['issue']}",
        f"   Status: {'resolved' if item['resolved'] else 'unresolved'}",
        f"   Author: {item['author']}",
    ]
    if item["created_at"]:
        lines.append(f"   Created: {item['created_at']}")
    if item["url"]:
        lines.append(f"   Link: {item['url']}")
    lines.append(f"   Comment: {item['body'] or '(empty comment)'}")
    return "\n".join(lines)


def build_markdown(
    host: str,
    project: str,
    mr_iid: str,
    discussions: list[dict],
    only_unresolved: bool,
) -> str:
    unresolved = [item for item in discussions if not item["resolved"]]
    resolved = [item for item in discussions if item["resolved"]]

    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    lines = [
        "# GitLab Review TODO",
        "",
        f"- Project: `{project}`",
        f"- Merge Request: `!{mr_iid}`",
        f"- Generated At: `{generated_at}`",
        f"- Source: {host}/{project}/-/merge_requests/{mr_iid}",
        "",
        "## Unresolved Issues",
        "",
    ]

    if unresolved:
        lines.extend(format_item(index, item) for index, item in enumerate(unresolved, start=1))
    else:
        lines.append("No unresolved discussions found.")

    if not only_unresolved:
        lines.extend(["", "## Resolved Or Informational Comments", ""])
        if resolved:
            lines.extend(format_item(index, item) for index, item in enumerate(resolved, start=1))
        else:
            lines.append("No resolved or informational comments found.")

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    token = os.getenv("GITLAB_TOKEN") or os.getenv("GITLAB_PRIVATE_TOKEN")
    if not token:
        raise SystemExit("Set GITLAB_TOKEN or GITLAB_PRIVATE_TOKEN before running.")

    mr_host, mr_iid = parse_mr(args.mr)
    remote_host, remote_project = detect_remote()

    host = (args.host or mr_host or remote_host or "").rstrip("/")
    project = args.project or remote_project

    if not host:
        raise SystemExit("Could not determine GitLab host. Use --host or set GITLAB_HOST.")
    if not project:
        raise SystemExit(
            "Could not determine GitLab project path. Use --project or set GITLAB_PROJECT_PATH."
        )

    encoded_project = urllib.parse.quote(project, safe="")
    discussions_url = (
        f"{host}/api/v4/projects/{encoded_project}/merge_requests/{mr_iid}/discussions"
        "?per_page=100"
    )
    raw_discussions = fetch_all_pages(discussions_url, token)

    discussions = []
    for discussion in raw_discussions:
        normalized = normalize_discussion(discussion, host, project, mr_iid)
        if normalized:
            discussions.append(normalized)

    if args.only_unresolved:
        discussions = [item for item in discussions if not item["resolved"]]

    markdown = build_markdown(host, project, mr_iid, discussions, args.only_unresolved)
    output_path = Path(args.output)
    output_path.write_text(markdown, encoding="utf-8")

    print(f"Wrote {output_path} with {len(discussions)} discussion item(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
