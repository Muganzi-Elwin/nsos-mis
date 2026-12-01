# NSOS Management Information System

**Business:** Nansana Stationery & Office Supplies (**NSOS**)

The NSOS Management Information System is a Django application for managing
stationery inventory, purchasing, sales and operational reports. It addresses
the case-study need for consistent stock records, controlled goods receipt and
traceable sales in a small retail business.

This is an academic case study for Bugema University. Seeded suppliers, products
and transactions are illustrative records; they do not represent verified
business contacts, fieldwork or current trading data.

## Objectives

- Maintain searchable product and supplier records.
- Reconcile inventory through recorded purchases and completed sales.
- Enforce role-based access for managers, cashiers and storekeepers.
- Provide printable receipts, low-stock information and date-filtered reports.

## Features

- Product, category and supplier management.
- Multi-line purchases; stock increases only after a confirmed full receipt.
- Multi-product sales with server-validated prices, totals and stock deductions.
- Immutable transaction history, printable receipts and price snapshots.
- Manager dashboard, low-stock view, sales summaries, best sellers and purchase
  reports.
- Role-specific access using Django Users, Groups and Permissions.

See [implementation status](docs/IMPLEMENTATION_STATUS.md) for requirement and
test evidence.

## Technology and architecture

- Python 3.12 and Django 5.2.
- Django templates, local CSS and lightweight local JavaScript; no frontend
  framework or CDN is required.
- SQLite for local development and tests; PostgreSQL for hosted deployment.
- Django ORM and built-in authentication, Groups and Permissions.
- WhiteNoise for production static files and Gunicorn as the WSGI server.

This is a layered Django monolith. `config/` contains settings and URL
configuration. `mis/` contains models, forms, views, role permissions and
reports. `mis/services.py` is the transactional boundary for stock changes.
Templates and local assets are in `templates/` and `static/`.

## Installation and local use

Create a virtual environment and install dependencies:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python manage.py migrate
```

The repository does not include the local SQLite database. To load illustrative
records into a fresh database, supply a unique local-only password without
placing it in shell history:

```bash
read -s -p 'Local sample account password: ' NSOS_DEMO_PASSWORD; export NSOS_DEMO_PASSWORD; echo
.venv/bin/python manage.py seed_demo
unset NSOS_DEMO_PASSWORD
```

The command creates manager, cashier and storekeeper accounts, sample products,
suppliers, purchases and sales. It does not reset existing accounts or
transactions. On repeat runs it leaves seeded transactions intact; it refuses
partial username conflicts and existing business data without all three demo
accounts.
The sample password is local only; never reuse it in a hosted deployment.

Start the development server:

```bash
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Open http://127.0.0.1:8000/. Local development uses SQLite and serves local
assets. The development secret key is ephemeral unless `DJANGO_SECRET_KEY` is
set; production requires a stable environment-supplied key. See
[deployment instructions](docs/DEPLOYMENT.md) for Render and Neon setup.

## User roles

| Role | Main access |
| --- | --- |
| Manager | Products, categories, suppliers, purchasing, sales, users and reports |
| Cashier | Product inventory, new sales, own sales and receipts |
| Storekeeper | Product inventory and low-stock information |

Managers create or update staff accounts through **Users & roles**. For an
empty hosted database, `python manage.py create_demo_users` creates only missing
role accounts using separate environment-supplied passwords.

## Testing and quality checks

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test --noinput
```

The current automated suite contains 88 tests. It covers model constraints,
roles and permissions, purchases, sale totals, stock consistency, concurrency,
receipts, reporting and repeated seeding. An additional disk-backed SQLite
concurrency run can use a disposable file:

```bash
NSOS_TEST_DATABASE=/tmp/nsos-concurrency.sqlite3 \
  .venv/bin/python manage.py test mis.tests.test_concurrency --noinput
```

Tests create and remove their own test database. Do not set `NSOS_TEST_DATABASE`
to `db.sqlite3` or another database containing records.

## Deployment

The repository includes `render.yaml`, `build.sh` and `start.sh`. The build
installs pinned packages and collects static assets; startup applies migrations
and launches Gunicorn. Configure Neon PostgreSQL through `DATABASE_URL`, and set
the production secret and host/origin variables in Render. Follow
[the deployment guide](docs/DEPLOYMENT.md) before launching a hosted service.

## Scope and limitations

Stock changes are atomic and can never reduce inventory below zero. A purchase
affects stock only once, after receipt; completed sales and received purchases
cannot be edited through the normal interface. SQLite serializes writers and may
ask a user to retry under contention. Refunds, returns, partial receipts, stock
adjustments and transaction editing are outside the current scope.

PostgreSQL settings, static collection and Gunicorn startup have been checked
locally, but no live Neon database or Render service has been provisioned. Verify
hosted database behavior, backups and operational settings before production use.
