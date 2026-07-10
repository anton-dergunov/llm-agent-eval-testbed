"""Dev runner for the judge-gold review UI.

Run with `gradio scripts/review_judge_gold_dev.py` while iterating on
scripts/review_judge_gold.py so UI updates are reflected live without manually
refreshing/restarting the browser session. Before this helper was renamed, the
command was `gradio scripts/review_judge_gold_reload.py`. Gradio's reload
runner imports this file rather than passing through our app parameters, so dev
defaults live in scripts/review_judge_gold_dev.yaml.
"""

import argparse
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.review_judge_gold import CSS, build_app, build_arg_parser

CONFIG_PATH = Path(__file__).with_suffix(".yaml")


def config_argv(parser: argparse.ArgumentParser) -> list[str]:
    config = yaml.safe_load(CONFIG_PATH.read_text()) or {}
    argv: list[str] = []
    actions = [action for action in parser._actions if action.dest != "help"]
    for action in actions:
        if action.dest not in config:
            continue
        value = config[action.dest]
        if value is None or value is False:
            continue
        option = next((item for item in action.option_strings if item.startswith("--")), None)
        if not option:
            continue
        if isinstance(action, argparse._StoreTrueAction):
            argv.append(option)
        elif isinstance(value, list):
            argv.extend([option, *[str(item) for item in value]])
        else:
            argv.extend([option, str(value)])
    return argv


parser = build_arg_parser()
args = parser.parse_args(config_argv(parser))
demo = build_app(args)


def main(argv: list[str] | None = None) -> None:
    if argv is None:
        demo.launch(
            server_name=args.host,
            server_port=args.port,
            share=False,
            footer_links=[],
            css=CSS,
        )
        return

    run_parser = build_arg_parser()
    run_args = run_parser.parse_args(argv)
    run_demo = build_app(run_args)
    run_demo.launch(
        server_name=run_args.host,
        server_port=run_args.port,
        share=False,
        footer_links=[],
        css=CSS,
    )


if __name__ == "__main__":
    main()
