"""Run one scenario in the terminal:  python run.py teamwork   (or: python run.py all)"""
import sys

from agentnet.scenarios import SCENARIOS, Cast

COLOURS = {"info": "\033[0m", "good": "\033[32m", "bad": "\033[31m", "human": "\033[35m"}
RESET = "\033[0m"


def print_event(entry: dict) -> None:
    colour = COLOURS[entry["kind"]] if sys.stdout.isatty() else ""
    print(f"{colour}{entry['number']:>3}. {entry['who']}: {entry['what']}{RESET if colour else ''}")
    if entry["why"]:
        print(f"       why: {entry['why']}")


def run(name: str) -> None:
    scenario = SCENARIOS[name]
    print(f"\n=== {name}: {scenario.__doc__}\n")
    cast = Cast(print_event)
    outcome = scenario(cast)
    print("\n--- Result")
    for title, text in outcome.items():
        print(f"{title}:\n    " + text.replace("\n", "\n    "))
    print(f"Log intact: {'yes' if cast.network.log.is_intact() else 'NO'}")


if __name__ == "__main__":
    choice = sys.argv[1] if len(sys.argv) == 2 else ""
    if choice != "all" and choice not in SCENARIOS:
        sys.exit(f"Usage: python run.py [{' | '.join(SCENARIOS)} | all]")
    for scenario_name in SCENARIOS if choice == "all" else [choice]:
        run(scenario_name)
