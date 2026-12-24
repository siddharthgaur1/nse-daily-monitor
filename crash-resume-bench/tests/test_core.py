import json

import pytest

from crashbench import report
from crashbench.adapters import NAMES, load
from crashbench.agent import ACTIONS, Session
from crashbench.crash import CrashPlan
from crashbench.trial import count
from crashbench.world import World


@pytest.fixture
def world(tmp_path):
    return World(tmp_path / "world.sqlite")


def trial(**over):
    base = dict(
        adapter="restart", point="after_call", keys="none", delay_ms=0.0, crashed=True,
        completed=True, duplicated=0, lost=0, model_calls=4, error="",
    )  # fmt: skip
    return base | over


def test_world_repeats_without_a_key_and_dedupes_with_one(world):
    world.perform("charge_card", None)
    world.perform("charge_card", None)
    assert world.effects()["charge_card"] == 2
    first = world.perform("send_email", "k1")
    assert world.perform("send_email", "k1") == first
    assert world.effects()["send_email"] == 1


def test_count_separates_duplicates_from_losses():
    assert count({"send_email": 1, "charge_card": 3, "book_ticket": 1}, True) == (2, 0)
    assert count({"send_email": 1}, True) == (0, 2)


def test_missing_actions_are_not_lost_if_the_run_never_claimed_success():
    assert count({"send_email": 1}, False) == (0, 0)


def test_model_script_is_fixed_but_call_ids_are_fresh(world):
    s = Session("r", world, CrashPlan())
    a, b = s.model(0), s.model(0)
    assert a[0] == b[0] == ACTIONS[0]
    assert a[1] != b[1]
    assert s.model(len(ACTIONS)) is None


def test_key_modes(world):
    keys = [
        Session("r", world, CrashPlan(), m).key("charge_card", "call_1")
        for m in ("none", "call_id", "business")
    ]
    assert keys == [None, "call_1", "r:charge_card"]


def test_bad_names_are_rejected(world):
    with pytest.raises(ValueError):
        CrashPlan("nowhere")
    with pytest.raises(ValueError):
        Session("r", world, CrashPlan(), "magic")
    with pytest.raises(ValueError):
        load("nothing")


def test_report_cell():
    assert report.cell([]) == "-"
    assert report.cell([trial(crashed=False)]) == "n/a"
    assert report.cell([trial(), trial(duplicated=2)]) == "1/2 (up to 2 actions)"
    assert report.cell([trial(completed=False)]) == "0/1, 1 did not finish"
    assert report.cell([trial(lost=1)]) == "0/1, 1 lost"


def test_adapter_names_all_resolve_to_modules():
    from importlib.util import find_spec

    from crashbench.adapters import _ADAPTERS

    assert set(NAMES) == set(_ADAPTERS)
    for module, _ in _ADAPTERS.values():
        assert find_spec(f"crashbench.adapters.{module}")


def test_readme_tables_match_the_saved_results():
    from pathlib import Path

    root = Path(__file__).parent.parent
    readme = (root / "README.md").read_text()
    main = json.loads((root / "results/main.json").read_text())["trials"]
    delay = json.loads((root / "results/delay.json").read_text())["trials"]
    slow = json.loads((root / "results/delay-slow-store.json").read_text())["trials"]
    tables = (
        report.main_table(main),
        report.keys_table(main),
        report.delay_table(delay),
        report.delay_table(slow),
    )
    for table in tables:
        assert table in readme
