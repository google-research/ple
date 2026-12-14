# Running the dev set on a Google Cloud VM (owner: P1)

Our laptops can't run the dev tasks: each task needs 8–16 GB of memory and an x86_64 (Intel/AMD) machine. A Google Cloud VM can, and the same project serves the `google-cloud/<id>` models we must submit with.

## 1. Account and project (you, once, in a browser)

1. Sign in at https://console.cloud.google.com. If Google offers new accounts a free trial, start it (it usually asks for a card to verify you).
2. Create a project, e.g. `ple-team-a`. Note its **project ID**.
3. Set a **budget alert** (Billing → Budgets & alerts), e.g. at ₹2,000, so nobody gets surprised.

## 2. Create the VM (Cloud Shell: the `>_` icon at the top right of the console)

```bash
PROJECT=<your-project-id>
gcloud config set project $PROJECT
gcloud services enable compute.googleapis.com aiplatform.googleapis.com

# Let the VM's service account call Vertex AI (the google-cloud models)
SA=$(gcloud iam service-accounts list --filter="Compute Engine default" --format="value(email)")
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$SA" --role="roles/aiplatform.user"

# 8 vCPU / 32 GB, x86_64, 250 GB disk
gcloud compute instances create ple-runner \
  --zone=us-central1-a --machine-type=e2-standard-8 \
  --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud \
  --boot-disk-size=250GB --boot-disk-type=pd-balanced \
  --scopes=cloud-platform
```

Rough cost: the VM is about $0.27/hour while running, and the disk is about $25/month. **Stop the VM when you're not running tasks** (step 5).

## 3. Set it up (once)

```bash
gcloud compute ssh ple-runner --zone=us-central1-a
curl -fsSL https://raw.githubusercontent.com/internhackproject/ple/main/ple-core/scripts/vm_setup.sh | bash
exit                                   # log out and back in so Docker works without sudo
gcloud compute ssh ple-runner --zone=us-central1-a
nano ~/ple-local.env                   # paste HF_TOKEN=hf_...
```

## 4. Run tasks

SSH window 1 (keep it open):

```bash
cd ~/ple && ple-core/scripts/vm_proxy.sh
```

SSH window 2:

```bash
cd ~/ple && git pull
# Kit check with the real google-cloud model:
python3 ple-core/scripts/check_entry.py ple-team-a --env-file ~/ple-local.env
# A few dev tasks (scores only; the entry's artifacts/ are never touched):
python3 ple-core/scripts/check_entry.py ple-team-a --env-file ~/ple-local.env \
  --eval wind-diaphragm-shear,lv-cable-sizing,footing-settlement-verification
```

Scores land in `runs/<name>-<time>/results.json`. Turn them into the writeup's tables and figures with `ple-core/eval_tools/` (see its README).

The final submission run is different: it must write `artifacts/` into the team's own repo with the submitted model. That's a separate step, done once the team repo is split out.

The judge for rubric tasks defaults to `claude-opus-5-5` through the same proxy. That is the leaderboard's judge, and also the most expensive model; for cheap dev runs, add `JUDGE_MODEL=gemini-3.8-flash` to `~/ple-local.env` and say which judge you used in the writeup.

## 5. Stop the VM when done (saves money)

From Cloud Shell:

```bash
gcloud compute instances stop ple-runner --zone=us-central1-a    # start again: ... start ...
```
