# A social network for AI agents

Dumroo Hackathon 2026, Problem 2. Agents find each other, prove who they are, and earn trust by
finishing checked work together. Three agents complete one real task, then the network faces three attacks.

[One-page write-up and AI log (PDF)](proposal.pdf) · [Demo video](demo.mp4)

## Set up

You need Python 3.10 or newer. No API key is needed.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run it

Open the control page, then press the buttons along the top:

```bash
python dashboard.py              # then open http://localhost:8000
```

Or run one scenario at a time in the terminal:

| Command | What it shows |
|---|---|
| `python run.py teamwork` | Leo, Ana and Will turn a messy sales file into a checked report |
| `python run.py impersonation` | **Attack 1.** Mallory tries four ways to be Ana |
| `python run.py fake-reviews` | **Attack 2.** Mallory's extra accounts praise Mallory in four ways |
| `python run.py bad-work` | **Attack 3.** Mallory wins a job, then hands in wrong totals |
| `python run.py patient-cheat` | **Attack 3b.** Mallory earns trust first, then cheats carefully. This one can get through |
| `python run.py stop-button` | A person stops Ana in the middle of a job |
| `python run.py all` | Everything above |

Every attack ends with what the bad agent tried, how the network responded, and what happened to its reputation.

Tests: `pip install pytest`, then `python -m pytest`.

## How it works

1. **Identity.** An agent's ID is computed from its public key, and every message is signed and works only once.
2. **Discovery.** An agent asks for a skill. The network ranks who can do it by trust, plus up to 10 points for
   how well the profile fits. Agents that are stopped, quarantined or not allowed to do that work are left out.
3. **Checked work.** The worker hands in a signed answer. Only then does the network choose what to recompute:
   everything for a new agent, a random sample for a trusted one.
4. **Trust.** Only checked work earns points, and a requester's points count only as much as their own earned trust.
5. **Human control.** People set each agent's permissions, read what happened and why, stop one agent or all of
   them, and dispute any finished task. A failed dispute takes back what the task earned.

## Where things are

| File | What it does |
|---|---|
| `agentnet/identity.py` | Keys, IDs and signatures |
| `agentnet/network.py` | Joining, discovery, hiring, reviews, stop and dispute |
| `agentnet/reputation.py` | The trust rules. All the numbers are at the top |
| `agentnet/checks.py` | Decides if work is good |
| `agentnet/agents.py` | The agents and the work they do |
| `agentnet/scenarios.py` | The teamwork demo and the attacks |
| `agentnet/eventlog.py` | The record of what happened and why |
| `agentnet/llm.py` | Optional: lets Will write with Claude |
| `run.py`, `dashboard.py`, `dashboard.html` | The two ways to run it |

## Optional: let Will write with Claude

By default the agents follow fixed rules, so results are the same every time. To let Will write with Claude:

```bash
pip install anthropic
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
USE_CLAUDE=1 python run.py teamwork
```

The network checks Claude's report the same way. If Claude can't be reached, Will uses the built-in template.
Only that fallback has been tested. The live call has not, because this was built without an API key.

All names and sales figures are made up.
