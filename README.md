# BioAide clinic system

Software for BioAide Speech & Hearing Services, New Delhi: leads, patient records, billing,
inventory, reminders, reports, and a consumer website with patient spare-part ordering.

- **Front end:** React (Vite, TypeScript) in `frontend/`
- **Back end:** Python FastAPI in `backend/`
- **Database:** PostgreSQL
- **Hosting target:** AWS (app in Docker on one EC2 server, database on RDS, files on S3)

## What works today (stage 1)

- Office login at `/backoffice`, reached from the "Office login" button on the home page.
- Users: the main administrator adds office users and chooses which of the six modules each can open.
- Leads: record, search, filter, follow up by WhatsApp, email or call, and convert to a patient.
- Patients: automatic patient ID, personal details, devices (product code, box bar code, device
  serial number, warranty and next service date), visits, cochlear implant case details, and
  uploaded test reports.

## Build stages

| Stage | Contents | Status |
| --- | --- | --- |
| 1 | Logins, users and module access, leads and patients | Done |
| 2 | Billing, quotations and inventory | Next |
| 3 | Reminders and reports | Planned |
| 4 | Consumer website and patient spare-part ordering (Razorpay) | Planned |
| 5 | Excel import | Planned |

AWS deployment: [deploy/aws/LIVE.md](deploy/aws/LIVE.md) for live clinic use (database on Amazon RDS, https),
or [deploy/aws/README.md](deploy/aws/README.md) for the low-cost test setup.

## Run it on your own machine

You need Docker.

```bash
cp .env.example .env      # then fill in every value in .env
docker compose up --build
```

Open http://localhost:8080 and press **Office login**. Log in with the `ADMIN_EMAIL` and
`ADMIN_PASSWORD` you set in `.env`.

## Work on the code

Back end (uses a local SQLite file when `DATABASE_URL` is not set):

```bash
cd backend
pip install -r requirements-dev.txt
pytest                         # automated tests
uvicorn app.main:app --reload  # http://localhost:8000/docs lists every API call
```

The development login is `admin@example.com` / `change-me-now`. The back end refuses to start
against PostgreSQL until `SECRET_KEY` and `ADMIN_PASSWORD` are set to real values.

Front end:

```bash
cd frontend
npm install
npm run dev                    # http://localhost:5173, forwards /api to the back end
```

## Notes for later stages

- Database tables are created automatically at start-up. Versioned database migrations (Alembic)
  will be added in stage 2, before any live data exists.
- Uploaded reports go to the server's disk unless `S3_BUCKET` is set.
- WhatsApp messages open in the clinic's own WhatsApp for staff to send. Automatic sending through
  WhatsApp for Business is a later addition.
