# AGENTS

## Workspace summary
- This repository is a Django 6.0 prototype for AI access governance workflows.
- Main apps: accounts, access_requests, teams.
- UI is server-rendered templates with HTMX partial updates.

## Start here
- Project overview and quick start: [README.md](README.md)
- Django settings and app registration: [governance/settings.py](governance/settings.py)
- Root URL routing: [governance/urls.py](governance/urls.py)
- Request workflow domain model: [access_requests/models.py](access_requests/models.py)
- Request workflow views: [access_requests/views.py](access_requests/views.py)
- Auth and SSO flow: [accounts/views.py](accounts/views.py), [accounts/msal_helper.py](accounts/msal_helper.py)
- Teams meeting integration: [teams/views.py](teams/views.py), [teams/graph_helper.py](teams/graph_helper.py)

## Run and validate
- Create and activate virtual environment:
	- Windows PowerShell: .venv\Scripts\Activate.ps1
- Install dependencies: python -m pip install -r requirements.txt
- Apply migrations: python manage.py migrate
- Run dev server: python manage.py runserver
- Run tests: python manage.py test

## Critical project convention
- The Django app package is named access_requests, but its AppConfig label is requests.
- Keep this as-is in [access_requests/apps.py](access_requests/apps.py).
- Reason: this avoids import shadowing of the third-party requests package while preserving existing DB table names, migration labels, URL namespace, and reverse lookups.
- Do not rename app labels, migration app labels, or URL namespace unless explicitly asked and prepared for a data migration.

## Architecture notes for agents
- accounts
	- Login/profile/user admin pages.
	- Azure AD SSO callback and token flow.
	- Custom email authentication backend in [accounts/backends.py](accounts/backends.py).
- access_requests
	- Core request lifecycle: submitted, clarify, approved, denied.
	- Request form uses inline formsets for proposed users.
	- Dashboard and table filtering use HTMX partial rendering.
- teams
	- Scheduling and availability endpoints.
	- Microsoft Graph calls depend on valid Azure tokens.

## HTMX and template behavior
- When changing dashboard/filter/scheduling flows, check both full-page and HTMX partial responses.
- Keep request partial templates in templates/requests and teams partial templates in templates/teams aligned with their views.
- Base layout, theme, and global frontend hooks live in [templates/base.html](templates/base.html), [static/css/theme.css](static/css/theme.css), and [static/js/app.js](static/js/app.js).

## Secrets and environment
- Copy [.env.example](.env.example) to .env for local config.
- Azure login should degrade gracefully when Azure variables are unset; preserve this behavior.
- Never commit secrets from .env or note files.

## Do not edit
- Generated runtime artifacts: [support.js](support.js), [support.txt](support.txt).

## Safe change strategy
- Keep edits localized to the relevant app and template subtree.
- Prefer small patches over broad refactors.
- If touching auth, request status transitions, or Teams scheduling, run targeted manual checks plus python manage.py test.

## Common failure modes
- Azure or Teams issues are often environment-related first: verify .env values and token acquisition flow before refactoring app logic.
- If imports unexpectedly fail around HTTP clients, re-check package/module naming collisions before changing dependency code.
- For HTMX regressions, verify both full-page and partial template responses for the same endpoint.
