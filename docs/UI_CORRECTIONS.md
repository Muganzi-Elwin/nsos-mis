# Login, sales cart and sales-history refinement

This dated record describes the focused interface correction completed after
review. Current setup instructions are in the [README](../README.md); current
hosting instructions are in the [deployment guide](DEPLOYMENT.md).

## Changes

- The login panel uses a fluid width capped at 500px, larger fields and a
  content-height layout with responsive spacing.
- The sale workflow is constrained to a readable content width. Product search,
  selection, quantity, price/stock information, cart rows, total and review
  summary use separated responsive regions.
- “Issued by” is used for sales-history and receipt attribution; the underlying
  Django user relationship is unchanged.

## Verification at that stage

The UI correction passed 83 Django tests. Selected login, sale and history
screens were inspected in Firefox at 1920, 1366, 768 and 375 pixels. The sale
cart tests checked product search, quantity changes, removal, totals and review
invalidation. The current 88-test result and production checks are in
[implementation status](IMPLEMENTATION_STATUS.md).

The screenshot/DOM evidence does not establish full keyboard or screen-reader
accessibility, Windows browser compatibility or actual printer output. Those
checks remain outstanding.
