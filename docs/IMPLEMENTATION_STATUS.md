# Implementation status and evidence

Validated in the existing Ubuntu/Python 3.12/Django 5.2.19 workspace on 2026-11-29.
NFR identifiers below map the five nonfunctional topics in the supplied brief.
All functional requirements have working implementation and automated evidence.

| Requirement | Status | Implementation evidence | Validation evidence |
| --- | --- | --- | --- |
| FR01 Add/view/update/search products | Implemented | `Product`, `ProductForm`, product list/create/edit views; category, price, reorder level and active flag; paginated code/name/category search | `WorkflowViewTests.test_product_creation_search_edit_and_deactivate`, `SearchTests` |
| FR02 Automatically update stock | Implemented | `complete_sale` and `receive_purchase` in `mis/services.py`; F-expression updates inside atomic transactions | `ServiceTests.test_multi_product_sale_deducts_and_totals`, `test_stock_consistency_across_workflows` |
| FR03 Low-stock alerts at or below reorder level | Implemented | Inventory `low=1` filter, status badges, manager dashboard; active inventory default | `test_low_stock_includes_equal_threshold`, dashboard report test |
| FR04 Manager manages suppliers | Implemented | Supplier list/add/edit forms; historical foreign keys protected; no delete UI | `test_category_and_supplier_management`, access matrix, model PROTECT test |
| FR05 Multi-item purchases | Implemented | `PurchaseFormSet`, `record_purchase`, recorded purchase/detail pages | Purchase workflow test; duplicate/quantity/cost validation; service tests |
| FR06 Only confirmed receipt increases stock | Implemented | POST-only full receipt, conditional status transition and stock update in one transaction | `test_purchase_received_only_once`, `test_recording_purchase_does_not_increase_stock`, `SQLiteConcurrencyTests` |
| FR07 Cashier multi-product sales/totals | Implemented | `SaleFormSet`; trusted database prices, Decimal totals; immutable completed sale | `test_multi_product_sale_deducts_and_totals`, forged-price/user/total POST test |
| FR08 Reject insufficient stock | Implemented | Conditional stock UPDATE (`current_stock >= requested`) and atomic rollback of all lines | Insufficient second-line rollback, stale-instance test, simultaneous last-stock sales test |
| FR09 History and printable receipts | Implemented | Scoped sales list, receipt snapshots, local print CSS/button | Own/other cashier receipt tests, receipt total/print markup tests; actual print layout not browser-verified |
| FR10 Manager dashboard | Implemented | Kampala daily sales, active product/low-stock counts, pending purchases, all-stock units and retail value, recent sales | `ReportTests.test_dashboard_today_totals_low_stock_and_inventory` |
| FR11 Date-filtered reports | Implemented | Inclusive dates, sales totals, top-20 best sellers, purchasing and received subset totals; pagination | `ReportTests`: boundaries at local midnight, invalid/empty/open-ended ranges, snapshots and totals |
| FR12 Login and role permissions | Implemented | Django auth, post-migrate Groups/Permissions, role + permission decorators, service checks, own-sale filtering | `AccessTests`, service access tests, inactive login and CSRF tests |
| NFR01 Secure passwords/access control | Implemented | Django password hashing/validators, no hashes in templates, CSRF, role and permission checks; ephemeral key in local development, required environment key and DEBUG false in production | Password hashing/reset, role and CSRF tests; deployment checks described below |
| NFR02 Usable responsive interface | Implemented; selected visual review complete | Local CSS, responsive navigation/cards/tables, keyboard focus/skip link, labelled forms, validation feedback, UGX display, print stylesheet | Selected Firefox screenshots and cart checks cover 1920/1366/768/375px; not every page/browser combination |
| NFR03 Quick search over 1,000 products | Verified locally | Indexed unique code and product name; ORM search, select_related category, 25 rows per page | 1,000-match regression: nine queries. Five-request benchmark median 6.0 ms (first 19.6 ms); not a load test |
| NFR04 Validation and atomic transactions | Implemented | Form/service validation, nonnegative/positive DB constraints, unique line products, protected FKs, SQLite IMMEDIATE mode/timeout and conditional writes; PostgreSQL uses Django atomic transactions and conditional updates | Model/service tests, multi-line and receipt-overflow rollback, 2 concurrent tests passing in-memory and against a real SQLite file |
| NFR05 Ubuntu/Windows browser compatibility | Partially verified | Standards-based HTML/CSS and local JS; no platform-specific frontend dependencies; Windows setup documented | Selected Ubuntu Firefox rendering and transaction flows pass. **Windows browsers, actual printing and full assistive-technology coverage remain unverified** |

## Business-rule evidence

- **BR01:** Nonnegative database stock check, conditional sale deduction, positive
  quantities and supported stock/currency limits. If any line fails, every stock
  change and the transaction header/items roll back.
- **BR02:** Pending purchases add no stock. IMMEDIATE locking serializes SQLite
  writes; receipt status changes only from recorded to received; repeated or
  competing receipts cannot add stock again. Receipt and status roll back together.
- **BR03:** No transaction edit/delete routes or routed Django admin. Receipt/detail
  pages accept GET only; model save/delete guards reject completed changes.
  Products/users are deactivated. PROTECT prevents historical references being
  removed. Direct shell/SQL access is a trusted development boundary.

## Initial verification results — 2026-11-29

- `manage.py check`: no issues.
- `manage.py migrate`: both MIS migrations applied, no pending migrations.
- `manage.py makemigrations --check --dry-run`: no changes detected.
- `manage.py test --noinput`: 66 tests pass.
- `NSOS_TEST_DATABASE=test_concurrency.sqlite3 ... test mis.tests.test_concurrency`:
  both concurrent sale/receipt tests pass against disk-backed SQLite.
- Live development-server checks: `/login/`, `/static/mis/app.css` and
  `/static/mis/app.js` return HTTP 200 with correct content types.
- Seed first run creates expected records; repeated command preserves data and
  password changes. Inventory reconciles to opening + received - sold.

## Remaining validation

Windows browser rendering, actual print preview/output and full assistive-
technology interaction remain to be checked. No functional requirement is
knowingly incomplete; the scope exclusions and date/valuation definitions are
documented in the README.

## UI verification update — 2026-12-01

The subsequent UI refinement passes 71 tests. Selected Ubuntu Firefox screenshots
were inspected at 1920, 1366, 768 and 375px, extending the original visual evidence
above. NFR05 remains partially verified: Windows, actual print preview and complete
interactive/browser coverage are outstanding. See [UI refinement](UI_REFINEMENT.md)
for the current scope, changed files and manual review instructions.

## Second UI refinement evidence

The searchable sale cart and header/dashboard/login refinements pass 81 Django
tests plus 20 browser cart checks at each of four requested widths. Existing local
supplier labels were cleaned without changing transaction rows or foreign keys.
See [second UI refinement](UI_REFINEMENT_SECOND.md) for scope and verification
limits; Windows and actual printing remain unverified.

## Targeted UI corrections

The latest login/cart/history correction passes 83 tests. All three pages were
reviewed in Firefox at 1920/1366/768/375px, with layout and cart checks. See
[UI corrections](UI_CORRECTIONS.md) for the measured evidence and limitations.

## Hosted deployment preparation — 2026-12-01

Deployment configuration is prepared but no provider resources have been
created and the application has not been deployed. The full local suite passes
88 tests; production-simulated settings pass Django's deployment checks with one
informational HSTS-preload warning (preload is intentionally off for the
shared Render hostname). `collectstatic`, PostgreSQL URL/SSL configuration,
WhiteNoise static delivery, Gunicorn configuration and a simulated production
HTTP smoke check pass. No live Neon connection or Render deployment was
available, so PostgreSQL transaction behavior and provider runtime remain to be
verified in the provisioned service. See [deployment guide](DEPLOYMENT.md).
