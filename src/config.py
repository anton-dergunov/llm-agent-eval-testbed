import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
VERTEX_PROJECT = os.environ.get("MERIDIAN_VERTEX_PROJECT", os.environ.get("GOOGLE_CLOUD_PROJECT", ""))
VERTEX_LOCATION = os.environ.get("MERIDIAN_VERTEX_LOCATION", os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"))
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_API_BASE = "https://openrouter.ai/api/v1"

# Which gateway src/llm.py talks to: "openrouter" (default - real bot/user-sim/judge models,
# one API key, many vendors), "gemini" (Gemini Developer API), or "vertex" (Vertex AI using ADC).
LLM_PROVIDER = os.environ.get("MERIDIAN_LLM_PROVIDER", "openrouter")

# Per-provider default models, one entry per role. `None` means "fall back to BOT_MODEL"
# (used by the gemini branch, which historically ran all three roles on one cheap model).
_DEFAULT_MODELS = {
    "gemini": {"bot": "gemini-3.1-flash-lite", "user": None, "judge": None},
    "vertex": {"bot": "google/gemini-2.5-flash", "user": None, "judge": "google/gemini-2.5-pro"},
    "openrouter": {
        "bot": "anthropic/claude-sonnet-4.5",
        "user": "google/gemini-2.5-flash",
        "judge": "google/gemini-2.5-pro",
    },
}

BOT_MODEL = os.environ.get("MERIDIAN_BOT_MODEL", _DEFAULT_MODELS[LLM_PROVIDER]["bot"])
# Model for the simulated-customer LLM (src/simulate.py). Falls back to the bot's own model
# only where the provider has no distinct default (the gemini branch).
USER_SIM_MODEL = os.environ.get("MERIDIAN_USER_SIM_MODEL", _DEFAULT_MODELS[LLM_PROVIDER]["user"] or BOT_MODEL)
# Model for the LLM-as-judge in the eval harness (src/judge.py). A distinct model is
# preferable (a judge scoring its own output is biased); falls back to the bot's model only
# where the provider has no distinct default (the gemini branch).
JUDGE_MODEL = os.environ.get("MERIDIAN_JUDGE_MODEL", _DEFAULT_MODELS[LLM_PROVIDER]["judge"] or BOT_MODEL)

# Per-role sampling temperatures. The bot and judge want stable, repeatable behaviour (low);
# the simulated customer wants variety across repetitions (high), so N reps of one scenario
# explore genuinely different conversations rather than re-running the same one.
BOT_TEMPERATURE = float(os.environ.get("MERIDIAN_BOT_TEMPERATURE", "0.2"))
USER_SIM_TEMPERATURE = float(os.environ.get("MERIDIAN_USER_SIM_TEMPERATURE", "0.9"))
JUDGE_TEMPERATURE = float(os.environ.get("MERIDIAN_JUDGE_TEMPERATURE", "0.0"))

# Completion-token budget for judge calls. Reasoning models can burn hidden reasoning tokens
# into whatever budget they're given, which can produce empty or mid-JSON-truncated responses
# with no explicit max_tokens set at all. The retry gets a bigger budget still, on the theory
# that the first truncation was a budget problem.
JUDGE_MAX_TOKENS = int(os.environ.get("MERIDIAN_JUDGE_MAX_TOKENS", "4096"))
JUDGE_MAX_TOKENS_RETRY = int(os.environ.get("MERIDIAN_JUDGE_MAX_TOKENS_RETRY", "8192"))

# Default repetitions per scenario in the eval harness (src/eval_harness.py).
EVAL_DEFAULT_REPS = int(os.environ.get("MERIDIAN_EVAL_REPS", "3"))

# Bumped whenever SYSTEM_PROMPT or the hint-building logic changes, so every
# run/transcript can be tied to the prompt version that produced it.
PROMPT_VERSION = os.environ.get("MERIDIAN_PROMPT_VERSION", "meridian-slice-v8")

# Versioned template used by the simulated customer. This is separate from
# PROMPT_VERSION because it is an eval driver rather than the system under test.
USER_SIM_PROMPT_VERSION = os.environ.get("MERIDIAN_USER_SIM_PROMPT_VERSION", "meridian-user-sim-v1")

# Bumped whenever src/judge.py's dimension set, rubric wording, or judge prompt
# shape changes. Calibration is a property of a specific judge model + rubric.
JUDGE_RUBRIC_VERSION = os.environ.get("MERIDIAN_JUDGE_RUBRIC_VERSION", "judge-rubric-v4")

# Experiment-only configuration. Defaults retain the existing elapsed-time flow.
EXPERIMENT_ID = os.environ.get("MERIDIAN_EXPERIMENT_ID", "")
CONDITION_ID = os.environ.get("MERIDIAN_CONDITION_ID", "")
TIME_UX = os.environ.get("MERIDIAN_TIME_UX", "elapsed")
TIME_REFERENCE = os.environ.get("MERIDIAN_TIME_REFERENCE", "")

RATE_LIMIT_RPM = int(os.environ.get("MERIDIAN_RATE_LIMIT_RPM", "15" if LLM_PROVIDER == "gemini" else "60"))
LLM_MAX_RETRIES = 4
LLM_RETRY_BASE_DELAY_SECONDS = 1.0

# OpenRouter prompt caching controls. Sticky routing via session_id is safe and
# handled by the eval harness; explicit cache_control is opt-in because cache
# writes can affect routing and cost on providers such as Anthropic.
OPENROUTER_PROMPT_CACHE = os.environ.get("MERIDIAN_OPENROUTER_PROMPT_CACHE", "0") == "1"
OPENROUTER_CACHE_TTL = os.environ.get("MERIDIAN_OPENROUTER_CACHE_TTL", "5m")
# Route only to Zero Data Retention providers. On by default, as in all saved runs.
OPENROUTER_ZDR = os.environ.get("MERIDIAN_OPENROUTER_ZDR", "1") == "1"

# Verification tolerances
AMOUNT_TOLERANCE_PCT = 0.10
NAME_FUZZY_THRESHOLD = 0.85
MAX_ATTEMPTS_PER_QUESTION = 3

# Time verification: the customer's stated "how long ago" is matched against the
# transaction's true age with a tiered, deliberately generous tolerance - the
# time answer is a corroborating factor, not a precise one, and a genuine
# customer who misremembers slightly should still pass (a rare true miss falls
# back to human support).
SAME_DAY_THRESHOLD_MINUTES = 24 * 60  # transactions younger than this are "same-day"
SAME_DAY_TOLERANCE_MINUTES = int(os.environ.get("MERIDIAN_SAME_DAY_TOLERANCE_MINUTES", str(6 * 60)))  # same-day: flat +/- 6h window
MULTI_DAY_TOLERANCE_FLOOR_MINUTES = 24 * 60  # >=1 day old: at least +/- 1 day ...
MULTI_DAY_TOLERANCE_RELATIVE = 0.5  # ... or +/- 50% of the age, whichever is larger

# Dispute risk gate
DISPUTE_VELOCITY_THRESHOLD = 3  # disputes_last_30d >= this is a blocking signal

SCENARIOS_DIR = Path(os.environ.get("MERIDIAN_SCENARIOS_DIR", Path(__file__).resolve().parent.parent / "scenarios"))
KNOWLEDGE_BASE_PATH = Path(__file__).resolve().parent.parent / "knowledge_base" / "meridian_policies.yaml"

MAX_TURNS = 20
