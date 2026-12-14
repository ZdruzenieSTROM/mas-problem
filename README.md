# mas-problem
Online súťaž Máš problém?!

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
