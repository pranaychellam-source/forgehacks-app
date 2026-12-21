# Team notes for Claude

Two teammates build this together, each with their own Claude Code, on one GitHub repo. Neither writes code by hand: explain changes in plain words.

Team: Pranay Chellam (GitHub `pranaychellam-source`) and Devyani Shekhawat (GitHub `pinkpancakeee` and `pinkpancakeeee`).

- Pull before starting work, and commit and push when a piece works, so the other person gets it.
- Never commit `.env` or any API key. The key stays in `.env`, read by `server.js`.
- Keep it dependency-free unless a feature really needs a package.
- Hackathon rules: the AI must do the core work, and the repo needs a clear README. Keep the README's run steps accurate.

## The project: Lifeline Hours

Predicts how long a storm power outage will last in a US county, compares it with how long a
family's home medical equipment can run on backup, and gives them a plan before phones go down.
ForgeHacks, Dec 20 to 27, 2026, AI for Social Good track. Built for Michigan, works for any US county.

- The language model writes words only. Every number on screen comes from data or code.
- Every plan ends with the fixed line about calling 911. Never let a plan tell someone to stay
  home when their backup runs out before the predicted outage ends.
- The data and model work is in Python (`src/`, `tests/`). Raw data lives in `data/raw` and is
  never committed. Cache every API response to disk.
- Every piece of logic gets a test. Run `pytest` before each commit.
