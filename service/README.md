# nantex compile service

The LaTeX compiler behind nantex: TeX Live in a container on AWS Lambda, behind API Gateway.
It is the CLI's default API. None of this is in the `nantex` package on PyPI.

## API

`POST /builds/sync`:

```json
{
  "compiler": "pdflatex",
  "resources": [
    {"main": true, "content": "\\documentclass{article}..."},
    {"path": "sections/intro.tex", "content": "..."}
  ]
}
```

It answers `201` with the PDF. When LaTeX fails it answers `400` with the log in
`log_files["__main_document__.log"]`; every other refusal has a `message`.

## Run it locally

```bash
docker build -t nantex-compiler service
docker run --rm -p 8080:8080 --entrypoint /opt/python.sh nantex-compiler -m nantex_service.local
python3 service/smoke.py http://localhost:8080/builds/sync
nantex main.tex --api http://localhost:8080/builds/sync
```

## Limits

| Limit | Value | Answer |
|---|---|---|
| Per user | 50 a minute, 200 a day | `429` with `Retry-After` |
| Everyone | 1,000 a day | `503` with `Retry-After` |
| Compile time | 25 seconds | `400` |
| Request, PDF | 4 MB each | `413`, `400` |

A user is an IP address (a /64 for IPv6). Windows are fixed, in UTC. The first two rows are
`limits` in `infra/variables.tf`; change them with `terraform apply`. Whoever sends the owner
key skips the per-user limits, not the total.

## Metrics

One JSON line per request in the `/aws/lambda/nantex-compiler` log group, kept 90 days: outcome,
document type (`resume`, `report` or `other`), engine, pages, sizes, timings, CLI version, and a
user id that changes every day. Never document text, file names or IP addresses. The type is a
guess from the document class and section headings.

Saved queries are under **CloudWatch → Logs Insights → Saved queries → nantex**.

## Updating TeX Live

Change the digest in the `Dockerfile`. New package versions can move text slightly, so compare
page counts and line positions of a few real resumes before merging.

## First deployment

Needs the AWS `personal` profile, the `hostinger` CLI signed in, and an HCP Terraform
workspace in local execution mode.

```bash
export TF_CLOUD_ORGANIZATION=nandex TF_WORKSPACE=nantex-prod
export TF_VAR_budget_email=<you> GITHUB_TOKEN=$(gh auth token)
terraform -chdir=infra init
terraform -chdir=infra apply -target=aws_ecr_repository.compiler -target=aws_acm_certificate.compiler
```

1. Add the `certificate_record` output as a CNAME. `--overwrite=false` only adds; names are
   relative to the zone:
   ```bash
   hostinger dns records update nandish.online --overwrite=false \
     --zone '[{"name":"<name>","type":"CNAME","ttl":300,"records":[{"content":"<value>"}]}]'
   ```
2. Push the first image, from an arm64 machine:
   ```bash
   repo=$(terraform -chdir=infra output -raw repository_url)
   aws ecr get-login-password --profile personal --region ap-southeast-2 | docker login --username AWS --password-stdin "${repo%%/*}"
   docker build --platform linux/arm64 --provenance=false -t "$repo:bootstrap" service && docker push "$repo:bootstrap"
   ```
3. `terraform -chdir=infra apply`, then add `tex` as a CNAME to the `domain_record` output. This
   also sets the repository variable that turns on deploys: from then on, merging a change to
   `service/` ships it.
4. `python3 service/smoke.py https://tex.nandish.online/builds/sync`

To skip the per-user limits, set `NANTEX_API=https://tex.nandish.online/builds/sync` and
`NANTEX_API_KEY` to `terraform -chdir=infra output -raw owner_key`. The key is only sent to the
address in `NANTEX_API`, so set both.
