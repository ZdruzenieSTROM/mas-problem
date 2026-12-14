# mas-problem
Online súťaž Máš problém?!

## Runtime and dependency updates

Use CPython 3.15 and Django 6.1.4.
The supported Python series is recorded in `.python-version`.

Create a fresh environment when switching Python versions:

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
```

Direct dependencies live in `requirements.in`; `requirements.txt` pins their
complete dependency graph. Refresh the generated file with
[uv](https://docs.astral.sh/uv/):

```sh
uv pip compile --universal --python-version 3.15 requirements.in -o requirements.txt
```

Development tools are kept out of deployment installs. Install them with
`python -m pip install -r requirements-dev.txt`. After updating runtime pins,
refresh the development lock as well:

```sh
uv pip compile --universal --python-version 3.15 requirements-dev.in -o requirements-dev.txt
```

The unused `nose`/`django-nose` dependencies were removed; tests use Django's
standard test runner.

CI supplies dummy environment values for `DJANGO_SECRET_KEY` and
`FAKTURY_API_KEY` and uses an in-memory email backend.

Run isolated checks with `DJANGO_SETTINGS_MODULE=mas_problem.settings_ci`
(and the dummy secret environment variables shown in `.github/workflows/ci.yaml`
where required). This selects an in-memory SQLite database and in-memory email,
and collects static files under the system temporary directory:

```sh
export DJANGO_SETTINGS_MODULE=mas_problem.settings_ci
export DJANGO_SECRET_KEY=ci-only-not-for-deployment
export FAKTURY_API_KEY=ci-only-not-for-deployment
python manage.py check
python manage.py migrate --noinput
python manage.py test --noinput
python manage.py collectstatic --noinput
```

The CI workflow installs the pinned dependencies and runs these checks on Python
3.15. Local validation covered clean per-project environments, migrations, tests,
and static collection.

Email confirmation now uses allauth's public `EmailAddress.send_confirmation()`
API, and allauth's required account middleware and current settings are enabled.
PDF certificate uploads use maintained `pypdf` in place of `PyPDF2`; the upload
regression test verifies that an individual certificate page is saved and readable.

The deployment image uses `python:3.15-trixie` and starts Gunicorn. CI builds
the deployment image on Linux.

## Deployment

Django uses `mas_problem.settings` for local runs and deployments.
Local runs write email to `emails/` and use a development signing key by
default. Set `DJANGO_SECRET_KEY` in the environment to retain an existing key.
Deployed environments require that variable and load their public settings
from the YAML file mounted by strom-infra. Set `FAKTURY_API_KEY` to use the
invoicing integration locally. Deployed environments require a Faktury key.
The deployed test environment sends invoice requests with `apitest=1`.

Run **Deploy via strom-infra** on `master` to publish the Docker image to GHCR,
commit its source-SHA tag to the infrastructure repository, and dispatch deployment.
Set the `STROM_INFRA_DEPLOY_APP_CLIENT_ID` Actions variable and the
`STROM_INFRA_DEPLOY_APP_PRIVATE_KEY` Actions secret in this repository. Server
configuration, Django secrets, and first-cutover instructions are in
[strom-infra](https://github.com/ZdruzenieSTROM/strom-infra/blob/master/deploy/README.md).

Run **Deploy Máš problém test via strom-infra** to promote to the separate test environment.
