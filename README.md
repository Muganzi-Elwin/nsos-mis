# NSOS Management Information System

The NSOS Management Information System is a Django application for **Nansana
Stationery & Office Supplies (NSOS)**. It supports stock control, purchasing,
sales and operational reporting for a small retail business.

**Live application:** [nsos-mis.onrender.com](https://nsos-mis.onrender.com)

This is an academic case study for Bugema University. Seeded suppliers, products
and transactions are illustrative records, not verified business contacts or
current trading data. The examination report, User Manual, Technical
Documentation and system diagrams are maintained separately from this source
repository.

## Functional modules

| Module | Main functions |
| --- | --- |
| Inventory management | Product and category records, search, stock balances and low-stock information |
| Supplier and purchase management | Supplier records, multi-line purchases and stock updates on confirmed receipt |
| Sales management | Multi-product sales, stock validation, transaction history and printable receipts |
| Reporting and dashboard | Daily summaries, date-filtered sales and purchase reports, and best-selling products |
| User and access management | Staff accounts, authentication and role-based permissions |

## User roles

| Role | Main access |
| --- | --- |
| Manager | Products, categories, suppliers, purchasing, sales, users and reports |
| Cashier | Product inventory, new sales, own sales and receipts |
| Storekeeper | Product inventory and low-stock information |

Managers create and update staff accounts through **Users & roles**.

## Technology stack

- Python 3.12 and Django 5.2, with pinned dependencies in `requirements.txt`.
- Django templates, local CSS and JavaScript; no frontend framework or CDN.
- SQLite for local development and testing; Neon PostgreSQL for hosted use.
- Django ORM and built-in authentication, Groups and Permissions.
- Gunicorn and WhiteNoise for production serving and static files.
- Render hosting, configured through `render.yaml`, `build.sh` and `start.sh`.

`config/` contains project settings and routing. `mis/` contains application
logic, database migrations, management commands and automated tests. Templates
and assets are in `templates/` and `static/`; `scripts/` contains supporting
browser checks and local review tools.

## Local installation

The following commands use Bash and Python 3.12:

```bash
git clone https://github.com/Muganzi-Elwin/nsos-mis.git
cd nsos-mis
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

# Use local SQLite and development settings in this shell.
export DATABASE_URL='' DJANGO_ENV=development DJANGO_DEBUG=1 RENDER=false
unset DJANGO_SECRET_KEY RENDER_EXTERNAL_HOSTNAME NSOS_TEST_DATABASE

.venv/bin/python manage.py migrate
```

Migrations create the local `db.sqlite3` database, which is excluded from Git.
Development uses an ephemeral signing key unless `DJANGO_SECRET_KEY` is supplied.
`.env.example` documents the environment variables; the application does not
automatically load `.env` files.

### Local demonstration data

In the same shell, supply a unique local password interactively and seed a fresh
database:

```bash
read -r -s -p 'Local sample account password: ' NSOS_DEMO_PASSWORD
echo
export NSOS_DEMO_PASSWORD
.venv/bin/python manage.py seed_demo
unset NSOS_DEMO_PASSWORD
```

This creates the `manager`, `cashier` and `storekeeper` accounts, together with
sample products, suppliers, purchases and sales. The password must meet Django's
validation rules and must not be reused for hosted accounts. Repeat runs preserve
existing passwords and transactions; partial account conflicts or existing
business data without all three demonstration accounts stop the command.

### Application startup

```bash
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Open [localhost:8000](http://127.0.0.1:8000/) and sign in using a local account.

## Testing

Run the system checks, migration-drift check and complete regression suite with
local settings:

```bash
(
  export DATABASE_URL='' DJANGO_ENV=development DJANGO_DEBUG=1 RENDER=false
  export DJANGO_SETTINGS_MODULE=config.settings
  unset DJANGO_SECRET_KEY RENDER_EXTERNAL_HOSTNAME NSOS_TEST_DATABASE
  .venv/bin/python manage.py check
  .venv/bin/python manage.py makemigrations --check --dry-run
  .venv/bin/python manage.py test --noinput
)
```

The suite covers permissions, authentication, purchases, sales, stock consistency,
concurrency, receipts, reporting, seeding and login controls. Django uses a
separate test database; the default SQLite test database is in memory. For tests
against a temporary SQLite file, set `NSOS_TEST_DATABASE` to a new disposable
path, never an existing database containing records. Optional browser checks in
`scripts/` require Firefox and write evidence to ignored local directories.

## Production deployment

The application is deployed on Render at the live URL above. To deploy a separate
instance, connect the repository using the included Render Blueprint and provide
the Neon `DATABASE_URL` through Render's secret environment settings. The
Blueprint generates `DJANGO_SECRET_KEY` and sets production mode with debugging
disabled. Use a distinct stable signing key for each hosted instance.

For a different service hostname, configure `ALLOWED_HOSTS` and
`CSRF_TRUSTED_ORIGINS` to match its HTTPS address; the Render hostname is also
recognised automatically. The build installs dependencies and collects static
files. Startup applies migrations and launches Gunicorn, with WhiteNoise serving
static assets.

For initial role accounts on a fresh hosted database, temporarily supply separate
`NSOS_MANAGER_PASSWORD`, `NSOS_CASHIER_PASSWORD` and `NSOS_STOREKEEPER_PASSWORD`
values through Render, then run `python manage.py create_demo_users` in the
service shell. This creates missing accounts without resetting existing
passwords. Remove those temporary environment values afterwards. Keep credentials,
database exports and populated environment files outside Git, and arrange
database backups separately.

## Scope and limitations

Stock changes are atomic and enforce non-negative balances. Purchases increase
stock only once, on full receipt. Completed sales and received purchases cannot
be edited through the normal interface. SQLite serialises writers and may ask a
user to retry under contention.

Refunds, returns, partial receipts, manual stock adjustments and transaction
editing are outside the current scope. Automated tests run locally against
SQLite; they do not establish PostgreSQL load capacity or backup recovery.
Full browser, printing and accessibility coverage remains outside the automated
suite.
