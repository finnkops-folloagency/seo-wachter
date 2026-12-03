#!/usr/bin/env bash
# Eenmalige installatie van de SEO-wachter in Google Cloud. Draai dit in Google Cloud Shell
# (shell.cloud.google.com, gratis, gcloud staat er al in).
#
#   bash installeer.sh <gcp-project-id> <github-eigenaar/repo> [bestaand-service-account-e-mail]
#
# Geef het bestaande service account mee als klanten dat adres al in Search Console en GA4
# hebben toegevoegd; dan hoeft niemand iets opnieuw te delen.
# Er wordt GEEN sleutel aangemaakt: GitHub logt in via Workload Identity Federation.
set -euo pipefail

PROJECT="${1:?gebruik: installeer.sh <gcp-project-id> <github-eigenaar/repo> [service-account-e-mail]}"
REPO="${2:?geef de GitHub-repo op, bijvoorbeeld follo/seo-wachter}"
SA="${3:-seo-wachter@${PROJECT}.iam.gserviceaccount.com}"
POOL=github
PROVIDER=seo-wachter

gcloud config set project "$PROJECT" >/dev/null
echo "API's aanzetten…"
gcloud services enable searchconsole.googleapis.com analyticsdata.googleapis.com sheets.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com >/dev/null

if ! gcloud iam service-accounts describe "$SA" >/dev/null 2>&1; then
  echo "Service account aanmaken…"
  gcloud iam service-accounts create "${SA%%@*}" --display-name="Follo SEO-wachter" >/dev/null
fi

if ! gcloud iam workload-identity-pools describe "$POOL" --location=global >/dev/null 2>&1; then
  echo "Identiteitspool voor GitHub aanmaken…"
  gcloud iam workload-identity-pools create "$POOL" --location=global --display-name="GitHub Actions" >/dev/null
fi

if ! gcloud iam workload-identity-pools providers describe "$PROVIDER" --location=global \
     --workload-identity-pool="$POOL" >/dev/null 2>&1; then
  echo "GitHub als inlogbron toevoegen (alleen repo $REPO)…"
  gcloud iam workload-identity-pools providers create-oidc "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository=='${REPO}'" >/dev/null
fi

NUM="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
gcloud iam service-accounts add-iam-policy-binding "$SA" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${NUM}/locations/global/workloadIdentityPools/${POOL}/attribute.repository/${REPO}" \
  >/dev/null

cat <<OUT

Klaar. Zet deze twee regels in installatie.yml in de repo en commit:

service_account_email: "${SA}"
workload_identity_provider: "projects/${NUM}/locations/global/workloadIdentityPools/${POOL}/providers/${PROVIDER}"

Deel daarna het register als Bewerker met ${SA}.
OUT
