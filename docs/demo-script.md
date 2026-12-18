# Demo script (about 10 minutes)

## Before

- Everything running (`docker compose ... ps` shows all healthy), Ollama running, and the model registered (check Admin).
- Log in as the demo user. Know your numbers from `docs/evaluation.md`.
- Pick a fair replay date: `python training\diagnostics\pick_replay_days.py 12723 NDLS` and use a day marked "fair replay" (after the model's training period).

## 1. The problem (1 minute)

"In fog season trains run hours late. A connection that looks safe on paper can fail. We warn the day before."

## 2. A safe connection (1 minute)

Plan: leg 1 `12723` NGP to NDLS, leg 2 `12497` NDLS to ASR, date 18-12-2026.

Point out: the schedule gap, the miss chance, each train's usual delay range, the confidence label, and the "How this was estimated" notes. "It tells us when it is unsure."

## 3. A risky connection and alternatives (2 minutes)

Plan: leg 1 `12615` NGP to NDLS, leg 2 `12013` NDLS to ASR (30 minutes on paper, 40 needed).

Point out: the red or amber badge, then the table of other trains with their chances of making it.

## 4. Replay a real day (2 minutes)

Use the fair replay date from the start with the first journey. The page shows the estimate made from earlier data only, then the green "What actually happened" box.

"This is an honest test: the estimate sees nothing from that day or later."

## 5. Free text and the checks (2 minutes)

Type: `I take 12723 from NGP to NDLS on 26 Dec 2026, then 12497 from NDLS to ASR`

Show the summary and its label (written by the model and checked, or by a template). Then type `I am going from Nagpur to Delhi tomorrow`. It asks which Delhi station and never guesses.

## 6. Safety and admin (1 minute)

- Log in as the demo user and open `/admin`: refused (Cedar).
- Log in as admin: services, the active model with measured numbers, delay history.
- Optional: `docker stop policy-service`, then open History. It refuses, because access fails closed. Start it again with `docker start policy-service`.

## 7. The numbers (1 minute)

Share the table from `docs/evaluation.md`. Say: "better than persistence overall, no worse in fog season, with ranges that cover what happens about 85% of the time. One winter of data, so we do not claim more."

## Do not claim

- That it predicts fog delays better than a simple baseline.
- That the timetable or times are real.
- That live data is flowing.
- That the language model never fails. The checker and the template exist because it sometimes does.