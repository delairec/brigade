# REPORT brigade_B342

- TASK: B342
- PROJECT: brigade
- TASK_ROW: B342 verified #499
- STATISTIC: tasks 1
- STATISTIC: merged 0
- STATISTIC: parked 0
- STATISTIC: runs 6
- STATISTIC: files 83
- STATISTIC: insertions 3276
- STATISTIC: deletions 107
- STATISTIC: rounds to pass B342 3
- STATISTIC: escapes 0 of 1
- INSTRUCTIONS_CHANGE: corpus/decisions.awawa +115 -0
- INSTRUCTIONS_CHANGE: corpus/tasks.awawa +83 -3
- NARRATIVE: B342 is verified at the third review of pull request 499, which is open into main and waits for the user's merge; the task was neither parked nor failed.
- NARRATIVE: Delivered, by its criteria: a wave parked on the forge account resumes at the first tick to which every bound login answers, and Home and brigade status say why it waits, then that it resumed, until the notice is dismissed.
- NARRATIVE: Cost, from the ledger: 6 runs in 7 segments, 255 turns, 96 min 53 s of run time, within 2 h 40 min from the start of brigade_w64 (14:50:01Z) to verified (17:30:17Z) on 2026-12-27.
- NARRATIVE: Recorded spend: 11.11 USD over 6 of the 7 segments; the first build segment records no cost, though it wrote 140021 of the 264645 output tokens, so the total is higher.
- NARRATIVE: Build: 1 run, 2 segments, 130 turns, 64 min 36 s; the first segment was cut at its wall-time limit of 2820 s after 76 turns, and the second opened the pull request at 15:55:03Z.
- NARRATIVE: Review: 3 runs, 58 turns, 5 min 36 s, 3.89 USD; remediation: 2 runs, 67 turns, 26 min 41 s, 3.95 USD.
- NARRATIVE: Went well: the three preflights found nothing to correct, and the 12 checks of head 1b72e34e are successful in the pull request collection.
- NARRATIVE: Went well: the reviews found 3 defects, 2 high and 1 medium, that the preflights and the tests of the branch had let through; the third review found none.
- NARRATIVE: Went wrong, first review: with no wave parked, a refused token stayed refused for good, so every tick skipped the projects on a forge (high); a resume dated in the month before its park made brigade status and Home fail (medium).
- NARRATIVE: Went wrong, second review: the fix of the high finding sent the refused token again at every tick, 12 sends in 12 ticks, against the criterion that no later tick sends it, and the decision and the wiki had been amended to state that breach.
- NARRATIVE: The second fix holds back the refused token by its SHA-256 digest instead of the login; brigade wave resume with no wave named lets the next tick ask that token again.
- NARRATIVE: Left as is, by the answer to the medium finding: when a park is dated in the month after its resume, brigade still reads the wave as parked until the month turns, even after a resume by hand.
- NARRATIVE: To change next time: a fix that amends a decision or a wiki page is checked against the criteria of the task before it is pushed; here that check would have spared the third round.
- NARRATIVE: To change next time: a task of this size is split or given a longer wall time; its first preflight counted 81 files and 3075 lines, and its build did not fit in one segment.
- SAMPLING: brigade/tick/settle_forge_account.py (+111): both high findings were in this file; read what it does with a refused token, with a wave parked and with none.
- SAMPLING: brigade/waves/ask_bound_logins.py (+110): what is sent to the forge and how often, the bound the user set so that the account is not locked.
- SAMPLING: brigade/waves/forge_account_record.py (+40) and digest_login_environment.py (+7): the state file is to hold a digest of each refused token and never the token.
- SAMPLING: corpus/decisions.awawa (+115): the first fix wrote a breach of the task into a decision; check that the text now says a refused token is sent by no later tick.
- SAMPLING: brigade/waves/list_self_resumed_waves.py (+42): the medium finding was here; read the case of a resume dated before its park.
- SAMPLING: brigade/commands/tick.py (+83 -31) and brigade/tick/build_snapshot.py (+11 -13): existing code every tick runs, changed for all projects.
- SAMPLING: tests/guards/read_task_milestones.py (+9 -2): a guard of the repository changed, which no criterion of B342 names; read why.

## Tester steps

| # | test |
| --- | --- |
| 1 | brigade listed no manual test, the pull request not being merged; the steps below are drawn from the criteria of B342, and this report did not run them. |
| 2 | Waiting: with a wave parked on the forge account because the login gives no token (keyring locked, for instance), open Home and run brigade status; both name the login, since when, that its token was not given, and that the wave resumes by itself. |
| 3 | Still waiting: let two more ticks pass with the token still not given; the wave stays parked, none of its runs starts, and the ledger gains no further forge_account.unavailable nor wave.parked. |
| 4 | Resume: make the login answer again and wait for the next tick without running brigade wave resume; the wave runs again, and Home and brigade status say how long it was parked and that it resumed by itself. |
| 5 | Forge out of reach: cut the network while the wave is parked and the token is given; after a tick, Home and brigade status say the forge is out of reach; restore the network, and the next tick resumes the wave. |
| 6 | Refused token: with a revoked token and a wave parked, wait for one tick; Home and brigade status say the token is refused, tell to repair the login and give brigade wave resume with the wave; repair it, wait for a tick, and the wave stays parked until that command. |
| 7 | Dismiss on Home: press Dismiss on the notice of a resume, reload Home and run brigade status; the notice is gone from both, and still gone after the next tick. |
| 8 | Dismiss in the terminal: on another resume, run the command brigade status names; the notice leaves Home and brigade status, and waves resumed by one tick leave together. |
| 9 | Client login: with a wave parked on client_login, let a tick pass; the wave stays parked until brigade wave resume. |
| 10 | Access: reach and press Dismiss with the keyboard alone, listen to the notice with a screen reader, check a contrast of 4.5:1 in both themes, and check that Home does not scroll sideways at 390 px; this criterion cites code and no test. |
