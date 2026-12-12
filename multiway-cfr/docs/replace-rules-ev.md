# When the AI can replace rules + EV

The study tool recommends the rules + EV bot. The user set this bar (12 Dec 2026) for the AI to take its place.
The dashboard checks it on the newest version of every table size ("幾時可以取代 rules+EV？"); the thresholds are
the `REPLACE_*` constants in `scripts/monitor.py`.

At 7, 9 and 3 seats, all five:

1. Clearly beats rules + EV and the mixed table (lower end of the 95% range above 0), each over at least 10,000 deals.
2. Doesn't lose to the raise-everything test bot: the test bot's duplicate score against a table of the AI
   (`raiser_mean`, `--raiser-deals`, default 1,000) isn't clearly above 0.
3. VPIP, PFR and 3-bet inside a good regular's range for that table size (`NORMAL`).
4. The AI makes at least 95% of its own decisions (`own_share`): not handed to rules + EV at a bigger table, and
   not the no-row equity fallback. Measured while its play stats are measured.
5. Three versions in a row pass 1 to 4.

A 7-seat table has no run yet, so it fails until one is trained. Criterion 1 needs `--score-deals 10000` and
`--pool-deals 10000` on the exploit units; at 2,500 deals the dashboard says how many were played.
