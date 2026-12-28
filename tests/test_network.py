"""Run with:  python -m pytest"""
import pytest

from agentnet import reputation as rep
from agentnet.agents import Agent, analyse_sales, clean_sales
from agentnet.checks import check
from agentnet.network import Refused
from agentnet.scenarios import SALES_FILE, SCENARIOS, BadAnalyst, Cast, careful_cheat, catch_rate, lazy_cheat


@pytest.fixture
def cast():
    return Cast()


def run_job(cast):
    return cast.lead.run_job(SALES_FILE.read_text())


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_scenario_finishes_with_an_intact_log(name, cast):
    assert SCENARIOS[name](cast)
    assert cast.network.log.is_intact()


def test_three_agents_finish_the_job_with_correct_figures(cast):
    report = run_job(cast)
    assert "23,865" in report and "North was the strongest" in report
    assert {task["worker"] for task in cast.network.tasks.values()} == {cast.ana.id, cast.will.id}


def test_cleaning_drops_duplicates_and_bad_amounts():
    rows, dropped = clean_sales(SALES_FILE.read_text())
    assert (len(rows), len(dropped)) == (18, 4)


def test_an_agent_without_permission_is_never_found_or_hired(cast):
    matches = cast.lead.send("discover", skill="analyse", need="total sales figures by region and product")
    assert cast.nomad.id not in [match["id"] for match in matches]
    with pytest.raises(Refused, match="not allowed"):
        cast.lead.send("hire", worker=cast.nomad.id, skill="analyse", payload={"rows": []})


def test_changing_a_signed_message_breaks_it(cast):
    message = cast.ana.identity.signed_message("note", {"what": "hello"})
    message["body"]["what"] = "goodbye"
    with pytest.raises(Refused, match="signature"):
        cast.network.handle(message)


def test_forger_is_punished_and_victim_is_not(cast):
    before = cast.trust(cast.ana)
    with pytest.raises(Refused):
        cast.network.handle(cast.nomad.identity.signed_message("note", {"what": "x"}, sender=cast.ana.id))
    assert cast.trust(cast.nomad) == 0
    assert cast.trust(cast.ana) == before


def test_any_number_of_fake_accounts_adds_nothing(cast):
    rows, _ = clean_sales(SALES_FILE.read_text())
    for number in range(50):
        fake = Agent("Fake" + "x" * number, f"Owner {number}", "").join(cast.network, ["hire"])
        outcome = fake.send("hire", worker=cast.ana.id, skill="analyse", payload={"rows": rows})
        fake.send("review", task_id=outcome["task_id"], stars=5)
    assert cast.trust(cast.ana) == rep.PASSED_EXAM


def test_one_customer_cannot_raise_an_agent_forever(cast):
    for _ in range(30):
        run_job(cast)
    assert cast.trust(cast.ana) < 45


def test_bad_work_is_replaced_by_good_work(cast):
    mallory = BadAnalyst(1, lazy_cheat).join(cast.network, ["read_sales"])
    assert "23,865" in run_job(cast)
    assert cast.trust(mallory) == 0


def test_careful_cheat_is_always_caught_on_a_new_agent_and_mostly_on_a_trusted_one():
    rows, _ = clean_sales(SALES_FILE.read_text())
    lie = careful_cheat(analyse_sales({"rows": rows}))
    assert check("analyse", {"rows": rows}, lie, True, None)
    assert 0.65 < catch_rate() < 0.79  # the exact chance is 1 - C(7,4)/C(9,4) = 72%


@pytest.mark.parametrize("rubbish", [None, {}, {"row_count": "x"}, [1, 2]])
def test_rubbish_results_fail_the_check_without_crashing(rubbish):
    rows, _ = clean_sales(SALES_FILE.read_text())
    assert check("analyse", {"rows": rows}, rubbish, True, None)


def test_report_with_an_invented_number_fails():
    rows, _ = clean_sales(SALES_FILE.read_text())
    facts = analyse_sales({"rows": rows})
    assert check("write", {"facts": facts}, {"text": "Total 23,865. North is best. Sales grew 40%."}, True, None)


def test_stop_button_blocks_everyone(cast):
    cast.network.stop_everything()
    with pytest.raises(Refused, match="stopped"):
        run_job(cast)


def test_editing_the_log_is_noticed(cast):
    cast.network.log.entries[2]["what"] = "nothing to see here"
    assert not cast.network.log.is_intact()
