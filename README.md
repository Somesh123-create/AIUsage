# AI Access Governance Django Prototype

This workspace contains a lightweight Django project bootstrapped to support an AI tool access request workflow.

## What was created
- `governance/` Django project
- `accounts/` app for authentication and employee profile metadata
- `requests/` app for AI access requests, review workflow, and request detail pages
- `teams/` app placeholder for Teams meeting scheduling UI
- Basic templates under `templates/`
- `requirements.txt` for Django 6.0

## How to run
1. Activate the virtual environment:
   - Windows: `.venv\Scripts\activate`
2. Install dependencies:
   - `python -m pip install -r requirements.txt`
3. Run migrations:
   - `python manage.py migrate`
4. Start the development server:
   - `python manage.py runserver`

## Notes
- The prototype uses Django's built-in auth and a simple request workflow.
- Microsoft Teams integration is not implemented; the `teams` app currently contains a placeholder page.
- No analytics or external auth (Azure SSO) are included yet.
