"""A synthetic Claude directory of four weeks' work, for the README's screenshots.

`uv run python -m tests.demo DIR` writes the Claude directory DIR. Each weekday is one
five-hour cycle, heavier week by week, so that the hits end the heaviest day and week and no
estimated share passes 100%; main threads write their cache for an hour and never pause for
five minutes, which one lifetime would make cheaper.
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tests.claude import assistant, refusal, write

# Each project, with the titles of its sessions.
PROJECTS = (
    ("shop", ("Add a basket to the shop", "Fix the checkout's rounding")),
    ("api", ("Retry failed payments", "Page the search results")),
    ("infra", ("Move the queue to its own subnet", "Pin the provider versions")),
)
MODELS = ("claude-opus-5-5", "claude-opus-5-5", "claude-sonnet-5-5")
# Each agent type, its model, and every how many days a day's first session starts one.
AGENTS = (("Explore", "claude-haiku-5-5", 1), ("general-purpose", "claude-opus-5-5", 2))
FIRST = datetime(2026, 10, 26, 9, tzinfo=UTC)
# The hits, by day after FIRST: a Wednesday's five-hour one, at the end of its cycle, and a
# Friday's weekly one, reset on the Sunday at 08:00.
HEAVIEST = 23
HITS = {HEAVIEST: ("five_hour", "2026-11-18T14:00"), 25: ("seven_day", "2026-11-22T08:00")}


def write_demo(claude: Path) -> None:
    """Write four weeks of weekdays, the sessions of a day 75 minutes apart from 09:00."""
    for week in range(4):
        for day in range(7 * week, 7 * week + 5):
            length = 50 if day == HEAVIEST else 20 + 5 * week
            for number in range(1 + week):
                begin = FIRST + timedelta(days=day, minutes=75 * number)
                session = f"demo-{day:02d}-{number}"
                project, titles = PROJECTS[(day + number) % 3]
                cwd, folder = f"/home/dev/src/{project}", f"-home-dev-src-{project}"
                records = [
                    {"type": "custom-title", "customTitle": titles[day % 2], "sessionId": session}
                ]
                records += [
                    assistant(
                        f"msg-{session}-{n}",
                        session=session,
                        at=f"{begin + timedelta(minutes=n):%Y-%m-%dT%H:%M}",
                        model=MODELS[(day + 2 * number) % 3],
                        cwd=cwd,
                        read=2_000 * n,
                        write_1h=2_000,
                        output=300 + n * 37 % 500,
                    )
                    for n in range(length)
                ]
                if day in HITS and number == week:
                    kind, reset = HITS[day]
                    at = f"{begin + timedelta(minutes=length + 5):%Y-%m-%dT%H:%M}"
                    records += [refusal(f"{kind}-{k}", kind, at, reset, session) for k in range(3)]
                write(claude, f"{folder}/{session}.jsonl", *records)
                for kind, model, every in AGENTS if number == 0 else ():
                    if day % every:
                        continue
                    agent = f"agent-{session}-{kind.lower()}"
                    subagents = Path(folder, session, "subagents")
                    write(
                        claude,
                        f"{subagents / agent}.jsonl",
                        *(
                            assistant(
                                f"msg-{agent}-{n}",
                                session=session,
                                at=f"{begin + timedelta(minutes=3 + n):%Y-%m-%dT%H:%M}",
                                model=model,
                                cwd=cwd,
                                read=1_500 * n,
                                write_5m=1_500,
                                output=300,
                            )
                            for n in range(6)
                        ),
                    )
                    meta = claude / "projects" / subagents / f"{agent}.meta.json"
                    meta.write_text(json.dumps({"agentType": kind}), encoding="utf-8")


if __name__ == "__main__":
    write_demo(Path(sys.argv[1]))
