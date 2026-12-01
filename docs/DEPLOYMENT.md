# Render and Neon deployment

This guide describes deployment of the Django application to Render with a Neon
PostgreSQL database. Seeded suppliers and transactions are illustrative
case-study data, not verified business records.

## 1. Prepare the GitHub repository

1. Review `git status` and the staged file list before pushing.
2. Confirm `.env`, `db.sqlite3`, `staticfiles/`, `.venv/`, `.qa-runs/` and
   `.ui-review/` remain ignored. Commit `.env.example`, never a populated `.env`.
3. Create a private GitHub repository if the case-study records should not be
   public. Add the remote and push the reviewed branch using your normal GitHub
   authentication. This repository does not create the remote automatically.
4. Do not reuse a local demo password or development signing key in the hosted
   service. Generate a distinct Render `DJANGO_SECRET_KEY` or let the Blueprint
   generate one.

## 2. Create the Neon database

1. Create a Neon project and database in the region closest to the Render service.
2. Copy the pooled or direct PostgreSQL connection URI from Neon, including its
   SSL requirements. Keep it private. Do not put it in Git or a ticket.
3. If using Neon connection pooling, use its pooled connection URI. Django keeps
   each connection for up to 600 seconds; the database URL is never logged.
4. Back up or export any existing data before importing it. The Render service
   will migrate its own new database and will not access the local `db.sqlite3`.

## 3. Create the Render web service

1. In Render, create a Blueprint instance from the GitHub repository and review
   `render.yaml`. It defines one Python web service and does not create a Neon
   database or a persistent disk.
2. Set `DATABASE_URL` to the Neon connection URI in the Render environment.
   Leave it secret and avoid printing it in build logs.
3. Render generates `DJANGO_SECRET_KEY`. The service sets `DJANGO_ENV=production`
   and `DJANGO_DEBUG=0`. Render's `RENDER_EXTERNAL_HOSTNAME` is used for the
   allowed host and HTTPS CSRF origin. Add any custom hostname to `ALLOWED_HOSTS`
   and its `https://` origin to `CSRF_TRUSTED_ORIGINS` as comma-separated values.
4. Confirm the configured commands:

   - Build: `bash build.sh` (installs pinned dependencies and runs collectstatic)
   - Start: `bash start.sh` (runs noninteractive migrations, then Gunicorn)

5. Deploy only after reviewing the service's environment and build output.
   HTTPS terminates at Render's proxy; Django trusts the forwarded HTTPS scheme,
   redirects HTTP to HTTPS, and uses secure session/CSRF cookies.

## Environment variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `DJANGO_ENV` | Hosted | Set to `production`; enables production safeguards. |
| `DJANGO_DEBUG` | Hosted | Set to `0`; keep debug pages disabled. |
| `DJANGO_SECRET_KEY` | Hosted | Unique stable signing key; never reuse local key. |
| `DATABASE_URL` | Hosted | Neon PostgreSQL URI with SSL. |
| `ALLOWED_HOSTS` | Optional | Comma-separated additional hostnames; Render hostname is inferred. |
| `CSRF_TRUSTED_ORIGINS` | Optional | Comma-separated full origins, including `https://`. |
| `DJANGO_LOG_LEVEL` | Optional | Console log threshold; defaults to `INFO`. |
| `SECURE_HSTS_SECONDS` | Optional | HSTS duration, defaults to one year. |
| `NSOS_MANAGER_PASSWORD` | One-time account setup | Password for a newly created manager user. |
| `NSOS_CASHIER_PASSWORD` | One-time account setup | Password for a newly created cashier user. |
| `NSOS_STOREKEEPER_PASSWORD` | One-time account setup | Password for a newly created storekeeper user. |
| `NSOS_DEMO_PASSWORD` | Optional sample seeding | Shared password for the three accounts created by `seed_demo`; use only for isolated case-study data. |

`.env.example` contains placeholders only. Local development can copy it to
`.env`, but this project intentionally does not load environment files
automatically; export values in the shell or use the host's secret manager.

## Migrations, initial accounts and sample data

The start script runs `python manage.py migrate --noinput` before Gunicorn on
each service start. It is noninteractive and leaves existing rows intact. Check
the Render logs for migration errors before inviting users.

Use Render's one-off shell or console to create the role accounts. Set each
password variable through the provider's secure environment editor, then run:

```bash
python manage.py create_demo_users
```

The command creates only missing `manager`, `cashier` and `storekeeper` users,
assigns their existing Django role groups, and never resets an existing
password. If a same-named account has the wrong role, setup stops without
changing it. Remove the three temporary password environment values from the
service immediately after successful account creation. Use the normal Users &
roles screens to change account credentials later.

To load the small illustrative catalog and transactions into a completely fresh
database, set `NSOS_DEMO_PASSWORD` temporarily and run
`python manage.py seed_demo --date YYYY-MM-DD`. Keep that credential private, remove it afterward,
and do not run the seed against an existing business database. The command
refuses existing transaction/catalog data and only seeds one time. Running
`create_demo_users` first is also supported; it leaves account passwords alone.
For an empty hosted instance without sample transactions, create just the three
users and enter real business records through the application.

## Static files

`build.sh` runs `collectstatic`; WhiteNoise serves the resulting manifest-backed,
compressed CSS and JavaScript from `STATIC_ROOT`. The hosted service does not use
`runserver`, `--insecure`, an external CDN or a persistent static disk. A missing
static asset usually means the build failed or a template references a file
that is not in an app/static directory or the project `static/` directory.

## Verify the hosted service

1. Open the HTTPS `/login/` page. Confirm CSS and JavaScript load and there is no
   redirect loop or mixed content.
2. Sign in separately as each role. Verify manager access to management/report
   pages, cashier access to inventory and their own sales, and storekeeper
   access to inventory and low-stock information.
3. Verify a purchase does not change inventory until receipt; verify a sale
   stores a receipt and atomically deducts stock. Do not use the production demo
   users for destructive or load tests.
4. Check Render logs for successful health checks, migrations and Gunicorn
   startup. Logging is console-based and excludes environment values.
5. Test `python manage.py check --deploy` against the configured service
   environment during a maintenance window or from a secure local shell with
   equivalent environment values. Do not print secrets when doing so.

## Backups and recovery

Use Neon-supported restore points/branching or `pg_dump` from a secure machine.
Store backups encrypted outside the application repository and restrict access.
For a manual export, use the Neon URI from a secret store without echoing it,
then run `pg_dump "$DATABASE_URL" --format=custom --file=/secure/backup/path/nsos-backup.dump`.
Protect and remove the dump after securely transferring it. Restore into a new
database first with `pg_restore`; verify record counts and application workflows
before changing the service's `DATABASE_URL`. Practice restores before relying
on them. This project does not automate backup retention.

## Troubleshooting

- **Application exits at startup:** confirm `DJANGO_ENV=production`, a generated
  `DJANGO_SECRET_KEY`, `DATABASE_URL`, and `ALLOWED_HOSTS`/Render hostname.
- **Database connection/TLS failure:** re-copy the Neon URI into Render's secret
  setting, use the correct pooled/direct URI and ensure SSL is enabled. Do not
  paste the URI into logs or chat.
- **CSRF 403 on login:** use the HTTPS origin and include the exact origin in
  `CSRF_TRUSTED_ORIGINS`; check the Render hostname and trusted proxy setting.
- **Static 404 or manifest error:** inspect `collectstatic` output, then redeploy
  after correcting a missing local static asset reference.
- **Migration error:** inspect the non-secret traceback in Render logs, verify
  database connectivity, and resolve the migration issue before retrying. Do
  not manually alter production tables to bypass migration state.
- **Login session disappears:** confirm that the stable Render secret is set
  and has not been regenerated between deploys; confirm HTTPS secure cookies.
