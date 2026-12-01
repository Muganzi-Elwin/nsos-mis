# Transaction QA results

Executed in the isolated Django test database and separate live Firefox run on
2026-12-01. The automated suite contained 83 tests at that verification point;
the later full suite contains 88 tests as reported in the README. No local
production/demo database records were changed.

| Scenario | Expected | Actual | Result |
|---|---|---|---|
| Purchase recording | Buy 5 at UGX 2,000; total 10,000; stock stays 10 | Header/item total 10,000; stock 10 | PASS |
| Purchase receipt/replay | First receipt makes stock 15; replay has no effect | Stock 15, received timestamp unchanged on retry | PASS |
| Cashier cart sale | Search, add/edit/remove, review, sell 3 at 2,500 | Firefox submitted cart; total 7,500, stock 12, exactly one sale | PASS |
| Insufficient stock | Reject 13 with 12 available; no stock/sale change | Browser guard and server both reject; stock 12, count unchanged | PASS |
| Multi-product sale | Two products calculate and deduct independently | 2 books + 2 pens = 7,000; stock 10/18 | PASS |
| Receipt contents/snapshot | Number, Kampala timestamp, issuer, item, quantities and captured prices | Browser verified fields; changing price to 4,000 left prior receipt at 2,500 × 3 = 7,500 | PASS |
| Dashboard/history/reports | Totals agree with transaction ledger and date filters | Two sales 14,500; received purchase 10,000; 28 units; retail estimate 58,000; empty date range excluded records | PASS |
| Manager/Cashier/Storekeeper access | Only authorized pages/actions; CSRF enforced | Existing role/CSRF tests plus live Storekeeper direct-URL denial passed | PASS |
| Rollback/ledger consistency | No partial updates; opening + received − sold equals current stock | Existing later-line rollback test and live ledger reconciliation passed | PASS |
| Existing database preservation | No changes to db.sqlite3 | Original SHA-256 matched after live run | PASS |
| Automated regression suite | All tests pass | 83 passed | PASS |
| Django checks/migrations | Check clean; no migration drift | Check clean; no migration changes | PASS |

## Isolation and browser evidence

The live Firefox run used `.qa-runs/transactions-5el_w91v/qa.sqlite3`, created
three isolated accounts, a product with opening stock 10/reorder 4/price 2,500,
a second product and a supplier. The real Django server, browser and test database
were closed after the run. Screenshots and machine-readable scenario results are
in the ignored `.qa-runs/transactions-5el_w91v/` directory. The harness generates
a one-run random password for its temporary accounts; the QA database is not an
application account store and should not be used as a live database.

No defect was confirmed, so no business code or schema changes were required.
Regression additions are in `mis/tests/test_transaction_acceptance.py`. Browser
harness is `scripts/run_transaction_browser_qa.py`; it uses Firefox Marionette
without adding dependencies and refuses to use `db.sqlite3`.

## Remaining risk and readiness

Acceptance scenarios and existing regression checks pass. This evidence does not
cover production server configuration, backup/restore, operational monitoring,
Windows browsers, actual printer output or sustained concurrent production load.
SQLite serializes writers and can ask users to retry under contention. Deployment
is **not approved by this QA run alone**; complete deployment-specific security,
operations and backup checks first.
