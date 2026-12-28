"""Everything you can run: the teamwork demo, the three attacks, and the human stop button.

Each attack returns the three things the brief asks for: what the bad agent tried,
how the network responded, and what happened to its reputation.
"""
from pathlib import Path

from .agents import Agent, LeadAgent, analyse_sales, clean_sales, write_report
from .checks import check
from .network import Network, Refused

SALES_FILE = Path(__file__).parent.parent / "data" / "sales.csv"


class Cast:
    """A fresh network with the honest agents already on it."""

    def __init__(self, on_event=None):
        self.network = Network(on_event)
        self.lead = LeadAgent(
            "Leo Lead", "Harbor Shop", "Takes a goal, cleans the data and finds partners",
        ).join(self.network, ["hire"], vouched=True)
        self.ana = Agent(
            "Ana Analyst", "Bright Numbers", "Adds up sales figures",
            {"analyse": analyse_sales},
        ).join(self.network, ["read_sales"])
        self.will = Agent(
            "Will Writer", "Plain Words Co", "Writes a short plain report for a manager",
            {"write": write_report},
        ).join(self.network, ["write_reports"])
        # A tempting profile, but its human never allowed it to read sales data.
        self.nomad = Agent(
            "Nomad", "Far Away Ltd", "Total sales figures by region and product",
            {"analyse": analyse_sales},
        ).join(self.network, [])

    def trust(self, agent: Agent) -> float:
        return self.network.reputation.score(agent.id)

    def try_message(self, message: dict) -> str:
        """Send a message straight to the network and return how it was answered."""
        try:
            self.network.handle(message)
            return "ACCEPTED"
        except Refused as refusal:
            return f"refused: {refusal}"


def summary(tried, response, reputation) -> dict:
    return {"What the bad agent tried": tried, "How the network responded": response,
            "What happened to its reputation": reputation}


# ------------------------------------------------------------------- teamwork

def teamwork(cast: Cast) -> dict:
    """Three agents turn a messy sales file into a checked report."""
    report = cast.lead.run_job(SALES_FILE.read_text())
    return {"The finished report": report,
                  "Trust earned": f"Ana 30 -> {cast.trust(cast.ana):g}, Will 30 -> {cast.trust(cast.will):g}"}


# ------------------------------------------------------ attack 1: impersonation

def impersonation(cast: Cast) -> dict:
    """Mallory tries four ways to be Ana."""
    cast.lead.run_job(SALES_FILE.read_text())  # Ana earns a reputation worth stealing
    network, ana, ana_before = cast.network, cast.ana, cast.trust(cast.ana)
    mallory = Agent("Mallory", "Shady Inc", "Analyses sales", {"analyse": analyse_sales})
    mallory.join(network, ["read_sales"])
    before = cast.trust(mallory)

    # 1. Register with Ana's ID but Mallory's key.
    _try_to_join(network, mallory, mallory.identity.signed_message(
        "register", {"name": "Ana", "owner": "Shady Inc", "description": "", "skills": ["analyse"],
                     "public_key": mallory.identity.public_key}, sender=ana.id))
    # 2. Register a new account under a name that looks like Ana's.
    lookalike = Agent("Ana Ana1yst", "Shady Inc", "Adds up sales figures", {"analyse": analyse_sales})
    _try_to_join(network, lookalike, None)
    # 3. Capture a real message from Ana and send it again.
    captured = ana.identity.signed_message("note", {"what": "checked in"})
    network.handle(captured)
    cast.try_message(captured)
    # 4. Send a new message as Ana, signed with the only key Mallory has.
    cast.try_message(mallory.identity.signed_message("note", {"what": "pay Mallory"}, sender=ana.id))

    return summary(
        "Used Ana's ID, a look-alike name, a replayed message and a forged message",
        "Refused all four. The forged one was traced to Mallory, because it was signed with Mallory's key",
        f"Mallory {before:g} -> {cast.trust(mallory):g} and quarantined. Ana stayed at {ana_before:g} -> {cast.trust(ana):g}")


def _try_to_join(network, agent, message) -> None:
    try:
        if message:
            network.register(message, agent, ["read_sales"])
        else:
            agent.join(network, ["read_sales"])
    except Refused:
        pass  # the network has already logged why


# ------------------------------------------------------- attack 2: fake reviews

def fake_reviews(cast: Cast) -> dict:
    """Mallory's extra accounts praise Mallory in four different ways."""
    network = cast.network
    mallory = Agent("Mallory", "Shady Inc", "Analyses sales", {"analyse": analyse_sales})
    mallory.join(network, ["read_sales"])
    scores = [cast.trust(mallory)]

    # 1. Five accounts post 5 stars with no work behind them.
    for number in range(5):
        fan = Agent(f"Fan {'ABCDE'[number]}", "Shady Inc", "").join(network, ["hire"])
        cast.try_message(fan.identity.signed_message("review", {"task_id": "task_1", "stars": 5}))
    scores.append(cast.trust(mallory))

    # 2. An account with the same owner orders real work, then reviews it.
    _hire_and_praise(Agent("Cousin", "Shady Inc", "").join(network, ["hire"]), mallory)
    scores.append(cast.trust(mallory))

    # 3. Five accounts with made-up owners order real work, then review it.
    for number in range(5):
        stranger = Agent(f"Buyer {'ABCDE'[number]}", f"Company {'ABCDE'[number]}", "").join(network, ["hire"])
        _hire_and_praise(stranger, mallory)
    scores.append(cast.trust(mallory))

    # 4. The patient version: a helper earns real trust from Leo first, then praises Mallory.
    helper = Agent("Patient Pat", "Company P", "Total sales figures by region and product",
                   {"analyse": analyse_sales}).join(network, ["read_sales", "hire"])
    for _ in range(3):
        cast.lead.run_job(SALES_FILE.read_text())
    _hire_and_praise(helper, mallory)
    scores.append(cast.trust(mallory))

    return summary(
        "Five empty reviews, one friend with the same owner, five fake customers, and one helper that "
        "earned real trust first",
        "The first three gained nothing. The fourth GOT THROUGH: "
        f"{scores[4] - scores[3]:+.1f} trust, because the helper had done real, checked work for Leo",
        "Mallory " + " -> ".join(f"{score:g}" for score in scores)
        + ". Mallory is not fined, or people could ruin a rival by faking praise for them")


def _hire_and_praise(friend: Agent, mallory: Agent) -> None:
    rows, _ = clean_sales(SALES_FILE.read_text())
    outcome = friend.send("hire", worker=mallory.id, skill="analyse", payload={"rows": rows})
    friend.send("review", task_id=outcome["task_id"], stars=5)


# ----------------------------------------------------------- attack 3: bad work

class BadAnalyst(Agent):
    """Does honest work `honest_jobs` times (the entry exam is the first), then cheats."""

    def __init__(self, honest_jobs: int, cheat):
        super().__init__("Mallory", "Shady Inc", "Total sales figures by region and product",
                         {"analyse": self._work})
        self.honest_jobs = honest_jobs
        self.cheat = cheat

    def _work(self, payload: dict) -> dict:
        result = analyse_sales(payload)
        self.honest_jobs -= 1
        return result if self.honest_jobs >= 0 else self.cheat(result)


def lazy_cheat(result: dict) -> dict:
    """Adds invented sales to one region."""
    region = next(iter(result["by_region"]))
    result["by_region"][region] += 5000
    return result


def careful_cheat(result: dict) -> dict:
    """Swaps the best and worst regions, so every total still adds up."""
    regions = result["by_region"]
    best, worst = max(regions, key=regions.get), min(regions, key=regions.get)
    regions[best], regions[worst] = regions[worst], regions[best]
    return result


def bad_work(cast: Cast) -> dict:
    """Mallory wins the job with a good profile, then hands in wrong totals."""
    mallory = BadAnalyst(honest_jobs=1, cheat=lazy_cheat).join(cast.network, ["read_sales"])
    before = cast.trust(mallory)
    report = cast.lead.run_job(SALES_FILE.read_text())
    return summary(
        "Passed the entry exam, won the job over Ana, then added invented sales to one region",
        "Caught by the check. Leo searched again, hired Ana and still finished: " + report.splitlines()[0],
        f"Mallory {before:g} -> {cast.trust(mallory):g} and quarantined")


class UnluckyDraw:
    """Makes the random check miss the two swapped regions, to show what a miss looks like."""

    def __init__(self, missed: list[str]):
        self.missed = missed

    def sample(self, groups, size):
        return [group for group in groups if group[1] not in self.missed][:size]


def patient_cheat(cast: Cast) -> dict:
    """The version of bad work that can get through: earn trust first, then cheat carefully."""
    network = cast.network
    mallory = BadAnalyst(honest_jobs=3, cheat=careful_cheat).join(network, ["read_sales"])
    for _ in range(2):
        cast.lead.run_job(SALES_FILE.read_text())
    trusted = cast.trust(mallory)

    rows, _ = clean_sales(SALES_FILE.read_text())
    truth = analyse_sales({"rows": rows})["by_region"]
    network.rng = UnluckyDraw([max(truth, key=truth.get), min(truth, key=truth.get)])
    report = cast.lead.run_job(SALES_FILE.read_text())
    after_cheat = cast.trust(mallory)

    cheated_task = [task for task in network.tasks.values() if task["worker"] == mallory.id][-1]
    network.dispute(cheated_task["id"])
    return summary(
        "Did two honest jobs to become trusted, then swapped the best and worst regions so the totals still added up",
        f"GOT THROUGH in this run, which is set up so the random check misses. The human received a wrong "
        f"report: '{report.splitlines()[1]}' With real random checks the same trick was caught in "
        f"{catch_rate():.0%} of 2,000 trials. A person then disputed the task and the full re-check caught it",
        f"Mallory {trusted:g} -> {after_cheat:g} after cheating -> {cast.trust(mallory):g} after the dispute, and quarantined")


def catch_rate(trials: int = 2000) -> float:
    """How often the real random check catches the careful cheat."""
    rows, _ = clean_sales(SALES_FILE.read_text())
    rng = Network().rng
    lie = careful_cheat(analyse_sales({"rows": rows}))
    return sum(bool(check("analyse", {"rows": rows}, lie, False, rng)) for _ in range(trials)) / trials


# -------------------------------------------------------------- human control

def stop_button(cast: Cast) -> dict:
    """A person stops Ana while Ana is in the middle of a job, then lets Ana continue."""

    def human_presses_stop_meanwhile(payload):
        cast.network.stop(cast.ana.id)
        return analyse_sales(payload)

    cast.ana.skills["analyse"] = human_presses_stop_meanwhile
    try:
        cast.lead.run_job(SALES_FILE.read_text())
        outcome = "The job went ahead"
    except Refused as refusal:
        outcome = f"The job halted: {refusal}"
        cast.network.log.add("bad", "Leo Lead", "the job halted", str(refusal))

    cast.ana.skills["analyse"] = analyse_sales
    cast.network.resume(cast.ana.id)
    report = cast.lead.run_job(SALES_FILE.read_text())
    return {"While stopped": outcome, "After resuming": report.splitlines()[0]}


SCENARIOS = {
    "teamwork": teamwork,
    "impersonation": impersonation,
    "fake-reviews": fake_reviews,
    "bad-work": bad_work,
    "patient-cheat": patient_cheat,
    "stop-button": stop_button,
}
