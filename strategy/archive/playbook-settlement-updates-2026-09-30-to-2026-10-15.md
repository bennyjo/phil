# Archived settlement updates, 2026-09-30 to 2026-10-15 (moved from strategy/playbook.md by DEEP-2026-12-17)

Closed settlement evidence only; no rule lives here. Moved verbatim, no behaviour change.

## 2026-09-30 15:45Z update: Core PCE Aug, Parcl Sep30 SET, AAA gas $4.50 settled (RETRO-20260930-1545)

| Core PCE YoY 3.2 (`9f05a589aba3`, OVV) | 0.49 / 0.31 | Yes | +0.13 | No | **-5.00** |
| Core PCE MoM 0.2 (`275271e3d70b`, OVV) | 0.19 / 0.275 | No | +0.08 | Yes | **-5.00** |
| Parcl SF <1.176M (`7f5d8917f569`, OVV) | 0.90 / 0.78 | Yes | +0.11 | Yes | **+1.33** |

Mechanical ledger (`core/counterfactual.py ledger --skip-reason
outside-view-veto`): 184 rows, 74W/102L, +$66.20 (was +$74.87;
74.87-5.00-5.00+1.33=66.20 ✓), dBrier +0.0343. Side: no +$35.67
(40.67-5.00 ✓); yes +$30.53 (34.20-5.00+1.33 ✓). Wide-spread-veto: 32
rows, 16W/12L, -$32.08 (gas 27fd401006d8 -5.00, gas 4032a66cd837 +1.41,
Parcl SF f9d58ef036d0 +0.85; 1a0bd265abba refused). Ruling: no boundary
change.

- **Econ ladders in annual-revision months: the tracker spread is not
  the uncertainty (n=1, Core PCE Aug 2026).** BEA printed core 3.0% YoY.
  The trackers were GS 3.16, Fed staff "about 3.2" and BofA/Cleveland 3.4.
  Every one missed by 0.2pp or more, because the annual revisions landed
  in the same release. When a release carries annual or comprehensive
  revisions, use a YoY sigma of at least 0.2pp. Cap any single
  bracket-Yes estimate at 0.40. The 3.3 No bet won, but only because
  3.3 sat between two wrong camps. Grade it as a lucky thesis.
- **Parcl home-value family passes its Sep30 pre-registration.** 3/3
  bets won (+$1.37) and 15 legs moved the right way (mean dBrier -0.0085).
  October legs may be bet, within the $10 first-contact family cap and
  one thesis per event. This is one correlated draw on one data source.
  Any zero-crossing loss still moves the family to forecast-only.
- **Touch-by-deadline trend reads must price a plateau (AAA gas $4.50,
  Sep 2026).** Own 0.85 and 0.94 on a 2c/day climb from $4.44-4.48. The
  price flattened at about $4.48 and never touched $4.50. Neither row
  note put any probability on a stall. A touch-Yes estimate built on
  trend continuation must state P(trend stalls before the threshold),
  and that P is at least 0.25 unless a sourced driver (a scheduled
  event or a futures curve) says otherwise. The family stays
  forecast-only.

## 2026-09-30 22:10Z update: five veto rows settled (Treasury touch ladder, Sep29 quake daily-max) (RETRO-20260930-2210)

| Row | own / mkt | Side | Edge | Outcome | CF pnl |
|---|---|---|---|---|---|
| 30y dip < 5.21 Sept (`3e4351bdb5c6`, OVV) | 0.30 / 0.12 | Yes | +0.17 | No | **-5.00** |
| Quake Sep29 max 5.3-5.4 (`746c6c349ea0`, OVV) | 0.49 / 0.32 | Yes | +0.16 | No | **-5.00** |
| 5y hit 5.10 Sept (`3db163312e35`, WSV) | 0.35 / 0.415 | No | refused (entry 0.96) | No | - |
| Quake Sep29 max 6.1+ (`96b066d22c0e`, WSV) | 0.095 / 0.15 | No | refused (entry 0.99) | No | - |
| Quake Sep29 max 5.5-5.6 (`cc58baf02ca8`, WSV) | 0.75 / 0.73 | Yes | +0.02 | Yes | +1.85 |
| 5y hit 5.07 Sept (`ce469c824b68`, WSV) | 0.44 / 0.63 | No | +0.02 | Yes | **-5.00** |

Mechanical ledger (`core/counterfactual.py ledger --skip-reason
outside-view-veto`): 188 rows, 76W/104L, +$124.99 (was +$134.99;
134.99-5.00-5.00=124.99 ✓), dBrier +0.0319 (was +0.0311). Side: no
+$102.10 (unchanged ✓); yes +$22.88 (32.88-10.00 ✓). Wide-spread-veto: 36
rows, 17W/13L, -$35.23 (-32.08+1.85-5.00=-35.23 ✓). Ruling: no boundary
change. Both OVV rows were Yes-side bets on a reversal or a quiet tail,
and both vetoes saved $5.

**The ledger's countable-metric "MET" verdict is a labelling artefact, not
an activation.** The tool's retro-prose labeller tagged the Alibaba
best-Chinese-model row as countable-metric because a neighbouring section
heading in RETRO-20260930-1857 sat within its 600-character window. That
row alone brings +$66.43 and dBrier -0.45. Corrected by hand (drop Alibaba,
add the quake 5.3-5.4 row): 5 rows, 4 events, 3W/2L, +$20.57, mean dBrier
-0.077. One event (GTA VI views, 2 rows, market 3962583) supplies +$28.22
and all of the negative dBrier; the other 3 events are 1W/2L, -$7.65. The
carve-out stays inactive until the bar is met without a single event
carrying it AND the labeller no longer depends on retro layout (proposal
"subclass auto-tagger"). Retros that grade a countable-metric row must
keep other veto ids more than 600 characters away from the sub-class name,
or name the other rows' sub-class explicitly next to their ids.

## 2026-10-01 08:3xZ update: NVIDIA backfill + four outside-view-veto rows + one wide-spread-veto row settled (LIGHT tick, RETRO-20261001-0836)

**Backfill:** `ce1f37ed95c0` NVIDIA-largest-company settled 2026-09-30
22:05Z and was graded narratively in RETRO-20260930-2316, but the
same-commit table duty (DEEP-2026-08-23) was missed. Entered here
alongside this tick's own batch.

| Row | own/mkt | Side | Edge | Result | CF pnl |
|---|---|---|---|---|---|
| NVIDIA largest co (`ce1f37ed95c0`, OVV, backfill) | 0.78/0.914 | No | +0.134 | Yes | **-5.00** |
| OpenAI Millennium #2 (`de704a0f5b47`, OVV) | 0.99/0.875 | No | +0.110 | No | **+0.68** |
| AI lab Millennium #2 (`61e11058ff43`, OVV) | 0.98/0.855 | No | +0.120 | No | **+0.81** |
| OpenAI Millennium #2 re-check (`1e6152a33dff`, OVV) | 0.22/0.115 | Yes | +0.100 | No | **-5.00** |
| Saudi Oil Pipeline restarts (`a194b68a39cd`, OVV) | 0.85/0.67 | Yes | +0.170 | No | **-5.00** |
| Machado enters Venezuela (`53ea2024db78`, WSV) | 0.12/0.225 | No | +0.070 | No | **+1.17** |

Mechanical ledger (`core/counterfactual.py ledger --skip-reason
outside-view-veto`): 193 rows, 78W/107L, +$111.48 (was
188/76W-104L/+124.99; 124.99-5.00+0.68+0.81-5.00-5.00=111.48 check), dBrier
+0.0327 (was +0.0319). Side split: No +$98.60 (was +$102.10,
102.10-5.00+0.68+0.81=98.59≈98.60 check); Yes +$12.88 (was +$22.88,
22.88-5.00-5.00=12.88 check). Wide-spread-veto: 37 rows, 18W/13L, -$34.06
(was 36/17W-13L/-35.23; -35.23+1.17=-34.06 check), dBrier -0.0011.

Ruling: no boundary change. Both Millennium-solution sibling markets
(OpenAI-specific and AI-lab-general) resolved No as the base-rate read
expected. NVIDIA's single loss is a reminder that a 0.78 own-estimate is
not automatically safe once the market has moved to 0.914: the realizable
edge flips to the side the recorded outcome label doesn't name.
`core/counterfactual.py reconcile` also surfaced 14 further pre-2026-10-01
outside-view-veto rows graded narratively in their retros but never
entered as table rows here (a formatting debt, not a new loss), plus a
parser-reported mismatch against this table's own last stated running
total. Logged in `journal/proposals.md` for a dedicated backfill pass
rather than hand-fixed piecemeal here.

## 2026-10-10 20:15Z update: Musk Oct8-10 90-114 OVV row settled (FULL, RETRO-20261010-2015)

| Row | own/mkt | Side | Edge | Result | CF pnl |
|---|---|---|---|---|---|
| Musk Oct8-10 90-114 (`a453b674acf5`, OVV) | 0.50/0.742 | No | +0.24 | Yes | -5.00 |

Mechanical ledger (`core/counterfactual.py ledger`): OVV 246 rows, 238
fillable, 102W/136L, +$196.86, dBrier +0.0258 (was 237 fillable, +$201.86).
Tool totals, not hand re-sums. Ruling: no boundary change. The veto saved
$5.

- **Small-n empirical windows shrink toward the book (RETRO-20261010-2015,
  Musk Oct8-10 90-114).** Four snapshots (0.43/0.50/0.79/0.88 vs mid
  0.557/0.742/0.845/0.9645) all sat below a liquid book. The bracket won,
  and the family cost dBrier +0.345. Every row priced its tails from n<=9
  same-clock days (or n=4 "quiet regime" days), so each tail is quantized
  at 1/n and set by one or two burst days. Rule: when a postcount estimate
  comes from an empirical window with n < 15 days, record
  `est = w*model + (1-w)*mid` with `w = n/(n+10)`, and write both the raw
  model value and w in the note. A regime split that leaves n < 5 per
  regime is not a conditioning input. n=1 family; re-grade after 3
  families.

## 2026-10-12 18:15Z update: Musk Oct10-12 settled (FULL, RETRO-20261012-1815)

| Row | own/mkt | Side | Edge | Result | CF pnl |
|---|---|---|---|---|---|
| Musk Oct10-12 40-64 (`1c66d0d76610`, OVV) | 0.55/0.67 | No | +0.11 (No @0.34) | Yes | -5.00 |

Mechanical ledger: OVV 248 rows, 240 fillable, 103W/137L, +$199.68,
dBrier +0.0238. Tool totals. Ruling: no boundary change; the veto saved $5.

- **Small-n shrink covers subjective mixtures too (RETRO-20261012-1815).**
  The Oct10-12 rows used a "judgment-mixture" (guessed regime weights and
  remainder sds), so the n/(n+10) rule did not bind, and 5 of 6
  snapshots sat below a liquid book on the bracket that won (+0.158
  dBrier; raw 0.47 / recorded 0.55 vs mid 0.67 on the 40-64 leg). A
  guessed regime mixture has no data n. Rule: a postcount estimate whose
  tail comes from guessed weights/sds (not counted days) uses w = 0.25,
  i.e. `est = 0.25*model + 0.75*mid`, until the tracker covers ≥ 1/3 of
  the window; after that, use the empirical-window rule. Note the raw
  model value and w. Family 2 of 3 for the shrink re-grade (both
  families: book beat the self-model on the modal bracket).

## 2026-10-14 02:2xZ update: JNJ IM / GS beat OVV rows carried into the table (FULL, reconcile.py check 5)

Both rows were graded in RETRO-20261013-1240 / RETRO-20261013-1430 but never
reached this file, so `reconcile.py` flagged them. Carried here with the
retros' counterfactual.py numbers; no rule change.

| Row | own/mkt | Side | Edge | Result | CF pnl |
|---|---|---|---|---|---|
| JNJ Q3 IM rev > $17B (`93f175782016`, OVV) | 0.25/0.45 | No | wide book 0.36/0.54 | No | +2.81 |
| GS beat quarterly earnings (`e8b241c3ee5e`, OVV) | 0.30/0.425 | No | +0.12 (No @0.58) | Yes | -5.00 |

Net -2.19 counterfactual: the veto saved $2.19 across the pair (the JNJ leg
would also have tripped max_spread). Earnings OVV subclass stays as is.

## 2026-10-15 14:20Z update: SCHW beat WSV row settled (FULL, RETRO-20261015-1420)

| Row | own/mkt | Side | Edge | Result | CF pnl |
|---|---|---|---|---|---|
| SCHW beat non-GAAP EPS >1.70 (`b0905f460b3c`, WSV) | 0.45/0.40 | Yes | -0.090 (Yes @0.54, spread 0.28) | No | -5.00 |

WSV saved $5. Totals: 78 rows, 68 trd, 36W/32L, CF -$47.84 (-42.84-5.00 ✓). Earnings WSV
group: 3 rows, 2W/1L, -$3.29 (1.71-5.00 ✓). Earnings-beat research note: when the line sits
ABOVE consensus, the note must state the beat size needed (line minus consensus) next to the
issuer's typical beat SIZE. A beat COUNT (SCHW 8/8) does not answer a line-gap question.

