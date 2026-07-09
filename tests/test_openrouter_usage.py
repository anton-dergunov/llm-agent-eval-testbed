from scripts.openrouter_usage import build_summary


def test_build_summary_computes_account_credits_remaining():
    text = build_summary(
        {
            "data": {
                "label": "sk-test",
                "limit": None,
                "limit_remaining": None,
                "usage": 63.5,
                "usage_daily": 24.0,
                "usage_weekly": 63.5,
                "usage_monthly": 63.5,
                "expires_at": "2026-08-01T10:06:05.257Z",
            }
        },
        {"data": {"total_credits": 27146, "total_usage": 25762.919288609}},
    )

    assert "key_limit: unlimited" in text
    assert "account_credits_remaining: 1383.080711" in text
