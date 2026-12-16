# How the channel learns from YouTube

```
YouTube analytics --> score --> insights (with confidence) --> experiments --> strategy of the next video --> video --> YouTube analytics ...
   analytics.refresh()   learning.score_rows   learning.analyze        learning.job_strategy      script_agent / filmboard / pacing
```
Everything is stored in `jobs.db` (new tables, nothing existing is changed) and shown in the dashboard tab **Analytics**.

## What it will and will not claim
The channel has tens of videos with a median of ~20 views, so almost nothing can be proven yet. The system is built for that:
every finding is a **correlation across N videos** with its sample size, an interval, a p-value corrected for the number of things tested, and a
confidence level. Only MEDIUM and HIGH findings can change how videos are made. LOW findings are listed as "under test". The only way to learn what
*causes* a difference is an experiment (below).

## The score (`learning.score_rows`) - raw metrics are never changed, `perf` is derived
`perf = 0.5 retention + 0.3 views + 0.2 engagement`, each part a rank (0..1) among **mature public** videos.
| part | what | why |
|---|---|---|
| retention (50%) | average % viewed, **shrunk** towards the channel median with the weight of 40 viewers | the best measure of whether the video held people; 2 viewers who watched 100% say nothing, so they stay near the channel median |
| views (30%) | views in the **first 7 days** (a real 0 counts) | reach matters, but YouTube's distribution is partly luck, so it weighs less than retention; first-7-days makes old and young videos comparable |
| engagement (20%) | (likes + comments + 2 shares) / views, shrunk towards the channel rate with the weight of 100 views | a signal that viewers cared; shrunk because 1 like on 2 views is not 50% |
* **Ranks, not raw values:** one viral video cannot dominate.
* **Missing is not zero:** fewer than 10 views (`LEARN_MIN_RET_VIEWS`) means retention and engagement are *missing* and the other weights are re-balanced.
* **Age:** a video is compared with others only after 7 days (`LEARN_MATURE_DAYS`); younger ones get a *provisional* score and are left out of every insight and experiment. Private videos and videos under 2 days get no score.

## Confidence (`stats_lib.confidence`)
| level | needs |
|---|---|
| LOW | anything less. The default. "Continue testing, do not make this a rule." |
| MEDIUM | >= 8 videos in the group and >= 8 in the rest, effect >= 0.08, permutation p <= 0.10, BH q <= 0.20, 80% bootstrap interval excludes 0 |
| HIGH | >= 15 and >= 15, effect >= 0.10, p <= 0.05, q <= 0.10, 90% interval excludes 0 |
The q-value corrects for looking at ~20 things at once (Benjamini-Hochberg). Each insight also lists the features that **move together** with it
(`confounds`): a finding that rides along with another feature is not credited to either alone. Insights keep their history; an insight that was
MEDIUM/HIGH and weakens becomes `rejected` (never deleted); one that an experiment contradicts becomes `invalidated`.

## Where viewers leave -> which shots (`learning.shot_findings`)
The retention curve is cut at the shots of the video (the timeline is saved with every upload, now with each shot's length, people, objects, moving objects,
callouts and time of day). For every shot: the share of the audience that left during it, **compared with how fast viewers normally leave at that second**.
Shots are grouped by attribute (host in the study, first story shot, shot length, framing, camera move, static camera, people, motion, callouts, time of day)
and the interval resamples whole **videos** (shots of one video are not independent). Result = "viewers leave faster than usual during X shots": a correlation;
the shot may be the cause, or the line spoken, or something else at that second. YouTube gives the curve in 100 steps per video, not per viewer, so nothing finer is possible.
`learning.drop_pattern` reports whether the biggest drops of different videos fall at the same moment.

## Experiments (`learning.EXPERIMENTS`, tab "Experiments")
One experiment at a time (one variable changes at a time), in this order: `intro_lines` (host speaks 1 line instead of 2-3), `shot_pacing` (cut shots longer than
3.6 s), `hook_length` (hook <= 8 words), `closeups` (>= 20%). Videos are assigned to the arms in turn (the arm with the fewest videos). It **never concludes before
every arm has 6 mature videos** (`LEARN_EXP_MIN_PER_ARM`); then it needs effect >= 0.08, p <= 0.10 and an 80% interval that excludes 0 to say *supported*
(adopted as a default that still needs validation) or *worse*; with 12 per arm and nothing it concludes *no_clear_difference*. A lucky video changes nothing.

## The strategy of a video (`learning.job_strategy`)
Built **before** generation from: defaults -> adopted experiment results -> MEDIUM/HIGH insights -> this video's experiment arm. It decides the knobs
(`intro_lines_max`, `max_shot_s`/`target_shot_s`, `closeup_min/max_share`, `hook_max_words`, `min_moving`, `static_max_s`) and the hook/ending formula scores
(shrunk average + exploration bonus), and lists **every decision with its source**. It is stored in `learn_strategy` and in `strategy.json` in the project folder.
Each stage then records what it really did (`record_applied`): the script step (hook formula, hook words), the storyboard (when the story starts, average and longest shot,
close-up share, moving objects). The dashboard shows strategy -> applied -> result per video.
How the knobs act: `script_agent` (hook word limit, formula weights, prompt text), `filmboard.build` (host intro lines, prompt text), `pacing.py` (cut long shots, drifting
camera, close-ups), `topics.py` (kind of mystery: variety first - never the kind of the last two videos - then MEDIUM/HIGH evidence).

## Offline report on an export
`python -m shorts_agent.learning channel_analytics.json` re-scores an exported file and prints the insights and the retention cliff, without a database.

## Settings (environment, all optional)
`LEARN=0` off · `LEARN_MIN_VIDEOS=8` · `LEARN_MATURE_DAYS=7` · `LEARN_MIN_RET_VIEWS=10` · `LEARN_EXPLORE=25` (% of picks that ignore insights) ·
`LEARN_EXPERIMENTS=0` no experiments · `LEARN_EXP_MIN_PER_ARM=6`.

## Limits
* With ~36 mature videos every insight is LOW today (see the offline report): that is the honest answer, not a bug. They grow as videos arrive.
* Views depend mostly on YouTube's distribution, not on the animation. Retention is the signal the experiments rely on.
* The voice is not an experiment: `bm_george` is the fallback engine, so voice is confounded with the engine's availability.
* Nothing here has been run against the live YouTube API or a real render; the maths, the database and the pipeline wiring are covered by tests.
