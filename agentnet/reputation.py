"""How agents gain and lose reputation (0 to 100).

The rules that make it hard to cheat:
  1. Only checked work earns points. A review needs a finished task behind it.
  2. Trust flows outward from agents a human vouched for. A requester with no
     earned trust has weight 0, so any number of fake accounts adds up to 0.
  3. Repeat business between the same two parties is worth half as much each time.
  4. One failure costs far more than one success can earn.
"""

HUMAN_VOUCHED = 80      # given only by the human operator
PASSED_EXAM = 30        # where every other worker starts
PASSED_TASK = 7         # multiplied by the requester's weight
BEST_REVIEW = 3         # a 5-star review; 1 star is -3. Also weighted
FAILED_WORK = -40
FORGED_MESSAGE = -40
BASELESS_REVIEW = -10

MINIMUM_TO_WORK = 20    # a penalty that takes an agent below this quarantines it
TRUSTED = 40            # below this, every part of the work is checked


class Reputation:
    def __init__(self):
        self._history = {}   # agent_id -> list of (points, reason)
        self._past_jobs = {}  # (requester's owner, worker) -> number of paid jobs

    def score(self, agent_id: str) -> float:
        total = 0
        for points, _reason in self._history.get(agent_id, []):
            total = max(0, min(100, total + points))
        return round(total, 1)

    def history(self, agent_id: str) -> list:
        return list(self._history.get(agent_id, []))

    def add(self, agent_id: str, points: float, reason: str) -> None:
        self._history.setdefault(agent_id, []).append((points, reason))

    def weight(self, agent_id: str) -> float:
        """How much this agent's word counts: 0 at the exam score, 1 at 100."""
        return max(0, (self.score(agent_id) - PASSED_EXAM) / (100 - PASSED_EXAM))

    def job_value(self, requester: str, requester_owner: str, worker: str, worker_owner: str) -> float:
        """The multiplier for everything the worker earns from this one job."""
        if requester_owner == worker_owner:
            return 0
        pair = (requester_owner, worker)
        earlier_jobs = self._past_jobs.get(pair, 0)
        self._past_jobs[pair] = earlier_jobs + 1
        return self.weight(requester) * 0.5 ** earlier_jobs
