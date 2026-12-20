# Deploying AndaazAI (EC2 + Caddy + GitHub Actions)

Flow: push to `main` -> CI (ruff, pytest, docker build) -> image pushed to GHCR ->
GitHub assumes an AWS role through OIDC -> SSM runs `docker compose pull && up -d` on the
EC2 instance -> smoke test of `/api/health`. No SSH, no open port 22, no static AWS keys in GitHub.

Secrets stay on the server: `/opt/andaazai/.env`, the YouTube cookies file and the Docker volumes.
The workflow only ships `docker-compose.yml`, `Caddyfile` and the image tag.

## One-time setup (you run these; nothing here is automated)

### 1. Let the instance take SSM commands
Attach `AmazonSSMManagedInstanceCore` to the EC2 instance role (`andaazai-ec2-role`). The SSM agent
ships with Ubuntu AMIs. Check: `aws ssm describe-instance-information` lists the instance.

### 2. Let the instance pull the private image
The repo is private, so the GHCR package is private. On the server, as **root** (SSM runs as root):

    sudo docker login ghcr.io -u <github-user>      # password: a PAT with only read:packages

### 3. GitHub -> AWS trust (OIDC), once per account
    ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
    aws iam create-open-id-connect-provider \
      --url https://token.actions.githubusercontent.com \
      --client-id-list sts.amazonaws.com
    # (skip if the provider already exists)

Create the role `andaazai-github-deploy` with this trust policy (only the `production`
environment of this repo may assume it):

    {
      "Version": "2012-10-17",
      "Statement": [{
        "Effect": "Allow",
        "Principal": {"Federated": "arn:aws:iam::<ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com"},
        "Action": "sts:AssumeRoleWithWebIdentity",
        "Condition": {
          "StringEquals": {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            "token.actions.githubusercontent.com:sub": "repo:AnasFaaiz/AndaazAI:environment:production"
          }
        }
      }]
    }

and this inline permission policy (one document, one instance):

    {
      "Version": "2012-10-17",
      "Statement": [
        {"Effect": "Allow", "Action": "ssm:SendCommand",
         "Resource": [
           "arn:aws:ssm:ap-south-1::document/AWS-RunShellScript",
           "arn:aws:ec2:ap-south-1:<ACCOUNT_ID>:instance/<INSTANCE_ID>"]},
        {"Effect": "Allow",
         "Action": ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"],
         "Resource": "*"}
      ]
    }

### 4. GitHub settings
- Settings -> Environments -> New environment `production` (optionally add yourself as a required reviewer).
- Settings -> Secrets and variables -> Actions -> **Variables**:
  `AWS_DEPLOY_ROLE_ARN` (the role above), `EC2_INSTANCE_ID`, optionally `AWS_REGION` (default `ap-south-1`).
- Settings -> Branches -> protect `main` and require the `CI` checks.

### 5. Server `.env` (`/opt/andaazai/.env`)
Keep `ALLOWED_HOSTS=andaazai.duckdns.org`, your Gemini key and `YT_DLP_COOKIES_FILE`.
Optional: `ACCESS_TOKEN=<long random string>` to put a login in front of the site (empty = open),
`RATE_LIMIT_JOBS_PER_HOUR=6` (0 = off). Compose already sets `TRUST_PROXY=true` for Caddy.

## Everyday use
- Deploy: merge to `main`. The weekly Monday rebuild also redeploys, which keeps yt-dlp fresh.
- Roll back: Actions -> "Release and deploy" -> Run workflow -> `image_tag` = an older commit SHA.
- Logs: `docker compose logs -f andaazai` on the server (rotated at 3 x 10 MB).
- Refresh YouTube cookies: replace the cookies file on the server, then `docker compose restart andaazai`.
- If compose is run by hand later without the tag, it falls back to `:latest`.

## Fallback: SSH instead of SSM
Open port 22 to GitHub's IPs (or all, with key-only auth) and replace the SSM step with an
`ssh ubuntu@host 'cd /opt/andaazai && docker compose pull && docker compose up -d'` step.
