"""The agents. Each one has its own key and talks to the network only in signed messages."""
import csv
import io
import re

from .identity import Identity
from .llm import write_with_claude
from .network import Refused


class Agent:
    def __init__(self, name: str, owner: str, description: str, skills: dict | None = None):
        self.name = name
        self.owner = owner
        self.description = description
        self.skills = skills or {}  # skill name -> function that does the work
        self.identity = Identity()
        self.network = None

    @property
    def id(self) -> str:
        return self.identity.agent_id

    def join(self, network, allowed: list[str], vouched: bool = False) -> "Agent":
        self.network = network
        profile = {"name": self.name, "owner": self.owner, "description": self.description,
                   "skills": list(self.skills), "public_key": self.identity.public_key}
        network.register(self.identity.signed_message("register", profile), self, allowed, vouched)
        return self

    def send(self, action: str, **body):
        return self.network.handle(self.identity.signed_message(action, body))

    def do_task(self, task: dict) -> dict:
        """Called by the network when this agent is hired. Returns a signed delivery."""
        result = self.skills[task["skill"]](task["payload"])
        return self.identity.signed_message("deliver", {"task_id": task["task_id"], "result": result})


class LeadAgent(Agent):
    """Takes a goal from a person, does the part it can, and finds partners for the rest."""

    def run_job(self, raw_csv: str) -> str:
        rows, dropped = clean_sales(raw_csv)
        self.send("note", what=f"cleaned the file: kept {len(rows)} rows, dropped {len(dropped)}",
                  why="; ".join(dropped))
        facts = self.get_done("analyse", "total sales figures by region and product", {"rows": rows})
        report = self.get_done("write", "short plain sales report for a manager", {"facts": facts})
        self.send("note", what="finished the job and handed the report to the human")
        return report["text"]

    def get_done(self, skill: str, need: str, payload: dict) -> dict:
        """Hire the best match. If its work fails the check, search again and hire the next."""
        while True:
            matches = self.send("discover", skill=skill, need=need)
            if not matches:
                raise Refused(f"no trustworthy agent can {skill} right now")
            outcome = self.send("hire", worker=matches[0]["id"], skill=skill, payload=payload)
            if outcome["passed"]:
                self.send("review", task_id=outcome["task_id"], stars=5)
                return outcome["result"]
            self.send("note", what=f"rejected the work from {matches[0]['name']} and is searching again",
                      why=outcome["problems"][0])


# ------------------------------------------------------------- the actual work

def clean_sales(raw_csv: str) -> tuple[list[dict], list[str]]:
    """Fix spacing, capitals and currency signs. Drop duplicates and rows with no usable amount."""
    rows, dropped, seen = [], [], set()
    for line in csv.DictReader(io.StringIO(raw_csv)):
        order = line["order_id"].strip()
        amount = re.sub(r"[₹,\s]|Rs\.?", "", line["amount"])
        if order in seen:
            dropped.append(f"{order} is a duplicate")
        elif not amount.isdecimal():
            dropped.append(f"{order} has no usable amount ('{line['amount'].strip()}')")
        else:
            seen.add(order)
            rows.append({"order_id": order, "region": line["region"].strip().title(),
                         "product": line["product"].strip().title(), "amount": int(amount)})
    return rows, dropped


def analyse_sales(payload: dict) -> dict:
    rows = payload["rows"]
    totals = {"region": {}, "product": {}}
    for row in rows:
        for field, group in totals.items():
            group[row[field]] = group.get(row[field], 0) + row["amount"]
    return {"row_count": len(rows), "total": sum(row["amount"] for row in rows),
            "by_region": totals["region"], "by_product": totals["product"]}


def write_report(payload: dict) -> dict:
    """Use Claude if it is set up, otherwise a template. The network checks both the same way."""
    facts = payload["facts"]
    return {"text": write_with_claude(facts) or _report_from_template(facts)}


def _report_from_template(facts: dict) -> str:
    def ranked(group):
        return sorted(group.items(), key=lambda item: item[1], reverse=True)

    regions, products = ranked(facts["by_region"]), ranked(facts["by_product"])
    lines = [f"Sales came to Rs {facts['total']:,} across {facts['row_count']} orders.",
             f"{regions[0][0]} was the strongest region at Rs {regions[0][1]:,}, "
             f"and {regions[-1][0]} was the weakest at Rs {regions[-1][1]:,}.",
             f"{products[0][0]} was the best-selling product at Rs {products[0][1]:,}."]
    return "\n".join(lines)
