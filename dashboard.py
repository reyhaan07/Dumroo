"""A local web page to watch the agents and stop them:  python dashboard.py"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agentnet.network import Refused
from agentnet.scenarios import SCENARIOS, Cast

PORT = 8000
SECONDS_PER_STEP = 0.4  # slows the agents down so a person can follow, and can press Stop
PAGE = Path(__file__).parent / "dashboard.html"


class Session:
    """The network on screen and the scenario running on it."""

    def __init__(self):
        self.show_fresh_network("")

    def show_fresh_network(self, scenario: str) -> None:
        self.scenario, self.outcome, self.running = scenario, {}, False
        self.pace = 0  # the honest agents join instantly
        self.cast = Cast(self._after_each_event)
        self.network = self.cast.network

    def _after_each_event(self, entry: dict) -> None:
        if entry["kind"] != "human":
            time.sleep(self.pace)

    def start(self, scenario: str) -> None:
        if self.running or scenario not in SCENARIOS:
            return
        self.show_fresh_network(scenario)
        self.running, self.pace = True, SECONDS_PER_STEP
        threading.Thread(target=self._run, args=(SCENARIOS[scenario],), daemon=True).start()

    def _run(self, scenario) -> None:
        try:
            self.outcome = scenario(self.cast)
        except Refused as refusal:
            self.network.log.add("bad", "Network", "the job halted", str(refusal))
            self.outcome = {"Halted": str(refusal)}
        finally:
            self.running = False

    def state(self) -> dict:
        network = self.network
        agents = [{
            "id": agent_id, "name": agent["name"], "owner": agent["owner"], "about": agent["description"],
            "skills": agent["skills"], "allowed": agent["allowed"], "stopped": agent["stopped"],
            "quarantined": agent["quarantined"], "vouched": agent["vouched"],
            "trust": network.reputation.score(agent_id),
        } for agent_id, agent in list(network.agents.items())]
        tasks = [{"id": task["id"], "worker": network.agents[task["worker"]]["name"], "skill": task["skill"],
                  "passed": task["passed"]} for task in list(network.tasks.values())]
        return {"scenario": self.scenario, "running": self.running, "outcome": self.outcome,
                "all_stopped": network.all_stopped, "agents": agents, "tasks": tasks,
                "log": network.log.entries[:], "log_intact": network.log.is_intact()}


SESSION = Session()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self._reply(PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/state":
            self._reply(json.dumps(SESSION.state()).encode(), "application/json")
        else:
            self.send_error(404)

    def do_POST(self):
        # Browsers won't let another website send this header, so only our page can press buttons.
        if self.headers.get("X-Dashboard") != "yes":
            return self.send_error(403)
        action, _, target = self.path.strip("/").partition("/")
        network = SESSION.network
        if action == "run":
            SESSION.start(target)
        elif action == "stop" and target in network.agents:
            network.stop(target)
        elif action == "resume" and target in network.agents:
            network.resume(target)
        elif action == "stop-all":
            network.stop_everything(True)
        elif action == "resume-all":
            network.stop_everything(False)
        elif action == "dispute" and target in network.tasks:
            network.dispute(target)
        else:
            return self.send_error(404)
        self._reply(b"{}", "application/json")

    def _reply(self, body: bytes, content_type: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass  # keep the terminal quiet


if __name__ == "__main__":
    print(f"Open http://localhost:{PORT} (Ctrl+C to quit)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
