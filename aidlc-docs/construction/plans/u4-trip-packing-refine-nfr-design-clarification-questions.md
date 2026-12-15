# NFR Design Clarification: U4 Trip, Packing & Trip Refinement

**Stage**: CONSTRUCTION - NFR Design (U4)
**Source**: U4 NFR Design plan, Question 2. Answer received: "default is the last good plan but if the user wants to look up for the most recent version theres an option for that as well"

The first part is clear: the trip page shows the last good plan by default. "The most recent version" can mean several things, and two of them change approved requirements:

- A plan that failed the checks can't be shown. The app fails closed and never shows invalid AI output (NFR-S.11, BR-TP3), so a failed re-plan leaves nothing newer to look at.
- D16 and FR-8.2 say "only the latest version is kept", and "plan version history" is listed as out of scope (requirements section 7).

## Follow-up Question 1
What should the "most recent version" option show?

A) **(Recommended)** **One previous version.** When a re-plan, re-wear change or refinement succeeds, the plan it replaced is kept as the "previous version" (only one, overwritten each time). The trip page shows the new plan by default and adds "View previous version", read-only, with "Restore this version". **This changes D16 and FR-8.2** from "only the latest version is kept" to "the latest and one previous version are kept". Carry back after approval.

B) **The newest settings, not a plan.** While a re-plan is running or after it failed, the page shows the last good plan and, behind "View latest changes", the days and settings you changed (edited days, luggage, re-wear rules) that haven't been planned yet. No plan history; D16 unchanged.

C) **Full version history.** Every plan is kept and listed by date. This reverses an out-of-scope decision (D16) and needs the whole team's agreement.

D) Other (please describe after [Answer]: tag below)

[Answer]: A (One Previous Version)
