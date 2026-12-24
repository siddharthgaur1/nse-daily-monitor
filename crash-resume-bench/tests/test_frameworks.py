"""Real processes, real SIGKILL, real frameworks. Only outcomes that do not depend on timing."""

import pytest

from crashbench.adapters import NAMES
from crashbench.trial import run_trial

REQUIRES = {"langgraph": "langgraph", "pydantic": "pydantic_ai", "burr": "burr", "restart": "sqlite3"}
CHECKPOINTED = [n for n in NAMES if n not in ("restart", "langgraph-exit")]


def needs(adapter):
    pytest.importorskip(REQUIRES[adapter.split("-")[0]])


@pytest.mark.parametrize("adapter", NAMES)
def test_no_crash_does_everything_once(adapter):
    needs(adapter)
    r = run_trial(adapter, None)
    assert (r.crashed, r.completed, r.duplicated, r.lost, r.model_calls) == (False, True, 0, 0, 4), r.error


@pytest.mark.parametrize("adapter", NAMES)
def test_dying_inside_the_tool_after_the_effect_always_repeats_it(adapter):
    needs(adapter)
    r = run_trial(adapter, "after_call")
    assert r.crashed and r.completed, r.error
    assert r.duplicated >= 1


@pytest.mark.parametrize("adapter", NAMES)
def test_a_business_key_stops_every_duplicate(adapter):
    needs(adapter)
    r = run_trial(adapter, "after_call", keys="business")
    assert r.crashed and r.completed, r.error
    assert (r.duplicated, r.lost) == (0, 0)


@pytest.mark.parametrize("adapter", [n for n in CHECKPOINTED if n != "pydantic-ai-dbos-plain-tools"])
def test_a_saved_result_is_not_repeated(adapter):
    needs(adapter)
    r = run_trial(adapter, "after_save")
    assert r.crashed and r.completed, r.error
    assert (r.duplicated, r.lost) == (0, 0)


@pytest.mark.parametrize("adapter", ["restart", "langgraph-exit"])
def test_a_tool_call_id_is_not_enough_when_the_model_reply_was_not_saved(adapter):
    needs(adapter)
    r = run_trial(adapter, "after_call", keys="call_id")
    assert r.crashed and r.completed, r.error
    assert r.duplicated == 2
