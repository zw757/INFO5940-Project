# Success Metrics NFR-Q.1 and NFR-Q.6: Measurement Plan and Results

**Decided**: 2026-12-15, Emma Dai: "Measure both today".
**Rules**: no photos of people, no names of outside testers, no keys in this file or the repository. Results are recorded as the team reports them; Claude computes totals but never fills in a score nobody reported.

## 1. NFR-Q.1 Tagging accuracy (target: 51 of 60 photos, 85%)

The AI must get both the **category** and the **main color** right, without edits. Measured with `scripts/evaluate_tagging.py` on the configured model (`gpt-6-luna`), never a local model (U2-Q2).

### Steps

1. **Take photos (about 20 each).** One item per photo, flat or on a hanger, no people, no mirrors with faces. Mix categories: tops, bottoms, dresses, outerwear, shoes, accessories. Include some hard cases (dark navy vs black, patterned items).
2. **Format.** JPEG, PNG or WebP, under 10 MB. iPhone: set Settings → Camera → Formats → **Most Compatible**, or export as JPEG. HEIC files are rejected.
3. **Name the files** with no personal details, by owner initial and number, for example `m-01.jpg`, `k-01.jpg`, `e-01.jpg`.
4. **Label each photo yourself before the AI sees it**: one line per photo in `scripts/tagging_labels.csv`:
   ```
   file_name,category,primary_color
   e-01.jpg,top,navy
   ```
   - Category: `top`, `bottom`, `dress`, `outerwear`, `shoes`, `accessory`
   - Primary color: `black`, `white`, `grey`, `navy`, `blue`, `light_blue`, `green`, `olive`, `red`, `burgundy`, `pink`, `purple`, `yellow`, `orange`, `brown`, `beige`
   - Two colors: label the one that covers the most of the item.
5. **Share the photos privately** (not in the repository; `test-photos/` is gitignored). One person collects all 60 into `test-photos/` in their codespace (drag the files into that folder in the Explorer) and puts all 60 label lines in the CSV.
6. **Run once** (60 AI calls, about 1–3 minutes):
   ```bash
   uv run python scripts/evaluate_tagging.py
   ```
7. **If the score is under 85%**: the team may improve the tagging prompt and run again, **at most twice** (U2-Q1). Record every run, not just the best.
8. Commit the label file (it has no photos or personal details).

### Results

| Run | When | Model | Correct | Total | Score | Target met | Common mistakes | Run by |
|---|---|---|---|---|---|---|---|---|
| Partial (setup check) | 2026-12-15 | gpt-6-luna | 13 | 14 | 92.9% | Not counted: 14 of 60 photos | 1 color: a white top read as beige | Emma Dai |
| 1 | | gpt-6-luna | | 60 | | | | |

The partial run checked the photos, label file and key before all 60 were labeled; it is recorded because step 7 says to record every run, but it is not the NFR-Q.1 result. An earlier attempt with 5 photos stopped before scoring because no key was set (no AI call was made).

Photos per owner: May Wu ___, Katherine Yang ___, Emma Dai ___. Categories: top ___, bottom ___, dress ___, outerwear ___, shoes ___, accessory ___.

## 2. NFR-Q.6 "Would wear this" (target: average 4.0 or more out of 5)

The app's in-app rating is thumbs up or down, so this 1–5 score is collected separately with the protocol below.

### Steps

1. **Make 3 outfits each (9 in total)** in your own ClosetCast with your own closet: one Today outfit, one occasion plan and one trip day. Take a screenshot of each outfit card (the items and the explanation), with no faces and no personal details on screen.
2. **Raters**: the 3 team members and **5 outside testers** (friends or classmates), 8 raters in all. Record outside testers only as T1 to T5.
3. **Question**, the same for everyone: "Looking at this outfit and the reason given, how likely would you be to wear it for this day? 1 = never, 5 = definitely." Each rater scores all 9 outfits. Team members don't rate their own outfits, so they rate 6 each.
4. Send the scores in chat, or fill in the table below. Claude computes the average.

### Results (1–5)

| Outfit | Owner | Type | May | Katherine | Emma | T1 | T2 | T3 | T4 | T5 | Average |
|---|---|---|---|---|---|---|---|---|---|---|---|
| M1 | May Wu | Today | — | | | | | | | | |
| M2 | May Wu | Occasion | — | | | | | | | | |
| M3 | May Wu | Trip day | — | | | | | | | | |
| K1 | Katherine Yang | Today | | — | | | | | | | |
| K2 | Katherine Yang | Occasion | | — | | | | | | | |
| K3 | Katherine Yang | Trip day | | — | | | | | | | |
| E1 | Emma Dai | Today | | | — | | | | | | |
| E2 | Emma Dai | Occasion | | | — | | | | | | |
| E3 | Emma Dai | Trip day | | | — | | | | | | |

**Overall average**: **4.5**, reported by Emma Dai on 2026-12-15 (target 4.0: met). The team chose to keep the average only (Emma Dai, 2026-12-15: "Keep average only"), so the table above is not filled in and Claude did not compute this average. Lowest-rated outfits and the testers' reasons: ___.

## 3. Division of work

| Who | NFR-Q.1 | NFR-Q.6 |
|---|---|---|
| May Wu | 20 photos and labels | 3 outfits; rate 6; find 1–2 outside testers |
| Katherine Yang | 20 photos and labels | 3 outfits; rate 6; find 1–2 outside testers |
| Emma Dai | 20 photos and labels; collect all 60 and run the script | 3 outfits; rate 6; find 1–2 outside testers; send all scores to Claude |
