# Clarification Questions: U4 Functional Design

**Stage**: CONSTRUCTION - Functional Design (U4), Step 5 (follow-ups on answers)
**Plan**: `u4-trip-packing-refine-functional-design-plan.md` (answers received 2026-12-14 from Emma Dai, with May Wu and Katherine Yang)

Two answers need a follow-up before the design documents are generated. All other answers (Q1 to Q8, Q10, Q11, Q13 to Q20) are clear and are used as given.

---

### Follow-up Question 1 (from Question 12): Travel days with two cities

Your answer: *"user has the option to pick departure or destination, but best to accommodate both."*

Requirement D3 currently says **one city per day**. "Accommodate both" can mean two different things, and the choice changes D3:

A) **Two cities on a travel day.** The parser records a travel day as "from city → to city". Weather is fetched for both cities, and the day's outfit must fit both: it needs a warm enough layer for the colder city and a rain layer if either city expects rain. Place norms come from places in both cities. On the review page, the user can keep both or remove one, leaving a normal one-city day. This **updates D3 and FR-5.2** (carried back to the requirements and US-5.3 after approval).

B) **One city per day, chosen by the user.** D3 stays as it is. The parser marks travel days ("travel day: Barcelona → Madrid") and preselects the destination. The review page offers a quick switch between departure and destination. The outfit only has to fit the chosen city.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

### Follow-up Question 2 (from Question 9): Does an accessory alone make an outfit "distinct"?

Your answer counts outfits as distinct when **any** item differs, ignoring socks and underwear. For example, shirt A + pants B and shirt B + pants B are different outfits.

By that rule, the same shirt and pants with a different scarf or belt would also count as a new outfit. That makes the US-6.1 target (≥ 5 distinct outfits from ≤ 12 items) easy to meet without real variety.

A) **Any clothing or shoe item differs** (tops, bottoms, dresses, outerwear, shoes). Accessories alone don't make an outfit distinct

B) **Any item at all differs**, including accessories (your answer taken literally)

C) **Only tops, bottoms and dresses count**; shoes, outerwear and accessories don't

X) Other (please describe after [Answer]: tag below)

[Answer]: C
