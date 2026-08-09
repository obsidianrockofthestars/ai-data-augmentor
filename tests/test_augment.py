"""Tests for src/augment.py enrichment-tier logic.

Covers:
  - _next_tier progression through all tiers, including terminal behavior at
    tier 4 (the rolling-news tier re-runs forever, it never advances past 4).
  - The tier-4 rolling recent_news log cap: over 5+ simulated enrichment
    rounds the log must stay capped at 3 entries, newest-first, oldest
    dropping off. (This is the bug fixed after the 2026-08-06 review, which
    previously had only a 5-round manual shell verification.)
  - _rollup_momentum and missing_fields_for helpers.

No network: enrich_live's only external boundary is `import anthropic` +
client.messages.create(...), so a fake anthropic module is installed in
sys.modules. Everything else (tier selection, log capping, row mutation,
CSV-shaped state) is the real code under test, unmocked.
"""
import csv
import os
import subprocess
import sys
import types

import pytest

import augment
from augment import (
    ENRICH_TIER_FIELDS,
    _next_tier,
    _rollup_momentum,
    enrich_live,
    missing_fields_for,
)


# ---------------------------------------------------------------------------
# _next_tier progression
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "current, expected",
    [
        (0, 2),   # brand-new row (no enrichment yet) starts at tier 2
        (1, 2),   # anything below 2 normalizes to the first enrichment tier
        (2, 3),   # contact info done -> ownership/trading next
        (3, 4),   # trading done -> rolling signal log next
        (4, 4),   # terminal: tier 4 re-runs every time to accumulate news
        (7, 4),   # out-of-range state degrades safely to the terminal tier
    ],
)
def test_next_tier_progression(current, expected):
    assert _next_tier(current) == expected


def test_next_tier_walks_2_3_then_sticks_at_4():
    tier, seen = 0, []
    for _ in range(6):
        tier = _next_tier(tier)
        seen.append(tier)
    assert seen == [2, 3, 4, 4, 4, 4]


# ---------------------------------------------------------------------------
# Fake Anthropic client: the ONLY thing stubbed is the external API boundary.
# ---------------------------------------------------------------------------

class FakeBlock:
    type = "tool_use"

    def __init__(self, name, input_):
        self.name = name
        self.input = input_


class FakeMessage:
    def __init__(self, content):
        self.content = content


def make_fake_anthropic(news_text_fn=None, fail_for=frozenset()):
    """Build a fake `anthropic` module whose messages.create answers whichever
    enrichment tool the real code forced via tool_choice, with schema-shaped data.

    news_text_fn(company, call_index) -> the recent_news string for a tier-4 call.
    fail_for: company names whose calls raise (simulates a per-company API failure).
    """
    state = {"tier4_calls": 0, "created_with_key": None, "tool_choice_sequence": []}

    class FakeMessages:
        def create(self, *, model, max_tokens, system, tools, tool_choice, messages):
            # Model the real two-call protocol (bug fix 2026-08-09): call 1 must be
            # tool_choice auto WITH web_search available (so the model can actually
            # search); call 2, if needed, forces the report tool. The fake answers
            # on the auto call, exercising the happy path.
            state["tool_choice_sequence"].append(tool_choice.get("type"))
            assert any(t.get("type") == "web_search_20250305" for t in tools), (
                "web_search tool must be offered on every enrichment call"
            )
            if tool_choice.get("type") == "auto":
                tool_name = next(t["name"] for t in tools if t.get("type") != "web_search_20250305")
            else:
                tool_name = tool_choice["name"]
            prompt = messages[0]["content"]
            for company in fail_for:
                if company in prompt:
                    raise RuntimeError(f"simulated API failure for {company}")
            if tool_name == "report_contact_enrichment":
                data = {"social_links": "LinkedIn: https://linkedin.example/acme; Instagram: @acme"}
            elif tool_name == "report_trading_enrichment":
                data = {
                    "is_public": "PRIVATE",
                    "stock_ticker": "N/A",
                    "parent_company": "independent",
                    "employee_estimate": "100-500",
                }
            elif tool_name == "report_signal_enrichment":
                state["tier4_calls"] += 1
                text = (
                    news_text_fn(prompt, state["tier4_calls"])
                    if news_text_fn
                    else f"news item {state['tier4_calls']}"
                )
                data = {"recent_news": text, "signal": "POSITIVE"}
            else:
                raise AssertionError(f"unexpected tool requested: {tool_name}")
            return FakeMessage([FakeBlock(tool_name, data)])

    class FakeAnthropic:
        def __init__(self, api_key=None):
            state["created_with_key"] = api_key
            self.messages = FakeMessages()

    module = types.ModuleType("anthropic")
    module.Anthropic = FakeAnthropic
    module._state = state
    return module


@pytest.fixture
def fake_api(monkeypatch):
    def install(**kwargs):
        module = make_fake_anthropic(**kwargs)
        monkeypatch.setitem(sys.modules, "anthropic", module)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
        return module

    return install


# ---------------------------------------------------------------------------
# enrich_live: tier fields, tier state, and the tier-4 rolling log cap
# ---------------------------------------------------------------------------

def test_first_two_rounds_fill_tier_2_then_tier_3_fields(fake_api):
    fake_api()
    rows = [{"company_name": "Acme Outdoor Co"}]

    enrich_live(rows, "test-model", 0.0, "2026-08-01")
    assert rows[0]["enrichment_tier"] == "2"
    assert rows[0]["social_links"].startswith("LinkedIn:")
    assert rows[0]["last_enriched"] == "2026-08-01"

    enrich_live(rows, "test-model", 0.0, "2026-08-02")
    assert rows[0]["enrichment_tier"] == "3"
    for f in ENRICH_TIER_FIELDS[3]:
        assert rows[0][f] != ""
    assert rows[0]["is_public"] == "PRIVATE"
    # tier-2 result must survive the tier-3 round untouched
    assert rows[0]["social_links"].startswith("LinkedIn:")


def test_tier_4_log_caps_at_3_newest_first_over_5_plus_rounds(fake_api):
    """The regression test for the unbounded-log bug: 7 total rounds = 5 tier-4
    rounds. The recent_news log must hold exactly the 3 newest dated entries,
    newest first, with the older tier-4 entries dropped."""
    fake_api()
    rows = [{"company_name": "Acme Outdoor Co"}]

    dates = [f"2026-08-{d:02d}" for d in range(1, 8)]  # 7 rounds
    for today in dates:
        enrich_live(rows, "test-model", 0.0, today)

    # rounds 3..7 were tier 4 -> tier-4 news items 1..5 exist, log keeps 3, 4, 5
    log = rows[0]["recent_news"]
    entries = log.split(" | ")
    assert len(entries) == 3, f"log not capped: {log!r}"
    assert entries == [
        "[2026-08-07] news item 5",
        "[2026-08-06] news item 4",
        "[2026-08-05] news item 3",
    ]
    # the two oldest tier-4 entries fell off
    assert "news item 1" not in log
    assert "news item 2" not in log
    # tier is terminal and the stamp tracks the latest round
    assert rows[0]["enrichment_tier"] == "4"
    assert rows[0]["last_enriched"] == "2026-08-07"
    assert rows[0]["momentum"] == "Positive"


def test_tier_4_log_never_exceeds_cap_at_any_intermediate_round(fake_api):
    """The cap must hold after EVERY round, not just the last one (the original
    bug was precisely that intermediate rounds grew the log unboundedly)."""
    fake_api()
    rows = [{"company_name": "Acme Outdoor Co", "enrichment_tier": "3"}]

    for i in range(1, 9):  # 8 consecutive tier-4 rounds
        enrich_live(rows, "test-model", 0.0, f"2026-08-{i:02d}")
        entries = rows[0]["recent_news"].split(" | ")
        assert len(entries) <= 3, f"cap broke on round {i}: {rows[0]['recent_news']!r}"
        assert entries[0] == f"[2026-08-{i:02d}] news item {i}", "newest entry must lead"


def test_tier_4_treats_prior_not_found_log_as_empty(fake_api):
    fake_api()
    rows = [{"company_name": "Acme Outdoor Co", "enrichment_tier": "3", "recent_news": "NOT FOUND"}]
    enrich_live(rows, "test-model", 0.0, "2026-08-05")
    # the placeholder must not survive as a fake "entry" in the rolling log
    assert rows[0]["recent_news"] == "[2026-08-05] news item 1"


def test_failed_enrichment_leaves_row_tier_unchanged(fake_api, capsys):
    fake_api(fail_for={"Broken Gear Inc"})
    rows = [
        {"company_name": "Acme Outdoor Co", "enrichment_tier": "2"},
        {"company_name": "Broken Gear Inc", "enrichment_tier": "2"},
    ]
    enrich_live(rows, "test-model", 0.0, "2026-08-05")

    assert rows[0]["enrichment_tier"] == "3"          # healthy row advanced
    assert rows[1]["enrichment_tier"] == "2"          # failed row did NOT advance
    assert rows[1]["last_enriched"] == ""             # and was not stamped
    assert "WARN: enrichment failed for Broken Gear Inc" in capsys.readouterr().err


def test_enrich_live_exits_without_api_key(fake_api, monkeypatch):
    fake_api()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit) as excinfo:
        enrich_live([{"company_name": "Acme"}], "test-model", 0.0, "2026-08-05")
    assert excinfo.value.code == 1


# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "signal, expected",
    [
        ("POSITIVE", "Positive"),
        ("positive", "Positive"),
        ("NEGATIVE", "Negative"),
        ("NEUTRAL", "Neutral"),
        ("", "Neutral"),
        (None, "Neutral"),
        ("GIBBERISH", "Neutral"),
    ],
)
def test_rollup_momentum_maps_latest_signal(signal, expected):
    assert _rollup_momentum(signal) == expected


def test_missing_fields_for_complete_row_is_empty():
    row = {"confidence": "HIGH", "location": "Denver, CO",
           "phone": "555-0100", "website": "https://a.example"}
    assert missing_fields_for(row) == []


def test_missing_fields_for_flags_low_confidence_and_not_found():
    row = {"confidence": "LOW", "location": "NOT FOUND",
           "phone": "", "website": "https://a.example"}
    missing = missing_fields_for(row)
    assert missing[0] == "overall confidence (currently LOW)"
    assert "location" in missing
    assert "phone" in missing
    assert "website" not in missing


# ---------------------------------------------------------------------------
# Regression: offline seed lookup survives the "Name (Qualifier)" rename
# (audit 2026-08-08 bug 2 -- starter "Stanley" vs seed "Stanley (Stanley 1913)")
# ---------------------------------------------------------------------------

SEED_FIELDS = ["company_name", "location", "phone", "website", "confidence", "source_url", "notes"]


def write_seed_csv(path, rows, fieldnames=None):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames or SEED_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return str(path)


def seed_row(name, **overrides):
    row = {
        "company_name": name,
        "location": "Seattle, WA",
        "phone": "1-800-555-0100",
        "website": "https://example.com",
        "confidence": "HIGH",
        "source_url": "https://example.com/contact",
        "notes": "",
    }
    row.update(overrides)
    return row


def test_offline_exact_match_still_wins(tmp_path):
    seed = write_seed_csv(tmp_path / "seed.csv", [seed_row("Patagonia")])
    results = augment.augment_offline(["Patagonia"], seed)
    assert results[0]["location"] == "Seattle, WA"


def test_offline_unique_renamed_seed_row_is_used(tmp_path):
    seed = write_seed_csv(tmp_path / "seed.csv", [seed_row("Stanley (Stanley 1913)")])
    results = augment.augment_offline(["Stanley"], seed)
    assert results[0]["company_name"] == "Stanley (Stanley 1913)"
    assert results[0]["location"] == "Seattle, WA"
    assert results[0]["confidence"] == "HIGH"


def test_offline_ambiguous_rename_falls_back_to_not_found(tmp_path):
    seed = write_seed_csv(
        tmp_path / "seed.csv",
        [seed_row("Stanley (Stanley 1913)"), seed_row("Stanley (Stanley Tools)")],
    )
    results = augment.augment_offline(["Stanley"], seed)
    assert results[0]["company_name"] == "Stanley"
    assert results[0]["location"] == "NOT FOUND"
    assert results[0]["confidence"] == "LOW"


def test_offline_no_match_and_prefix_without_paren_stay_not_found(tmp_path):
    # "Stanleyville Gear" must NOT be treated as a rename of "Stanley"
    seed = write_seed_csv(tmp_path / "seed.csv", [seed_row("Stanleyville Gear")])
    results = augment.augment_offline(["Stanley"], seed)
    assert results[0]["location"] == "NOT FOUND"


def test_offline_exact_match_beats_renamed_candidate(tmp_path):
    seed = write_seed_csv(
        tmp_path / "seed.csv",
        [seed_row("Stanley", location="Exact, US"), seed_row("Stanley (Stanley 1913)")],
    )
    results = augment.augment_offline(["Stanley"], seed)
    assert results[0]["location"] == "Exact, US"


# ---------------------------------------------------------------------------
# Regression: base augmentation must never destroy enrichment state
# (audit 2026-08-08 bug 1 -- main() wrote only the 7 base columns).
# Runs the real CLI end-to-end via subprocess, offline mode, no network.
# ---------------------------------------------------------------------------

AUGMENT_SCRIPT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src", "augment.py"))

FULL_FIELDS = SEED_FIELDS + [
    "enrichment_tier", "social_links", "is_public", "stock_ticker",
    "parent_company", "employee_estimate", "recent_news", "momentum", "last_enriched",
]


def run_base_augment(input_csv, output_csv, seed_csv):
    return subprocess.run(
        [sys.executable, AUGMENT_SCRIPT, "--input", str(input_csv),
         "--output", str(output_csv), "--offline", "--seed", str(seed_csv)],
        capture_output=True, text=True,
    )


def read_csv_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def test_base_rerun_preserves_existing_enrichment_columns(tmp_path):
    """Simulates the weekly CI sequence: an output CSV already enriched to tier 4
    gets re-augmented by a base run replaying a base-only seed. The enrichment
    columns must survive, so the next --enrich step advances from the CURRENT
    tier instead of restarting at 0 -> 2."""
    starter = tmp_path / "starter.csv"
    with open(starter, "w", newline="", encoding="utf-8") as f:
        f.write("company_name\nAcme Outdoor Co\n")
    seed = write_seed_csv(tmp_path / "seed.csv", [seed_row("Acme Outdoor Co")])

    enriched = seed_row("Acme Outdoor Co")
    enriched.update(
        enrichment_tier="4",
        social_links="LinkedIn: https://linkedin.example/acme",
        is_public="PRIVATE",
        stock_ticker="N/A",
        parent_company="independent",
        employee_estimate="100-500",
        recent_news="[2026-08-01] launched a new pack line",
        momentum="Positive",
        last_enriched="2026-08-01",
    )
    output = tmp_path / "out.csv"
    write_seed_csv(output, [enriched], fieldnames=FULL_FIELDS)

    result = run_base_augment(starter, output, seed)
    assert result.returncode == 0, result.stdout + result.stderr

    fieldnames, rows = read_csv_rows(output)
    assert fieldnames == FULL_FIELDS, "output must always carry the full schema"
    row = rows[0]
    assert row["enrichment_tier"] == "4"
    assert row["recent_news"] == "[2026-08-01] launched a new pack line"
    assert row["social_links"] == "LinkedIn: https://linkedin.example/acme"
    assert row["momentum"] == "Positive"
    assert row["last_enriched"] == "2026-08-01"
    # base fields still come from the (re-)augmentation itself
    assert row["location"] == "Seattle, WA"


def test_base_run_to_fresh_output_writes_full_schema_with_blank_enrichment(tmp_path):
    starter = tmp_path / "starter.csv"
    with open(starter, "w", newline="", encoding="utf-8") as f:
        f.write("company_name\nAcme Outdoor Co\n")
    seed = write_seed_csv(tmp_path / "seed.csv", [seed_row("Acme Outdoor Co")])
    output = tmp_path / "fresh.csv"

    result = run_base_augment(starter, output, seed)
    assert result.returncode == 0, result.stdout + result.stderr

    fieldnames, rows = read_csv_rows(output)
    assert fieldnames == FULL_FIELDS
    assert rows[0]["enrichment_tier"] == ""  # nothing invented for a fresh file


def test_seed_enrichment_values_survive_offline_replay_roundtrip(tmp_path):
    """CI's actual default: seed and output are the SAME committed 16-column file.
    Replaying it back over itself must be lossless for enrichment columns."""
    starter = tmp_path / "starter.csv"
    with open(starter, "w", newline="", encoding="utf-8") as f:
        f.write("company_name\nAcme Outdoor Co\n")
    enriched = seed_row("Acme Outdoor Co")
    enriched.update(enrichment_tier="3", is_public="PUBLIC", stock_ticker="ACME",
                    parent_company="independent", employee_estimate="1,000-5,000",
                    last_enriched="2026-08-01")
    shared = write_seed_csv(tmp_path / "data.csv", [enriched], fieldnames=FULL_FIELDS)

    result = run_base_augment(starter, shared, shared)
    assert result.returncode == 0, result.stdout + result.stderr

    fieldnames, rows = read_csv_rows(shared)
    assert fieldnames == FULL_FIELDS
    assert rows[0]["enrichment_tier"] == "3"
    assert rows[0]["stock_ticker"] == "ACME"


# ---------------------------------------------------------------------------
# call_enrich_agent: the search-starvation regression (found in the first real
# tier-3 run, 2026-08-09). A forced tool_choice on the first call meant the
# web_search tool could never run, so the model reported UNKNOWN for 42/50
# companies. The first call must be tool_choice auto; forcing is only allowed
# as the SECOND call, after the model has had the chance to search.
# ---------------------------------------------------------------------------

def test_enrich_first_call_is_auto_so_search_can_run(fake_api):
    module = fake_api()
    rows = [{"company_name": "Acme Outdoor Co"}]
    enrich_live(rows, "test-model", 0.0, "2026-08-01")
    assert module._state["tool_choice_sequence"][0] == "auto"
    assert "tool" not in module._state["tool_choice_sequence"][:1]


def test_enrich_falls_back_to_forced_report_when_auto_call_returns_no_report(fake_api, monkeypatch):
    """If the model spends call 1 searching/answering in text, call 2 must force
    the report tool and the parsed result must come from that second call."""
    module = fake_api()
    real_create = module.Anthropic(api_key="x").messages.create
    calls = {"n": 0}

    class TwoStepMessages:
        def create(self, *, model, max_tokens, system, tools, tool_choice, messages):
            calls["n"] += 1
            if tool_choice.get("type") == "auto":
                # simulate: model searched and answered in prose, no report tool call
                block = FakeBlock("web_search", {})
                block.type = "server_tool_use"
                return FakeMessage([block])
            assert tool_choice == {"type": "tool", "name": "report_contact_enrichment"}
            assert len(messages) == 3  # prompt, assistant search turn, forcing nudge
            return real_create(
                model=model, max_tokens=max_tokens, system=system, tools=tools,
                tool_choice=tool_choice, messages=[messages[0]],
            )

    module.Anthropic.messages_override = TwoStepMessages()
    monkeypatch.setattr(
        module.Anthropic, "__init__",
        lambda self, api_key=None: setattr(self, "messages", TwoStepMessages()),
    )
    rows = [{"company_name": "Acme Outdoor Co"}]
    enrich_live(rows, "test-model", 0.0, "2026-08-01")
    assert calls["n"] == 2
    assert rows[0]["enrichment_tier"] == "2"
    assert rows[0]["social_links"].startswith("LinkedIn:")
