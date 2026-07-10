# scripts/review_judge_gold_reload.py
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.review_judge_gold import CSS, build_app, build_arg_parser

args = build_arg_parser().parse_args([
    "--reports", "eval_results/judge-candidates-v1.json",
    "--labels", "calibration/judge_gold.jsonl",
    "--sample-id", "judge-pilot-v1",
    "--sample-size", "20",
    "--host", "0.0.0.0",
    "--port", "8501",
])

demo = build_app(args)

if __name__ == "__main__":
    demo.launch(
        server_name=args.host,
        server_port=args.port,
        share=False,
        footer_links=[],
        css=CSS,
    )
