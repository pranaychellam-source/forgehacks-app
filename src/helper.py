"""One Python program that stays open and answers the web server's questions, one line at a time.

Starting Python and reading the model files for every question was too slow and heavy for the free server when
several people used the site at once. This reads the files once. It keeps nothing that a visitor sent.

Each line in:  {"module": "live", "command": "url", "input": "{\\"fips\\": \\"26031\\"}"}
Each line out: the one line that `python -m src.live url` would print.

    echo '{"module": "runway_screen", "command": "options", "input": ""}' | python3 -m src.helper
"""
import io
import json
import sys
import traceback
from contextlib import redirect_stdout

from src import live, plan, runway_screen

MODULES = {"live": live, "plan": plan, "runway_screen": runway_screen}
FAILED = json.dumps({"error": "Something went wrong on our side. Try again.", "not_run": True})


def answer(line):
    """Never raises, so one bad question cannot stop the helper."""
    printed, real_stdin = io.StringIO(), sys.stdin
    try:
        ask = json.loads(line)
        sys.stdin = io.StringIO(ask["input"])
        with redirect_stdout(printed):
            MODULES[ask["module"]].main([ask["module"], ask["command"]])
        return json.dumps(json.loads(printed.getvalue()))
    except Exception:
        traceback.print_exc()   # details stay in the server's log
        return FAILED
    finally:
        sys.stdin = real_stdin


def main():
    live.load_model()           # read the big files now, not while the first visitor waits
    live.load_checkin()
    for line in sys.stdin:
        print(answer(line), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
