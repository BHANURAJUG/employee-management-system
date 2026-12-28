# Workforce (core version)
    pip install -r requirements.txt
    python get_vendor.py
    uvicorn app:app --reload      # open http://localhost:8000
    pytest
First run needs environment variables:
    export SECRET_KEY=$(openssl rand -hex 32)
    export ADMIN_EMAIL=you@company.com ADMIN_PASSWORD='a long unique passphrase'
For sample data on your own machine only, set DEMO_PASSWORD instead of the ADMIN variables (users asha, ravi, meera, john @demo.com).
Delete any ems.db from the earlier version first.

PostgreSQL: DATABASE_URL=postgresql+psycopg://user:pass@host:5432/ems
Deploy behind HTTPS with one worker (login limits are held in memory). Behind a proxy, configure uvicorn --forwarded-allow-ips.
Still needed for real data: MFA, database migrations, encrypted backups, dependency scanning, an independent security review.

Schema: see the model classes at the top of app.py. React is served from static/vendor.

Not built yet: documents, promotion/transfer history, holidays, late/early rules, projects, task approval,
allowances/bonuses, PDF payslips, Excel/PDF export, notifications, targets, trends, turnover, forecasting, AI summaries.
