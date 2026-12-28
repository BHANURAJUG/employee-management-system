# Employee Management System

A web app for attendance, leave, tasks and basic payroll, with role-based access.

![Dashboard](dashboard.png)

## Features
- Roles: Admin, HR, Manager, Employee
- Check-in/out, leave approval, task tracking
- Payroll with overtime, CSV export, dashboard
- Password hashing, login rate limiting, audit log

## Tech Stack
Python, FastAPI, SQLAlchemy, SQLite/PostgreSQL, React

## Run Locally (Windows PowerShell)

py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python get_vendor.py
$env:SECRET_KEY = .venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
$env:DEMO_PASSWORD = "choose-12-plus-characters"
.venv\Scripts\python -m uvicorn app:app

Open http://localhost:8000 and sign in as asha@demo.com with your demo password.

## Planned
PDF/Excel reports, notifications, two-factor login, forecasting
