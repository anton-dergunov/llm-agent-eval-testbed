#!/usr/bin/env python3
"""Print OpenRouter key/account usage for eval budgeting."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

from dotenv import load_dotenv


OPENROUTER_API_BASE = "https://openrouter.ai/api/v1"


def _get_json(url: str, api_key: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"OpenRouter request failed ({exc.code}): {body}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"OpenRouter request failed: {exc}") from exc


def _fmt(value) -> str:
    return "unlimited" if value is None else str(value)


def build_summary(key_payload: dict, credits_payload: dict) -> str:
    key = key_payload.get("data", {})
    credits = credits_payload.get("data", {})
    total_credits = credits.get("total_credits")
    total_usage = credits.get("total_usage")
    remaining = None
    if isinstance(total_credits, (int, float)) and isinstance(total_usage, (int, float)):
        remaining = total_credits - total_usage

    lines = [
        f"key: {key.get('label', 'unknown')}",
        f"expires_at: {key.get('expires_at') or 'n/a'}",
        f"key_limit: {_fmt(key.get('limit'))}",
        f"key_limit_remaining: {_fmt(key.get('limit_remaining'))}",
        f"key_usage_all_time: {key.get('usage', 0):.6f}",
        f"key_usage_daily: {key.get('usage_daily', 0):.6f}",
        f"key_usage_weekly: {key.get('usage_weekly', 0):.6f}",
        f"key_usage_monthly: {key.get('usage_monthly', 0):.6f}",
        f"account_total_credits: {total_credits if total_credits is not None else 'n/a'}",
        f"account_total_usage: {total_usage if total_usage is not None else 'n/a'}",
        f"account_credits_remaining: {remaining:.6f}" if remaining is not None else "account_credits_remaining: n/a",
    ]
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Print OpenRouter key/account usage")
    parser.add_argument("--api-base", default=OPENROUTER_API_BASE, help="OpenRouter API base URL")
    parser.add_argument("--json", action="store_true", help="print raw JSON payloads")
    return parser


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    args = build_arg_parser().parse_args(argv)
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise SystemExit("OPENROUTER_API_KEY is not set")

    api_base = args.api_base.rstrip("/")
    key_payload = _get_json(f"{api_base}/key", api_key)
    credits_payload = _get_json(f"{api_base}/credits", api_key)
    if args.json:
        print(json.dumps({"key": key_payload, "credits": credits_payload}, indent=2, ensure_ascii=False))
        return
    print(build_summary(key_payload, credits_payload))


if __name__ == "__main__":
    main(sys.argv[1:])
