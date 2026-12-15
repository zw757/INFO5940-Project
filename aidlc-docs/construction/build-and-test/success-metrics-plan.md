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
| 1 | 2026-12-15 | gpt-6-luna | 52 | 60 | **86.7%** | **Yes** (target 51 of 60) | All 8 mistakes are colors; every category was right (60 of 60). White read as beige 3 times (e-06, e-15, e-20); blue and light blue mixed up 3 times (m-06, e-11, e-13); grey read as beige (k-20); brown read as black (m-07) | Emma Dai |

The partial run checked the photos, label file and key before all 60 were labeled; it is recorded because step 7 says to record every run, but it is not the NFR-Q.1 result. An earlier attempt with 5 photos stopped before scoring because no key was set (no AI call was made).

Photos per owner: May Wu 20, Katherine Yang 20, Emma Dai 20. Categories: top 19, bottom 9, dress 6, outerwear 11, shoes 8, accessory 7. Time: 42.2 s.

**Result (NFR-Q.1): met, 52 of 60 (86.7%), on the first full run; no prompt changes or reruns.** Mistakes by owner: May 2, Katherine 1, Emma 5. Limitations: Katherine's 20 are web images with labels first drafted by ChatGPT and then confirmed by her (see below), so her part may be easier or biased toward OpenAI's judgment; the colors the model missed are neighbors on our 16-color list (white and beige, blue and light blue), which a user can fix in one edit. The 60 labels are committed in `scripts/tagging_labels.csv` (transcribed from the three owners' label tables sent in chat); the photos stay private and are not in the repository.

### Katherine Yang's 20 photos

**Status (2026-12-15): evaluated in run 1** (1 mistake of 20: k-20, grey read as beige). Labels are in `scripts/tagging_labels.csv`.

**Set:** `k-01.jpg` to `k-20.jpg`: 4 outerwear, 4 shoes, 3 tops, 3 bottoms, 3 dresses, 3 accessories, by their current labels. All are valid, unique JPEGs under 10 MB with one item and no people. The photos, labels and full source list are in a ZIP for Emma Dai, to be shared privately and kept out of the repository.

**Labeling method**

1. ChatGPT suggested the initial category and primary color labels from the contact sheet (small thumbnails).
2. Katherine Yang reviewed and confirmed all 20 labels, before any evaluation run on these photos, and confirmed them again on 2026-12-15. Whether this was done from the full-size photos or the contact sheet was not recorded.
3. Claude Code checked the file names and allowed values only, not whether the labels are right.

Not recorded: the ChatGPT model version, the prompt, and how many suggestions were changed.

**Limitations (report these with the result)**

- **Differs from step 4 ("Label each photo yourself before the AI sees it").** The labels are AI-suggested and human-reviewed, not independent. ChatGPT and the evaluated `gpt-6-luna` are both from OpenAI and may make the same mistakes, so the score could come out too high.
- **Suggested from thumbnails.** Close colors are less certain, especially k-04, k-07, k-10, k-13, k-17 and k-20.
- **Differs from step 1 ("Take photos").** 16 are online store or resale listing images and 4 are from Wikimedia Commons. Clean product photos may be easier to tag than real closet photos.
- **Licenses of the 16 listing images were not checked.** They must not be published, including in the report or video.

**Recommended before the 60-photo run (extra safeguards, not required by the steps above)**

- Someone who has not seen the labels labels the 20 photos independently at full size, and differences are settled before the run. If time is short, check only the six photos with close colors.
- The team confirms it is fine with the AI-assisted labels and web images, or replaces them.

**Photo sources**

| Photo | Source | License |
|---|---|---|
| `k-01.jpg` | tomorrowslaundry.com | Not checked |
| `k-02.jpg` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Black_Leather_Coat_of_Charles_A._Lindbergh_-_DPLA_-_eec840e73527f044387d2568bbdb7f20_%28page_1%29.jpg), Spalding | Public domain |
| `k-03.jpg` | i5.walmartimages.com | Not checked |
| `k-04.jpg` | moskav.com | Not checked |
| `k-05.jpg` | huckberry.imgix.net | Not checked |
| `k-06.jpg` | media.cos.com | Not checked |
| `k-07.jpg` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Teba_clasica_green_Artum%C3%A8s_%26_co.jpg), MouxP | CC BY-SA 4.0 |
| `k-08.jpg` | rshop.rweb-images.com | Not checked |
| `k-09.jpg` | i.ebayimg.com | Not checked |
| `k-10.jpg` | di2ponv0v5otw.cloudfront.net | Not checked |
| `k-11.jpg` | media-photos.depop.com | Not checked |
| `k-12.jpg` | geartrade.com | Not checked |
| `k-13.jpg` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Brown_Dr._Martens_leather_boots_from_2007.jpeg), Mishimishimishi | Public domain |
| `k-14.jpg` | image.uniqlo.com | Not checked |
| `k-15.jpg` | cdn.dsmcdn.com | Not checked |
| `k-16.jpg` | www.rupato.com | Not checked |
| `k-17.jpg` | [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Shoes_in_the_grass.jpg), Dan Foy from Derby, England | CC BY 2.0 |
| `k-18.jpg` | gap.cdn.csagdev.cz | Not checked |
| `k-19.jpg` | m.media-amazon.com | Not checked |
| `k-20.jpg` | elizabetta.net | Not checked |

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
