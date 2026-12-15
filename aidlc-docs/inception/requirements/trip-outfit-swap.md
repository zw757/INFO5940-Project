# Trip outfit item swaps

## Intent

Add a manual edit action to each clothing tile in a saved trip outfit. A traveler can replace one item on one day with another item from the same closet category. This U4 enhancement involves the trip page, saved outfit, and packing outputs.

## Requirements

1. Put a keyboard-accessible Edit control at the top right of each item tile on the current editable trip plan. Identify the item in the control's accessible name.
2. Show active closet items in the selected item's category, with descriptions and photos where available. Exclude the selected item and items already worn on that day. If there are no alternatives, explain that in the chooser and let the traveler return to the plan.
3. Save the selected replacement for that day only. Apply the existing outfit validation where relevant and explain any issue that prevents saving. Recalculate the packing checklist, outfit matrix, packing totals, and gap suggestions through the existing trip logic. Update the edited day's explanation so it reflects the saved choice.
4. Preserve the prior plan as the previous version so the traveler can restore it. Keep the previous version read-only. The edit works with a saved trip and local closet data without calling the AI.
5. Validate the trip, day, original item, and replacement on the server at save time. Apply the existing trip request protections. If the plan has changed, a planning job is active, or the item is now unavailable, explain how the traveler can recover. A rejected save preserves the current and previous versions.

## Acceptance checks

- Replace a top on Day 2 with another top. Refresh the page and verify the chosen top and updated packing outputs. The other days show their original outfits.
- Try a different category, an unavailable item, or an item already worn that day. Confirm the save is rejected and the previous version is preserved.
- View and restore the previous version. Confirm it contains the pre-swap outfit and offers no item edits while it is read-only.
- Open the chooser with a keyboard and verify the empty state and return action when no same-category replacements are available.

## Existing rules

This change builds on [trip planning and packing requirements](requirements.md), [the trip and refinement stories](../user-stories/stories.md), and the [U4 refinement and previous-version rules](../../construction/u4-trip-packing-refine/functional-design/business-rules.md).
