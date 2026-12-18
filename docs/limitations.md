# Limitations and future work

## Data

- The timetable is placeholder data. Times, running days and some routes are illustrative.
- The delay history is a scraped public dataset whose licence I did not check, and it has one winter of coverage and a gap between March and September 2026.
- There is no live running-status feed, so the system answers well only for dates near the end of the history, or in replay. Far-future dates fall back to the baseline with low confidence.
- Rake linkage (the same coaches working a return trip) is not used. The dataset has no rake-sharing information.

## Model and risk

- The fog benefit is unproven: the model is no worse than persistence in December to February, not better.
- The risk engine treats the two trains' delays as independent. Fog often hits both, so real risk can differ in either direction. The page says so.
- Alternatives are direct trains only. Earlier first trains and routes with extra changes are not searched, and journeys with three legs are not rechecked after the second change.
- Delays are measured at the change station; a station change between two nearby stations uses an assumed extra 45 minutes.

## Agent

- The 3B local model often fails the checker, and the template answers. The checker verifies numbers and names, not full meaning, so a statement can be technically consistent and still awkward. One "on time" slip was found and blocked with a new rule.
- Dates like "tomorrow" depend on the model plus the date passed in. The result page shows the understood date and trains so the passenger can see them.

## Platform

- Cedar is one service with a single "agent" identity and a shared token. Separate identities per service would be better.
- LocalStack loses data when recreated. Real AWS or a persistent setup would fix that.
- Secrets are environment variables, not a secret store.
- Finch, Firecracker and EKS Anywhere are not used. HTMX was planned but the pages are plain server-rendered Thymeleaf.

## Not built

- Nightly prediction job and weekly retraining job (training is run by hand).
- Notifications: the system answers when asked and does not alert anyone. Feedback is collected and counted but not used to tune anything.
- The route finder offers direct trains and one change at the same station. Changes between nearby stations, and routes with two changes, are not offered. It queries the timetable one call at a time, which is fine for the placeholder timetable but would need caching for a real one.
- The login lockout is kept in memory, so a restart clears it. Locked and wrong-password attempts show the same message on purpose.
- Per-user rate limits.

## Next steps, in order of value

1. Choose and verify a live running-status source, and let the collector gather real data through another fog season.
2. Replace the placeholder timetable with a real one (a public timetable dataset exists; its licence needs checking).
3. Model the two delays jointly so fog that hits both trains is represented.
4. Add rake linkage if a source for it exists.
5. Add the retraining job and a drift check.