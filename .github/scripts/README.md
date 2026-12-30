# Rooms OS ledger alerts

These scripts write failed workflows and missed or stale schedules to
`public.rooms_os_alert_events`. Rooms OS NOW reads that table through
`public.rooms_os_alert_feed_v`.

The database URL is read only from the repository secret name
`ROOMS_OS_DATABASE_URL`. If that secret is absent, delivery fails closed.
The connection always uses TLS with certificate verification. Connection URL
`ssl`, `sslmode`, `sslcert`, `sslkey`, `sslrootcert` and `uselibpqcompat`
options are removed before the URL is passed to pg.

GitHub Issues stay disabled. These scripts do not open or comment on an Issue.

Offline checks:

```sh
node --test .github/scripts/record-workflow-alert.test.mjs
node --test .github/scripts/schedule-expectations.test.mjs
```
