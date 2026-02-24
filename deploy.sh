#!/bin/bash
# =============================================================================
# Conversion Finder — GCP Deployment Script
#
# Prerequisites:
#   - gcloud CLI installed and authenticated (gcloud auth login)
#   - A GCP project with billing enabled
#   - Docker installed locally (for building) OR use Cloud Build
#
# Usage:
#   1. Edit the configuration variables below
#   2. Run: chmod +x deploy.sh && ./deploy.sh
# =============================================================================
set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration — EDIT THESE
# ---------------------------------------------------------------------------
PROJECT_ID="${GCP_PROJECT_ID:-your-gcp-project-id}"
ZONE="${GCP_ZONE:-us-central1-a}"
REGION="${GCP_REGION:-us-central1}"
VM_NAME="conversion-finder"
MACHINE_TYPE="e2-standard-2"           # 2 vCPU, 8GB RAM
IMAGE_NAME="conversion-finder"
GEMINI_API_KEY="${GOOGLE_API_KEY:-your-gemini-api-key}"
CF_API_KEY="${CONVERSION_FINDER_API_KEY:-$(openssl rand -hex 16)}"

echo "============================================"
echo "Conversion Finder — GCP Deployment"
echo "============================================"
echo "Project:  ${PROJECT_ID}"
echo "Zone:     ${ZONE}"
echo "VM:       ${VM_NAME} (${MACHINE_TYPE})"
echo "API Key:  ${CF_API_KEY}"
echo "============================================"

# ---------------------------------------------------------------------------
# Step 1: Set project and enable APIs
# ---------------------------------------------------------------------------
echo "[1/7] Enabling GCP APIs..."
gcloud config set project "${PROJECT_ID}"
gcloud services enable \
    compute.googleapis.com \
    firestore.googleapis.com \
    cloudbuild.googleapis.com \
    artifactregistry.googleapis.com \
    --quiet

# Create Artifact Registry repo if it doesn't exist
gcloud artifacts repositories create docker-repo \
    --repository-format=docker \
    --location="${REGION}" \
    --description="Conversion Finder Docker images" \
    2>/dev/null || echo "  Artifact Registry repo already exists, skipping."

# ---------------------------------------------------------------------------
# Step 2: Create Firestore database (native mode)
# ---------------------------------------------------------------------------
echo "[2/7] Creating Firestore database..."
gcloud firestore databases create --location="${REGION}" 2>/dev/null || \
    echo "  Firestore database already exists, skipping."

# ---------------------------------------------------------------------------
# Step 3: Create service account
# ---------------------------------------------------------------------------
SA_NAME="conversion-finder-sa"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

echo "[3/7] Setting up service account..."
gcloud iam service-accounts create "${SA_NAME}" \
    --display-name="Conversion Finder Service Account" 2>/dev/null || \
    echo "  Service account already exists, skipping."

gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${SA_EMAIL}" \
    --role="roles/datastore.user" \
    --quiet >/dev/null

# ---------------------------------------------------------------------------
# Step 4: Build Docker image with Cloud Build
# ---------------------------------------------------------------------------
echo "[4/7] Building Docker image with Cloud Build..."
gcloud builds submit \
    --tag "${REGION}-docker.pkg.dev/${PROJECT_ID}/docker-repo/${IMAGE_NAME}:latest" \
    --timeout=1200s \
    .

# ---------------------------------------------------------------------------
# Step 5: Create Compute Engine VM
# ---------------------------------------------------------------------------
echo "[5/7] Creating Compute Engine VM..."
gcloud compute instances create-with-container "${VM_NAME}" \
    --project="${PROJECT_ID}" \
    --zone="${ZONE}" \
    --machine-type="${MACHINE_TYPE}" \
    --service-account="${SA_EMAIL}" \
    --scopes=cloud-platform \
    --container-image="${REGION}-docker.pkg.dev/${PROJECT_ID}/docker-repo/${IMAGE_NAME}:latest" \
    --container-env="CONVERSION_FINDER_API_KEY=${CF_API_KEY},GOOGLE_API_KEY=${GEMINI_API_KEY},GOOGLE_GENAI_USE_VERTEXAI=FALSE,GOOGLE_CLOUD_PROJECT=${PROJECT_ID}" \
    --tags=http-server \
    --boot-disk-size=20GB \
    2>/dev/null || {
        echo "  VM already exists. Updating container..."
        gcloud compute instances update-container "${VM_NAME}" \
            --zone="${ZONE}" \
            --container-image="${REGION}-docker.pkg.dev/${PROJECT_ID}/docker-repo/${IMAGE_NAME}:latest" \
            --container-env="CONVERSION_FINDER_API_KEY=${CF_API_KEY},GOOGLE_API_KEY=${GEMINI_API_KEY},GOOGLE_GENAI_USE_VERTEXAI=FALSE,GOOGLE_CLOUD_PROJECT=${PROJECT_ID}"
    }

# ---------------------------------------------------------------------------
# Step 6: Open firewall for port 8080
# ---------------------------------------------------------------------------
echo "[6/7] Configuring firewall..."
gcloud compute firewall-rules create allow-conversion-finder \
    --allow=tcp:8080 \
    --target-tags=http-server \
    --source-ranges=0.0.0.0/0 \
    --description="Allow Conversion Finder web traffic" \
    2>/dev/null || echo "  Firewall rule already exists, skipping."

# ---------------------------------------------------------------------------
# Step 7: Get external IP and print access info
# ---------------------------------------------------------------------------
echo "[7/7] Getting external IP..."
EXTERNAL_IP=$(gcloud compute instances describe "${VM_NAME}" \
    --zone="${ZONE}" \
    --format='get(networkInterfaces[0].accessConfigs[0].natIP)')

echo ""
echo "============================================"
echo "Deployment complete!"
echo "============================================"
echo "URL:      http://${EXTERNAL_IP}:8080"
echo "API Key:  ${CF_API_KEY}"
echo ""
echo "Save the API key above — you'll need it to"
echo "use the web interface."
echo "============================================"
