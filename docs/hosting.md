# Host an EnterpriseOS pilot

The hosted build serves the dashboard and FastAPI from one HTTPS address. The browser sends requests to `/api` on that address. PostgreSQL persists the records. The [public demo](https://enterpriseos-mk.vercel.app) is independent. Use fictional data in the pilot.

## 1. Prepare a separate project

Use a personal, non-commercial Vercel Hobby project and a Neon Free database. Check the current [Hobby limits](https://vercel.com/docs/plans/hobby), [Neon plan](https://neon.com/pricing), and [Blob allowance](https://vercel.com/docs/vercel-blob/usage-and-pricing). If setup requires a paid plan, stop. These free tiers have quotas. They do not establish production availability, regulatory compliance or a service guarantee.

1. In [Vercel](https://vercel.com/new), import the EnterpriseOS repository as a **new** project. Keep the root at the repository top level, use FastAPI and select Node.js 22. The repository specifies Python 3.13. Keep the production branch on `main`. The build exports the dashboard from `web`. Do not point this project at the public demo directory.
2. Connect a dedicated Neon Free database and a **private** Vercel Blob store to Production only. Keep production credentials out of previews, pull requests and public environment variables. Use a separate project for testing. Preview mode refuses to start with production settings.
3. Set the production variables below. If the platform has already built the project, redeploy after setup. The app refuses to run without a valid host, database and distinct setup and scheduler secrets.
4. For a migration, import the verified backup into an empty database **before** the first app startup. For a fresh pilot, start with a clean database. Never put existing records into a public demo.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Neon connection URI for the dedicated database. The server selects psycopg, requires host verification with the system trust store and disables named prepared statements for the pooler. |
| `ENTERPRISEOS_HOST` | Exact lowercase production hostname without scheme, port, wildcard or path. Defaults to `VERCEL_PROJECT_PRODUCTION_URL` when available. Use the same address for login and scheduled requests. |
| `ENTERPRISEOS_SETUP_KEY` | One random URL-safe value of 32 to 80 characters for the first owner. Keep it in a password manager. It cannot create a second owner after registration. |
| `CRON_SECRET` | A different random URL-safe value of 32 to 80 characters. Vercel sends it as a bearer credential to the daily job. |
| `BLOB_READ_WRITE_TOKEN` or `BLOB_STORE_ID` | Supplied by the private Blob integration. The store ID requires Vercel OIDC. Without a connected store, backups are disabled and the daily job reports an error. |

Use a password manager to generate each secret independently. Do not paste secrets into project issues, source files, screenshots or chat. Do not set `ENTERPRISEOS_DEMO`. The hosted entry point never uses the local SQLite file or a launcher key.

## 2. Verify access and persistence

1. Visit `/api/ready` at the production address. Expect HTTP 200, status `ok`, version `1.1.0` and schema 13. Check `/api/workspace` in a signed-out browser. Expect HTTP 401.
2. Open the root address. For a fresh pilot, register the owner with the private setup code. For a restored database, use the existing owner login. Generate a new owner recovery code. Save the backup key separately.
3. Create a training company, add a sample product and invite a salesperson. Verify in a second browser that the salesperson sees only assigned records and cannot open payroll or backups.
4. Sign out, reload, sign back in and check the saved product. Deploy the same revision again and recheck it. Confirm a stale tab cannot write to a different company after switching.
5. Check Vercel runtime logs for 5xx responses, database connection failures or requests over two seconds. The application records route templates and durations for slow or failing requests. Never share raw user data in a support report.

## 3. Prove that recovery works

Open **Backups → Back up now**. Select **Verify snapshot** and check the company and product count. A successful manual backup does not confirm the scheduler. Check the next scheduled run and its new daily file separately.

Vercel Cron calls `/api/cron/backup` once daily at 20:15 UTC (01:45 India time the next day, subject to scheduling delays). The app checks authorization, serializes the job with a PostgreSQL transaction lock and skips a duplicate daily copy. Every upload uses private access. The service reads the bytes back before rotating older daily copies. It keeps seven daily pairs and up to five manual pairs, with a 50 MB ceiling per encrypted snapshot. Free-tier storage is shared with other projects. Check remaining capacity regularly.

Download the matching `.eos` and `.sha256` files from the private store without renaming either. Retain an independent copy and the original backup key separately. A database administrator with access to the live database can also access its backup key. Live records, temporary staging files and recovered local databases are not encrypted by the app.

For offline inspection, place the pair under `.runtime/backups` on a trusted local installation and run `python -m backend.recovery NAME.eos`, replacing the filename. The command prompts for the backup key and writes a separate verified SQLite file. Protect that file.

## 4. Move a Windows installation or restore a cloud workspace

Stop writes and make a current encrypted snapshot. Check it with the original installation first. Use a fresh PostgreSQL database with a dedicated empty schema, and keep the old database available. This command imports a copy and cannot overwrite a populated schema.

```powershell
python -m pip install -r requirements-postgres.txt
python -m backend.transfer .runtime/backups/NAME.eos --import-into-empty-schema
```

Replace `NAME.eos` with the actual filename. The command prompts privately for the **direct**, unpooled PostgreSQL URL and the original backup key. It also accepts the URL via `DATABASE_URL_UNPOOLED`. Keep the matching checksum beside the encrypted file. The importer verifies the copy, migrates a temporary database, then installs the schema and imports the business tables in one transaction. It checks row counts and rolls back on a mismatch.

Review inventory, outstanding invoices and payroll before switching the hosted deployment to the new target. Existing passwords still work. Sessions, pending activation codes, owner recovery codes and the previous backup key do not transfer. Regenerate invitations and recovery credentials. Create a new backup immediately and verify it. Keep the old backup key for older files.

If checks fail, stop writes and reconnect the previous deployment to its original database. Do not run an older release against an upgraded schema. Reconcile any new writes before switching databases again.
