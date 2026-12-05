# Postgres in Docker — Mental Model & Notes

Notes from working with the `db` service in `compose.yml` (`postgres:18`, host port `5433`,
volume `postgres_data:/var/lib/postgresql`). Written to fix the specific confusions hit
along the way, in the order they came up.

---

## 1. The one-sentence core

A **server** is a running `postgres` process **plus its data directory (volume)**.
It is **not** defined by credentials and **not** defined by the port. Credentials live
*inside* the data directory. A container is just the wrapper that runs the process over
that data.

> Analogy: the **volume/data directory is the apartment**. The **username/password is the
> name on the mailbox**. Writing the same name on a different mailbox does not move you into
> someone else's apartment.

---

## 2. The three layers (keep these separate)

| Layer | What it is | Scope | Created by |
|---|---|---|---|
| **Server** | running process + data dir (volume) | one volume = one server's data | the container / `initdb` |
| **Role (user)** | an account, with a password | **server-wide** (visible in every DB) | `POSTGRES_USER` once, then `CREATE ROLE` |
| **Database** | a namespace of tables/schemas | lives inside one server | `POSTGRES_DB` once, then `CREATE DATABASE` |

Key consequences:

- **Passwords belong to roles, not databases.** "Give a DB a password" really means
  "create a role with that password and let it own/access the DB."
- One server can hold **many roles** and **many databases**.
- A role can see/enter a database only if it is granted access (superusers bypass this).

---

## 3. What `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` actually do

These are **bootstrap instructions**, read by the Docker entrypoint **only when the data
volume is empty (first init)**.

- `POSTGRES_USER` → creates a **superuser** role with that name.
- `POSTGRES_PASSWORD` → sets that role's password.
- `POSTGRES_DB` → creates **one extra user database**.

`POSTGRES_USER` is a **superuser**: it bypasses all permission checks, so it can access any
database, create roles, create/drop databases. That is why it can "access any db."

### Defaulting rule for `POSTGRES_DB`

| What you set | Database created at init |
|---|---|
| `POSTGRES_DB=appdb` | `appdb` |
| `POSTGRES_USER=alice` (no `POSTGRES_DB`) | **`alice`** (DB defaults to the username) |
| neither | `postgres` (just the default system DB, no extra) |

There is **never** a database-less server: `initdb` always creates `postgres`, `template0`,
`template1`. `POSTGRES_DB` just adds a convenience app DB.

➡️ You only need to `CREATE DATABASE` manually if you want a **name different from your user**
or **more than one** database.

---

## 4. "First init only" — what it precisely means

This phrase caused confusion. It does **not** mean the env var disappears or the role is
temporary. Three different lifetimes:

| Thing | Lifetime |
|---|---|
| the `POSTGRES_USER` **env var** | whole container lifetime (still in the container's environment) |
| the **role** `POSTGRES_USER` | created once at init, then persists in the volume **forever** |
| the **creation action** (role + db made from env vars) | **only** on first init (empty volume) |

So when you later run:

```bash
docker compose exec db psql -U "$POSTGRES_USER" ...
#                                 └── log in AS the existing superuser
```

you are **not re-creating** anything — you are logging in as the superuser that was created
at first init, to have permission to `CREATE ROLE` / `CREATE DATABASE` later.

Caveat: changing `POSTGRES_USER` in `.env` after init does **not** rename the existing role;
it just causes login mismatches. Add new roles via SQL instead.

---

## 5. Ports, hosts, and "which server am I hitting?"

- **Host** = which *machine* (your laptop = `localhost`).
- **Port** = which *server process* on that machine.
- **Database name + role/password** = which DB/user *inside* that server.

There is **no global "active server."** Every connection is explicit:

```
postgresql://user:password@host:port/dbname
                        └───┬───┘ └──┬──┘
                   picks server   picks database inside it
```

Same host + same port at **different times** (two projects run alternatively) = **different
servers** behind the same address. `localhost:5433` points to whichever container is currently
running. Passwords differing is a symptom of two different servers/roles, not the cause.

Reusing the same `5433` across alternating projects is fine — only one listens at a time.

### Reaching the DB from two vantage points (same server, different address)

With the mapping `"5433:5432"`:

| App / client runs on | Connect to | Why |
|---|---|---|
| your machine (host) | `localhost:5433` | host-side published port |
| inside a container | `db:5432` | Docker network service name + internal port |

`localhost:5433` and `db:5432` can be the **same server** reached differently. Your `api`
uses `db`; a GUI on the host uses `localhost:5433`.

---

## 6. Two projects, two passwords — do they share a server?

**No — not just because of passwords.** Credentials do **not** define a server. Two servers
can both have `postgres`/`postgres` and be completely different. A new container with the
same credentials **starts a new server** and merely creates a lookalike account; it does not
"connect to" your existing one.

### The `/var/lib/postgresql` trap

`/var/lib/postgresql` is the mount **target** — a path *inside* the container. It is the same
string in every Postgres compose and tells you nothing about shared storage (like `/mnt`
being the same path on different disks).

The **source** side is what matters:

```yaml
volumes:
  - postgres_data:/var/lib/postgresql
#   ^^^^^^^^^^^^^ source (real storage)      ^target (just a path)
```

`postgres_data` is a **named volume**, and Compose **scopes named volumes per project**
(prefixing with the compose project name, usually the folder name):

```
projectA → projectA_postgres_data
projectB → projectB_postgres_data
```

Two real volumes → two servers, even though both write `postgres_data:/var/lib/postgresql`.

Verify:

```bash
docker volume ls
docker inspect <container> --format '{{range .Mounts}}{{.Name}} -> {{.Destination}}{{"\n"}}{{end}}'
```

### What *would* make them the same server

Only an **identical source**:

```yaml
# same explicit host path in both projects (bind mount)
volumes:
  - /srv/shared-pgdata:/var/lib/postgresql
```

or a shared named volume:

```yaml
volumes:
  postgres_data:
    external: true
    name: shared_pg_data
```

### Same volume across containers — two hard rules

1. **Major version must match.** A `postgres:18` data dir cannot be opened by `postgres:17`
   (it refuses or demands `pg_upgrade`). Minor versions (18.1 vs 18.3) are fine.
2. **Never run two Postgres processes on the same data dir at once** → corruption. If sharing
   a volume, run one container at a time (as you already do), or better: run a single db
   container both projects point at.

---

## 7. How to actually share one server across two projects (recommended)

Run **one** db container/volume; both projects point at it. Then separate projects with
**databases + roles**, not separate servers.

```sql
-- inside the single server, run as the superuser
CREATE ROLE proj_a LOGIN PASSWORD 'pw_a';
CREATE DATABASE proj_a_db OWNER proj_a;

CREATE ROLE proj_b LOGIN PASSWORD 'pw_b';
CREATE DATABASE proj_b_db OWNER proj_b;
```

```
proj_a → postgresql://proj_a:pw_a@localhost:5433/proj_a_db
proj_b → postgresql://proj_b:pw_b@localhost:5433/proj_b_db
```

For containers reaching it: put the db on a shared Docker network (both projects attached),
or have one compose own the `db` and the other connect via `host.docker.internal:5433` /
a shared external network.

> Your commented-out `airflow-db` in `compose.yml` is the *other* legitimate pattern: a
> second, fully isolated server (own volume + creds) for separate lifecycle/version/backups.

---

## 8. Creating a test DB with its own password

Use SQL (env vars are dead after first init):

```bash
docker compose exec db psql -U "$POSTGRES_USER" -d postgres <<'SQL'
CREATE ROLE test_user LOGIN PASSWORD 'test_pw';
CREATE DATABASE test_db OWNER test_user;
SQL
```

Connect:

```
postgresql://test_user:test_pw@localhost:5433/test_db
```

If you want the **bootstrap** to create a differently named test DB, set `POSTGRES_DB` *before
the volume exists* — otherwise it does nothing. Alternative on a fresh volume: drop a `.sql`
file into `/docker-entrypoint-initdb.d/` (runs only on first init).

---

## 9. Common misconceptions (myth → reality)

| Myth | Reality |
|---|---|
| "Credentials define the server." | A server = process + data volume. Same creds ≠ same server. |
| "`POSTGRES_DB` restricts the server to one DB." | It only creates one default DB at init; server can host many. |
| "A new container with same creds connects to my old server." | It starts a **new** server and creates a lookalike role. |
| "`/var/lib/postgresql` being the same means shared storage." | It's the in-container mount target; the **source** volume decides. |
| "`postgres_data` is the same volume in every project." | Compose prefixes it per project → different real volumes. |
| "If I omit `POSTGRES_DB` there's no database." | System DBs always exist; a user DB defaults to the username. |
| "The DB has a password." | The **role** has a password; a DB is just a namespace. |
| "First init only = the role is temporary / env var gone." | The role persists forever; the env var stays; only the *creation step* is first-init-only. |
| "Same port across projects means same server." | Same port at different times = different server behind that address. |

---

## 10. Quick reference

**Connection URL anatomy**

```
postgresql://<user>:<password>@<host>:<port>/<dbname>
```

**Your current setup (`compose.yml`)**

| Item | Value / note |
|---|---|
| image | `postgres:18` → volume format is v18 (don't mount with v17) |
| host port | `5433` → `localhost:5433` from host, `db:5432` from containers |
| volume | `postgres_data:/var/lib/postgresql` (project-scoped named volume) |
| superuser | `${POSTGRES_USER}` (can access any DB) |
| healthcheck | hardcodes `-U postgres` → fails if `POSTGRES_USER` ≠ `postgres`; use `-U $POSTGRES_USER` |

**Useful commands**

```bash
# list real volumes (note the project prefix)
docker volume ls
# show a container's actual mounts
docker inspect <container> --format '{{range .Mounts}}{{.Name}} -> {{.Destination}}{{"\n"}}{{end}}'
# open psql as the bootstrap superuser
docker compose exec db psql -U "$POSTGRES_USER" -d postgres
# create db / role
docker compose exec db createdb -U "$POSTGRES_USER" test_db
# wipe ALL data and re-run first init (destroys everything)
docker compose down -v
```
