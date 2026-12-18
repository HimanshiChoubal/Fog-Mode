# Prompts

The two prompts the system uses are in `agent-service/app/llm.py`:

- `PARSE_SYSTEM`: turns a passenger's message into a form (date, legs). It must copy train numbers and station names exactly and use null for anything not stated.
- `WARN_SYSTEM`: writes a short warning from a facts JSON. It must copy numbers exactly and avoid hours.

They live in the code so the checker and the prompts change together.

PartyRock was **not used** and is not part of the running system. If you want to try prompt changes there, paste a prompt together with a facts JSON from `eval\agent-consistency\run_agent_eval.py` and compare the output. Any change must then be run through `python eval\agent-consistency\run_agent_eval.py`, because a prompt that reads better may fail the checker more often.