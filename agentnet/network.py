"""The network: registration, discovery, hiring, checking and human control."""
import json
import random
import re

from . import reputation as rep
from .checks import check
from .eventlog import EventLog
from .identity import agent_id_for, signature_is_valid

# Every skill and the permission an agent needs before it may do that work.
PERMISSION_FOR = {"analyse": "read_sales", "write": "write_reports"}


class Refused(Exception):
    """The network said no. The message says why."""


class Network:
    def __init__(self, on_event=None):
        self.log = EventLog(on_event)
        self.reputation = rep.Reputation()
        self.agents = {}         # agent_id -> profile, plus what the network knows about it
        self.tasks = {}          # task_id -> everything about that task
        self.rng = random.SystemRandom()  # unpredictable, so workers can't guess the checks
        self.all_stopped = False
        self._jobs_started = 0
        self._used_nonces = set()

    # ---------------------------------------------------------------- joining

    def register(self, message: dict, connection, allowed: list[str], vouched: bool = False) -> None:
        """Add an agent. `allowed` and `vouched` come from the human operator, not the agent."""
        profile = message["body"]
        if message["sender"] != agent_id_for(profile["public_key"]):
            self._refuse(profile["name"], "tried to register with an ID that belongs to another key",
                         "an ID is computed from the key, so it cannot be chosen")
        if not signature_is_valid(message, profile["public_key"]):
            self._refuse(profile["name"], "tried to register a key it does not hold", "bad signature")
        if message["sender"] in self.agents:
            self._refuse(profile["name"], "tried to register twice", "this ID already exists")
        self._refuse_lookalike(profile["name"])

        agent_id = message["sender"]
        self.agents[agent_id] = {**profile, "id": agent_id, "allowed": list(allowed), "vouched": vouched,
                                 "connection": connection, "stopped": False, "quarantined": False}
        self.log.add("info", profile["name"], f"joined. Owner: {profile['owner']}",
                     f"skills: {', '.join(profile['skills']) or 'none'}; allowed to: {', '.join(allowed) or 'nothing'}")
        if vouched:
            self.reputation.add(agent_id, rep.HUMAN_VOUCHED, "vouched for by the human operator")
        elif profile["skills"]:
            self._entry_exam(agent_id)

    def _refuse_lookalike(self, name: str) -> None:
        if not name.isascii():
            self._refuse(name, "tried to register a name with look-alike letters", "names must use plain letters")
        simplified = _simplify(name)
        for agent in self.agents.values():
            if _simplify(agent["name"]) == simplified:
                self._refuse(name, f"tried to register a name that reads like '{agent['name']}'", "the name is taken")

    def _entry_exam(self, agent_id: str) -> None:
        """A small made-up job for each skill. Passing is worth 30 points, once."""
        agent = self.agents[agent_id]
        for skill in agent["skills"]:
            payload = _exam_question(skill, self.rng)
            answer = agent["connection"].do_task({"task_id": "exam", "skill": skill, "payload": payload})
            problems = check(skill, payload, answer["body"].get("result"), True, self.rng)
            if problems:
                agent["quarantined"] = True
                self.log.add("bad", agent["name"], f"failed the '{skill}' entry exam", problems[0])
                return
        self.reputation.add(agent_id, rep.PASSED_EXAM, "passed the entry exam")
        self.log.add("good", agent["name"], f"passed the entry exam and starts at {rep.PASSED_EXAM}")

    # --------------------------------------------------------------- messages

    def handle(self, message: dict):
        """The single door into the network. Nothing happens without a valid signature."""
        self._check_message(message)
        actions = {"discover": self._discover, "hire": self._hire, "review": self._review, "note": self._note}
        if message["action"] not in actions:
            raise Refused(f"unknown action '{message['action']}'")
        return actions[message["action"]](message["sender"], message["body"])

    def _check_message(self, message: dict) -> None:
        sender = self.agents.get(message["sender"])
        if sender is None:
            self._refuse("unknown", "sent a message without being registered", "no such agent")
        if not signature_is_valid(message, sender["public_key"]):
            self._punish_forger(message, sender["name"])
        if message["nonce"] in self._used_nonces:
            self._refuse("unknown", f"re-sent an old message from {sender['name']}",
                         "each message works once. The sender can't be identified, so nobody loses points")
        self._used_nonces.add(message["nonce"])
        self._check_may_act(message["sender"])

    def _punish_forger(self, message: dict, victim_name: str) -> None:
        """The signature is wrong for the claimed sender. See whose key really made it."""
        for agent_id, agent in self.agents.items():
            if signature_is_valid(message, agent["public_key"]):
                self._penalise(agent_id, rep.FORGED_MESSAGE, f"signed a message as {victim_name}")
                self._refuse(agent["name"], f"sent a message pretending to be {victim_name}",
                             f"the signature came from {agent['name']}'s own key")
        self._refuse("unknown", f"sent a message pretending to be {victim_name}", "the signature is not valid")

    def _check_may_act(self, agent_id: str) -> None:
        agent = self.agents[agent_id]
        if self.all_stopped or agent["stopped"]:
            raise Refused(f"{agent['name']} was stopped by a human")
        if agent["quarantined"]:
            raise Refused(f"{agent['name']} is quarantined")

    # -------------------------------------------------------------- discovery

    def _discover(self, seeker: str, body: dict) -> list[dict]:
        """Rank agents for a job: proven trust first, then how well the profile fits (max 10 points)."""
        skill, need = body["skill"], body["need"]
        matches, passed_over = [], []
        for agent_id, agent in self.agents.items():
            if agent_id == seeker or skill not in agent["skills"]:
                continue
            reason = self._why_not_hireable(agent_id, skill)
            if reason:
                passed_over.append(f"{agent['name']}: {reason}")
                continue
            trust = self.reputation.score(agent_id)
            fit = min(10, 2 * len(_words(need) & _words(agent["description"])))
            matches.append({"id": agent_id, "name": agent["name"], "trust": trust, "fit": fit})
        matches.sort(key=lambda match: match["trust"] + match["fit"], reverse=True)

        ranking = [f"{m['name']} (trust {m['trust']:g} + fit {m['fit']})" for m in matches]
        self.log.add("info", self.agents[seeker]["name"], f"searched for an agent that can {skill}: '{need}'",
                     "; ".join(["ranked: " + (", ".join(ranking) or "nobody")] + passed_over))
        return matches

    def _why_not_hireable(self, agent_id: str, skill: str) -> str:
        """An empty string means the agent can be hired for this skill."""
        agent = self.agents[agent_id]
        if skill not in agent["skills"]:
            return f"cannot {skill}"
        if self.all_stopped or agent["stopped"]:
            return "stopped by a human"
        if agent["quarantined"]:
            return "quarantined"
        if PERMISSION_FOR[skill] not in agent["allowed"]:
            return f"not allowed to {PERMISSION_FOR[skill]}"
        return ""

    # ------------------------------------------------------- hiring and checks

    def _hire(self, requester: str, body: dict) -> dict:
        worker, skill = body["worker"], body["skill"]
        if worker == requester or worker not in self.agents:
            raise Refused("there is no such worker to hire")
        reason = self._why_not_hireable(worker, skill)
        if reason:
            raise Refused(f"{self.agents[worker]['name']} can't be hired: {reason}")

        self._jobs_started += 1  # counts halted jobs too, so an ID is never reused
        task_id = f"task_{self._jobs_started}"
        payload = _copy(body["payload"])
        requester_name, worker_name = self.agents[requester]["name"], self.agents[worker]["name"]
        self.log.add("info", requester_name, f"hired {worker_name} to {skill} ({task_id})")

        delivery = self.agents[worker]["connection"].do_task(
            {"task_id": task_id, "skill": skill, "payload": _copy(payload)})
        self._check_message(delivery)  # also refuses the work if a human pressed Stop meanwhile
        if delivery["sender"] != worker or delivery["body"].get("task_id") != task_id:
            raise Refused("the delivery does not belong to this task")

        result = _copy(delivery["body"]["result"])
        everything = self.reputation.score(worker) < rep.TRUSTED
        problems = check(skill, payload, result, everything, self.rng)
        value = 0 if problems else self.reputation.job_value(
            requester, self.agents[requester]["owner"], worker, self.agents[worker]["owner"])
        self.tasks[task_id] = {"id": task_id, "requester": requester, "worker": worker, "skill": skill,
                               "payload": payload, "result": result, "passed": not problems,
                               "value": value, "earned": 0, "reviewed": False}
        how = "everything was checked (new agent)" if everything else "a random sample was checked (trusted agent)"
        if problems:
            self._penalise(worker, rep.FAILED_WORK, f"bad work on {task_id}: {problems[0]}")
        else:
            self._earn(task_id, rep.PASSED_TASK * value, f"passed the check on {task_id}", how)
        return {"task_id": task_id, "passed": not problems, "problems": problems, "result": result}

    def _review(self, reviewer: str, body: dict) -> None:
        """A review only counts from the agent that ordered a finished task, once."""
        task, stars = self.tasks.get(body["task_id"]), body["stars"]
        name = self.agents[reviewer]["name"]
        if task is None or task["requester"] != reviewer or not task["passed"]:
            self._penalise(reviewer, rep.BASELESS_REVIEW, "reviewed work it never ordered")
            self._refuse(name, f"posted a {stars}-star review", "there is no finished task behind it")
        if task["reviewed"] or stars not in (1, 2, 3, 4, 5):
            raise Refused("a task gets one review, from 1 to 5 stars")
        task["reviewed"] = True
        points = BEST_REVIEW_PER_STAR * (stars - 3) * task["value"]
        self._earn(task["id"], points, f"{stars}-star review from {name} on {task['id']}")

    def _note(self, sender: str, body: dict) -> None:
        """Agents explain their own steps here, so people can follow them."""
        self.log.add("info", self.agents[sender]["name"], str(body["what"]), str(body.get("why", "")))

    def _earn(self, task_id: str, points: float, reason: str, why: str = "") -> None:
        task = self.tasks[task_id]
        task["earned"] += points
        self.reputation.add(task["worker"], points, reason)
        self.log.add("good", self.agents[task["worker"]]["name"], f"{reason}: {points:+.1f} trust, now "
                     f"{self.reputation.score(task['worker']):g}", why)

    def _penalise(self, agent_id: str, points: float, reason: str) -> None:
        agent = self.agents[agent_id]
        self.reputation.add(agent_id, points, reason)
        score = self.reputation.score(agent_id)
        if score < rep.MINIMUM_TO_WORK:
            agent["quarantined"] = True
        self.log.add("bad", agent["name"], f"lost trust: {points:+.1f}, now {score:g}"
                     + (", quarantined" if agent["quarantined"] else ""), reason)

    # ---------------------------------------------------------- human control

    def stop(self, agent_id: str) -> None:
        self.agents[agent_id]["stopped"] = True
        self.log.add("human", "Human", f"stopped {self.agents[agent_id]['name']}")

    def resume(self, agent_id: str) -> None:
        self.agents[agent_id]["stopped"] = False
        self.log.add("human", "Human", f"resumed {self.agents[agent_id]['name']}")

    def stop_everything(self, stopped: bool = True) -> None:
        self.all_stopped = stopped
        self.log.add("human", "Human", "stopped every agent" if stopped else "let agents work again")

    def dispute(self, task_id: str) -> list[str]:
        """A person doubts a task. Check all of it again and take back what it earned if it is bad."""
        task = self.tasks[task_id]
        self.log.add("human", "Human", f"asked for a full re-check of {task_id}")
        problems = check(task["skill"], task["payload"], task["result"], True, self.rng)
        if problems and task["passed"]:
            task["passed"] = False
            self._penalise(task["worker"], rep.FAILED_WORK - task["earned"],
                           f"{task_id} was bad after all: {problems[0]}. Its earnings were taken back")
        elif not problems:
            self.log.add("good", "Network", f"{task_id} holds up", "every part was recomputed")
        return problems

    def _refuse(self, who: str, what: str, why: str):
        self.log.add("bad", who, f"{what}. REFUSED", why)
        raise Refused(why)


BEST_REVIEW_PER_STAR = rep.BEST_REVIEW / 2  # 5 stars is two steps above a neutral 3


def _copy(data):
    """What a real wire would do: agents never share the same object in memory."""
    return json.loads(json.dumps(data))


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{4,}", text.lower()))


def _simplify(name: str) -> str:
    """'Ana Analyst', 'ana-analyst' and 'Ana Ana1yst' all look the same to a person."""
    letters = name.lower().translate(str.maketrans("0135", "oles"))
    return re.sub(r"[^a-z]", "", letters.replace("i", "l"))


def _exam_question(skill: str, rng) -> dict:
    rows = [{"region": region, "product": product, "amount": rng.randint(100, 9999)}
            for region in ("North", "South", "East") for product in ("Pens", "Books")]
    if skill == "analyse":
        return {"rows": rows}
    by_region = {name: sum(r["amount"] for r in rows if r["region"] == name) for name in ("North", "South", "East")}
    by_product = {name: sum(r["amount"] for r in rows if r["product"] == name) for name in ("Pens", "Books")}
    return {"facts": {"row_count": len(rows), "total": sum(by_region.values()),
                      "by_region": by_region, "by_product": by_product}}
