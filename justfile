set dotenv-load

default:
  @just --list

static-sites-validate:
    #!/usr/bin/env bash
    set -euo pipefail
    for site in k8s/static-sites/sites/*; do
      if [[ -f "$site/kustomization.yaml" ]]; then
        kubectl kustomize "$site" >/dev/null
        echo "${site##*/}: OK"
      fi
    done
    kubectl kustomize k8s/recipes-waylonwalker-com >/dev/null
    echo "recipes-waylonwalker-com: OK"
    kubectl create --dry-run=client -f argo-apps/apps/static-sites.yaml >/dev/null
    echo "static-sites ApplicationSet: OK"
    kubectl create --dry-run=client -f argo-apps/apps/recipes-waylonwalker-com.yaml >/dev/null
    echo "recipes-waylonwalker-com Application: OK"

# Create Kubernetes manifests for a new Argo-managed static site.
new-static-site site_dir="":
    #!/usr/bin/env bash
    set -euo pipefail

    short_name="{{site_dir}}"
    if [[ -z "$short_name" ]]; then
      read -r -p "Short site name (for example, caps): " short_name
    fi

    if [[ ! "$short_name" =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ ]] || (( ${#short_name} > 63 )); then
      echo "Error: short name must be a DNS-compatible name of 1-63 lowercase characters" >&2
      exit 1
    fi

    if ! command -v uvx >/dev/null 2>&1; then
      echo "Error: uvx is required to run Copier (install uv first)" >&2
      exit 1
    fi

    site_names=("$short_name" "${short_name}-dev")
    for site_name in "${site_names[@]}"; do
      namespace_result="$(kubectl get namespace "$site_name" --ignore-not-found -o name)"
      if [[ -n "$namespace_result" ]]; then
        echo "Error: namespace '$site_name' already exists" >&2
        exit 1
      fi
    done

    domains=(
      aylawalker.com
      fluffed-up.com
      fokais.com
      kedro.dev
      markata.dev
      rhiannonwalker.com
      ticklemykeys.com
      wayl.one
      waylonwalker.com
      wyattbubbylee.com
    )
    if ! command -v fzf >/dev/null 2>&1; then
      echo "Error: fzf is required for the domain picker" >&2
      exit 1
    fi
    if ! domain="$(printf '%s\n' "${domains[@]}" | fzf \
      --prompt='Choose domain: ' \
      --height=40% \
      --layout=reverse \
      --border)"; then
      echo "Domain selection cancelled." >&2
      exit 1
    fi
    if [[ -z "$domain" ]]; then
      echo "Error: no domain selected" >&2
      exit 1
    fi

    webroot_owner="waylon"
    if [[ "$domain" == "wyattbubbylee.com" ]]; then
      webroot_owner="wyatt"
    fi

    for site_name in "${site_names[@]}"; do
      host="$site_name.$domain"
      destination="k8s/static-sites/sites/$host"
      if [[ -e "$destination" ]]; then
        echo "Error: $destination already exists" >&2
        exit 1
      fi
    done

    for site_name in "${site_names[@]}"; do
      host="$site_name.$domain"
      destination="k8s/static-sites/sites/$host"
      telemetry_app_name="${site_name%-dev}"
      telemetry_environment="production"
      if [[ "$site_name" == *-dev ]]; then
        telemetry_environment="development"
      fi
      uvx --from copier copier copy templates/static-site "$destination" \
        --data "site=$site_name" \
        --data "namespace=$site_name" \
        --data "host=$host" \
        --data "webroot_path=/mnt/main/walkershare/$webroot_owner/sites/$host" \
        --data "telemetry_enabled=true" \
        --data "telemetry_app_name=$telemetry_app_name" \
        --data "telemetry_environment=$telemetry_environment" \
        --data "telemetry_version=unknown" \
        --defaults
      echo "Created $destination"
    done
    echo "Run: just static-sites-validate"

private-secret app env_file secret_name=(app + "-secret") namespace=app:
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p private
    kubectl create secret generic "{{secret_name}}" \
      --namespace "{{namespace}}" \
      --from-env-file "{{env_file}}" \
      --dry-run=client -o yaml > "private/{{app}}.yaml"

seal-secret app secret_name=(app + "-secret") namespace=app in_file=("private/" + app + ".yaml") out_file=("k8s/" + app + "/" + app + "-sealed-secret.yaml"):
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p "k8s/{{app}}"
    kubeseal -f "{{in_file}}" -w "{{out_file}}" --namespace "{{namespace}}" --name "{{secret_name}}"

secret-to-sealed app env_file secret_name=(app + "-secret") namespace=app:
    #!/usr/bin/env bash
    set -euo pipefail
    just private-secret "{{app}}" "{{env_file}}" "{{secret_name}}" "{{namespace}}"
    just seal-secret "{{app}}" "{{secret_name}}" "{{namespace}}"

create-waylonwalker-com-prod-builder-webhook-secret:
    #!/usr/bin/env bash
    set -euo pipefail
    namespace='waylonwalker-com-prod-notes'
    secret_name='builder-webhook'
    secret_key='MARKATA_GO_BUILDER_ADMIN_WEBHOOK_SECRET'

    kubectl create namespace "$namespace" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
    if kubectl get secret "$secret_name" --namespace "$namespace" >/dev/null 2>&1; then
      echo "Secret $secret_name already exists in $namespace; refusing to replace it."
      exit 0
    fi

    webhook_secret="$(openssl rand -hex 32)"
    kubectl create secret generic "$secret_name" \
      --namespace "$namespace" \
      --from-literal="$secret_key=$webhook_secret"
    unset webhook_secret
    echo "Created $secret_name in $namespace. Configure GitHub with the secret before removing it from Kubernetes."

create-wyattbubbylee-com-prod-builder-webhook-secret:
    #!/usr/bin/env bash
    set -euo pipefail
    namespace='wyattbubbylee-com-prod-notes'
    secret_name='builder-webhook'
    secret_key='MARKATA_GO_BUILDER_ADMIN_WEBHOOK_SECRET'

    kubectl create namespace "$namespace" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
    if kubectl get secret "$secret_name" --namespace "$namespace" >/dev/null 2>&1; then
      echo "Secret $secret_name already exists in $namespace; refusing to replace it."
      exit 0
    fi

    webhook_secret="$(openssl rand -hex 32)"
    kubectl create secret generic "$secret_name" \
      --namespace "$namespace" \
      --from-literal="$secret_key=$webhook_secret"
    unset webhook_secret
    echo "Created $secret_name in $namespace. Configure GitHub with the secret before removing it."

create-rhiannonwalker-com-prod-builder-webhook-secret:
    #!/usr/bin/env bash
    set -euo pipefail
    namespace='rhiannonwalker-com-prod-notes'
    secret_name='builder-webhook'
    secret_key='MARKATA_GO_BUILDER_ADMIN_WEBHOOK_SECRET'
    secret_file='private/rhiannonwalker-com-prod-builder-webhook.env'

    kubectl create namespace "$namespace" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
    if kubectl get secret "$secret_name" --namespace "$namespace" >/dev/null 2>&1; then
      echo "Secret $secret_name already exists in $namespace; refusing to replace it."
      exit 0
    fi

    webhook_secret="$(openssl rand -hex 32)"
    umask 077
    mkdir -p private
    printf '%s=%s\n' "$secret_key" "$webhook_secret" > "$secret_file"
    kubectl create secret generic "$secret_name" \
      --namespace "$namespace" \
      --from-env-file="$secret_file"
    unset webhook_secret
    echo "Created $secret_name in $namespace. Configure GitHub with the value in $secret_file, then remove that local file."

seed-wyattbubbylee-com-prod-source:
    #!/usr/bin/env bash
    set -euo pipefail
    namespace='wyattbubbylee-com-prod-notes'
    job_name='wyattbubbylee-com-prod-seed-source'
    kubectl delete job "$job_name" --namespace "$namespace" --ignore-not-found --wait=true >/dev/null
    kubectl apply -f - <<'EOF'
    apiVersion: batch/v1
    kind: Job
    metadata:
      name: wyattbubbylee-com-prod-seed-source
      namespace: wyattbubbylee-com-prod-notes
    spec:
      backoffLimit: 0
      activeDeadlineSeconds: 900
      template:
        spec:
          nodeSelector:
            kubernetes.io/hostname: falcon3
          restartPolicy: Never
          containers:
            - name: seed
              image: alpine/git:2.47.2
              command: ["/bin/sh", "-ceu"]
              args:
                - |
                  if test -d /data/source/.git; then
                    echo "Source checkout already exists"
                    exit 0
                  fi
                  rm -rf /data/source/* /data/source/.[!.]* /data/source/..?*
                  git clone https://git.waylonwalker.com/wyatt/wyattbubbylee.com /data/source
              volumeMounts:
                - name: source
                  mountPath: /data/source
          volumes:
            - name: source
              persistentVolumeClaim:
                claimName: wyattbubbylee-com-prod-notes-source-pvc
    EOF
    kubectl wait --for=condition=complete "job/$job_name" --namespace "$namespace" --timeout=900s
    kubectl logs "job/$job_name" --namespace "$namespace"
    kubectl delete job "$job_name" --namespace "$namespace" --wait=true >/dev/null
    kubectl rollout restart deployment/wyattbubbylee-com-prod-notes-builder-admin --namespace "$namespace"
    kubectl rollout restart deployment/wyattbubbylee-com-prod-notes-search --namespace "$namespace"

seed-rhiannonwalker-com-prod-source:
    #!/usr/bin/env bash
    set -euo pipefail
    namespace='rhiannonwalker-com-prod-notes'
    job_name='rhiannonwalker-com-prod-source-seed'
    kubectl delete job "$job_name" --namespace "$namespace" --ignore-not-found --wait=true >/dev/null
    kubectl apply -f rhiannonwalker/source-seed-job.yaml
    if ! kubectl wait --for=condition=complete "job/$job_name" --namespace "$namespace" --timeout=7200s; then
      kubectl logs "job/$job_name" --namespace "$namespace" || true
      exit 1
    fi
    kubectl logs "job/$job_name" --namespace "$namespace"
    kubectl delete job "$job_name" --namespace "$namespace" --wait=true >/dev/null
    kubectl rollout restart deployment/rhiannonwalker-com-prod-notes-search --namespace "$namespace"

kraft-playit-secret-from-clipboard:
    #!/usr/bin/env bash
    set -euo pipefail

    if command -v wl-paste >/dev/null 2>&1; then
      clipboard_cmd=(wl-paste --no-newline)
    elif command -v xclip >/dev/null 2>&1; then
      clipboard_cmd=(xclip -selection clipboard -o)
    elif command -v xsel >/dev/null 2>&1; then
      clipboard_cmd=(xsel --clipboard --output)
    else
      echo "No clipboard tool found. Install wl-clipboard, xclip, or xsel." >&2
      exit 1
    fi

    mkdir -p private/kraft
    mkdir -p k8s/kraft

    "${clipboard_cmd[@]}" | kubectl create secret generic kraft-playit-secret \
      --namespace kraft \
      --from-file=SECRET_KEY=/dev/stdin \
      --dry-run=client -o yaml > private/kraft/kraft-playit-secret.yaml

    kubeseal -f private/kraft/kraft-playit-secret.yaml \
      -w k8s/kraft/kraft-playit-sealed-secret.yaml \
      --namespace kraft \
      --name kraft-playit-secret

    echo "Created k8s/kraft/kraft-playit-sealed-secret.yaml"

kave-playit-secret-from-clipboard:
    #!/usr/bin/env bash
    set -euo pipefail

    if command -v wl-paste >/dev/null 2>&1; then
      clipboard_cmd=(wl-paste --no-newline)
    elif command -v xclip >/dev/null 2>&1; then
      clipboard_cmd=(xclip -selection clipboard -o)
    elif command -v xsel >/dev/null 2>&1; then
      clipboard_cmd=(xsel --clipboard --output)
    else
      echo "No clipboard tool found. Install wl-clipboard, xclip, or xsel." >&2
      exit 1
    fi

    mkdir -p private/kave
    mkdir -p k8s/kave

    "${clipboard_cmd[@]}" | kubectl create secret generic kave-playit-secret \
      --namespace kave \
      --from-file=SECRET_KEY=/dev/stdin \
      --dry-run=client -o yaml > private/kave/kave-playit-secret.yaml

    kubeseal -f private/kave/kave-playit-secret.yaml \
      -w k8s/kave/kave-playit-sealed-secret.yaml \
      --namespace kave \
      --name kave-playit-secret

    echo "Created k8s/kave/kave-playit-sealed-secret.yaml"

magnet-smp-playit-secret-from-clipboard:
    #!/usr/bin/env bash
    set -euo pipefail

    if command -v wl-paste >/dev/null 2>&1; then
      clipboard_cmd=(wl-paste --no-newline)
    elif command -v xclip >/dev/null 2>&1; then
      clipboard_cmd=(xclip -selection clipboard -o)
    elif command -v xsel >/dev/null 2>&1; then
      clipboard_cmd=(xsel --clipboard --output)
    else
      echo "No clipboard tool found. Install wl-clipboard, xclip, or xsel." >&2
      exit 1
    fi

    mkdir -p private/magnet-smp
    mkdir -p k8s/magnet-smp

    "${clipboard_cmd[@]}" | kubectl create secret generic magnet-smp-playit-secret \
      --namespace magnet-smp \
      --from-file=SECRET_KEY=/dev/stdin \
      --dry-run=client -o yaml > private/magnet-smp/magnet-smp-playit-secret.yaml

    kubeseal -f private/magnet-smp/magnet-smp-playit-secret.yaml \
      -w k8s/kraft/magnet-smp-playit-sealed-secret.yaml \
      --namespace magnet-smp \
      --name magnet-smp-playit-secret

    echo "Created k8s/magnet-smp/magnet-smp-playit-sealed-secret.yaml"

# Add a markata-go secret value from your clipboard to the selected
# deployment's sealed secret. Copy only the value (no KEY= prefix), then run:
#   just markata-encryption-from-clipboard
# Or skip the picker:
#   just markata-encryption-from-clipboard rhiannonwalker
markata-encryption-from-clipboard deployment="":
    #!/usr/bin/env bash
    set -euo pipefail

    deployments=(
      "rhiannonwalker|k8s/rhiannonwalker/markata-go-encryption-sealed-secret.yaml|rhiannonwalker-com-prod-notes"
      "waylonwalker|k8s/waylonwalker-com/waylonwalker-com-prod/markata-go-encryption-sealed-secret.yaml|waylonwalker-com-prod-notes"
      "wyattbubbylee|k8s/wyattbubbylee-com/wyattbubbylee-com-prod/markata-go-encryption-sealed-secret.yaml|wyattbubbylee-com-prod-notes"
    )

    selection="{{deployment}}"
    if [[ -z "$selection" ]]; then
      if ! command -v fzf >/dev/null 2>&1; then
        echo "Error: fzf is required for the deployment picker (or pass a deployment id directly)" >&2
        exit 1
      fi
      if ! selection="$(printf '%s\n' "${deployments[@]}" | fzf \
        --prompt='Choose markata-go deployment: ' \
        --height=40% \
        --layout=reverse \
        --border)"; then
        echo "Deployment selection cancelled." >&2
        exit 1
      fi
    fi

    out_file=""
    namespace=""
    for entry in "${deployments[@]}"; do
      id="${entry%%|*}"
      if [[ "$selection" == "$id" || "$selection" == "$entry" ]]; then
        rest="${entry#*|}"
        out_file="${rest%%|*}"
        namespace="${rest##*|}"
        break
      fi
    done
    if [[ -z "$out_file" ]]; then
      echo "Error: unknown deployment '$selection' (expected one of: rhiannonwalker waylonwalker go-waylonwalker wyattbubbylee)" >&2
      exit 1
    fi

    read -r -p "Is this for _DEFAULT? [Y/n] " use_default
    if [[ "$use_default" == "" || "$use_default" =~ ^[Yy]([Ee][Ss])?$ ]]; then
      secret_key="MARKATA_GO_ENCRYPTION_KEY_DEFAULT"
    else
      read -r -p "Encryption key name (for example PORTFOLIO): " key_name
      key_name="$(printf '%s' "$key_name" | tr '[:lower:]' '[:upper:]' | sed -E 's/[^A-Z0-9]+/_/g; s/^_+//; s/_+$//')"
      key_name="${key_name#MARKATA_GO_ENCRYPTION_KEY_}"
      key_name="${key_name#MARKATA_GO_}"
      if [[ -z "$key_name" ]]; then
        echo "Error: encryption key name cannot be empty" >&2
        exit 1
      fi
      secret_key="MARKATA_GO_ENCRYPTION_KEY_${key_name}"
    fi

    if command -v wl-paste >/dev/null 2>&1; then
      password="$(wl-paste --no-newline)"
    elif command -v xclip >/dev/null 2>&1; then
      password="$(xclip -selection clipboard -o)"
    elif command -v xsel >/dev/null 2>&1; then
      password="$(xsel --clipboard --output)"
    else
      echo "No clipboard tool found. Install wl-clipboard, xclip, or xsel." >&2
      exit 1
    fi
    password="${password%$'\n'}"
    if [[ -z "$password" ]]; then
      echo "Error: clipboard is empty" >&2
      exit 1
    fi
    if [[ "$secret_key" == "MARKATA_GO_ENCRYPTION_KEY_DEFAULT" ]] && ((${#password} < 14)); then
      echo "Error: password is shorter than the 14-char markata-go minimum; refusing to seal it" >&2
      exit 1
    fi

    printf 'About to update %s in %s (namespace %s) with the clipboard value.\n' \
      "$secret_key" "$out_file" "$namespace"
    read -r -p "Continue? [y/N] " confirm
    if [[ "$confirm" != "y" && "$confirm" != "Y" ]]; then
      echo "Aborted; sealed secret unchanged." >&2
      exit 1
    fi

    umask 077
    tmp_env="$(mktemp)"
    trap 'rm -f "$tmp_env" "$tmp_env.yaml"' EXIT
    printf '%s' "$password" > "$tmp_env"
    chmod 600 "$tmp_env"
    password=""

    kubectl create secret generic markata-go-encryption \
      --namespace "$namespace" \
      --from-file="$secret_key=$tmp_env" \
      --dry-run=client -o yaml > "$tmp_env.yaml"

    if [[ -f "$out_file" ]]; then
      kubeseal --merge-into "$out_file" \
        -f "$tmp_env.yaml" \
        --namespace "$namespace" \
        --name markata-go-encryption
    else
      kubeseal -f "$tmp_env.yaml" \
        -w "$out_file" \
        --namespace "$namespace" \
        --name markata-go-encryption
    fi

    echo "Sealed $out_file"
    echo "Review with git diff, then commit and push; ArgoCD syncs the Secret."

seal-thoughts-dropper-pat:
    #!/usr/bin/env bash
    set -euo pipefail

    printf '%s\n' \
      'Open Dropper in your browser and create a personal access token.' \
      '' \
      'Suggested steps:' \
      '1. Sign in to https://dropper.wayl.one' \
      '2. Open the auth or token management page' \
      '3. Create a PAT for Thoughts uploads' \
      '4. Copy the PAT to your clipboard' \
      '' \
      'Press Enter after the PAT is on your clipboard.'
    read -r

    if command -v wl-paste >/dev/null 2>&1; then
      clipboard_cmd=(wl-paste --no-newline)
    elif command -v xclip >/dev/null 2>&1; then
      clipboard_cmd=(xclip -selection clipboard -o)
    elif command -v xsel >/dev/null 2>&1; then
      clipboard_cmd=(xsel --clipboard --output)
    else
      echo "No clipboard tool found. Install wl-clipboard, xclip, or xsel." >&2
      exit 1
    fi

    pat="$(${clipboard_cmd[@]})"
    if [[ -z "$pat" ]]; then
      echo "Clipboard is empty." >&2
      exit 1
    fi

    mkdir -p private/thoughts
    mkdir -p k8s/thoughts

    printf '%s' "$pat" | kubectl create secret generic thoughts-dropper-pat \
      --namespace thoughts \
      --from-file=DROPPER_TOKEN=/dev/stdin \
      --dry-run=client -o yaml > private/thoughts/thoughts-dropper-pat.yaml

    kubeseal -f private/thoughts/thoughts-dropper-pat.yaml \
      -w k8s/thoughts/sealed-thoughts-dropper-pat.yaml \
      --namespace thoughts \
      --name thoughts-dropper-pat

    echo "Created k8s/thoughts/sealed-thoughts-dropper-pat.yaml"

update-cloudflare-api-token-cert-manager:
    #!/usr/bin/env bash
    set -euo pipefail

    printf '%s\n' \
      'Create a Cloudflare API token for cert-manager DNS-01:' \
      '' \
      '1. Open https://dash.cloudflare.com/profile/api-tokens' \
      '2. Click Create Token' \
      '3. Click Create Custom Token' \
      '4. Name it cert-manager-dns01' \
      '5. Set permissions:' \
      '   - Zone:DNS:Edit' \
      '   - Zone:Zone:Read' \
      '6. Set Zone Resources to Include -> Specific zone -> waylonwalker.com' \
      '7. Create the token and copy it to your clipboard' \
      '' \
      'References:' \
      '  - https://cert-manager.io/docs/configuration/acme/dns01/cloudflare/' \
      '  - https://dash.cloudflare.com/profile/api-tokens' \
      '' \
      'Press Enter to continue'
    read -r

    if command -v wl-paste >/dev/null 2>&1; then
      clipboard_cmd=(wl-paste --no-newline)
    elif command -v xclip >/dev/null 2>&1; then
      clipboard_cmd=(xclip -selection clipboard -o)
    elif command -v xsel >/dev/null 2>&1; then
      clipboard_cmd=(xsel --clipboard --output)
    elif command -v pbpaste >/dev/null 2>&1; then
      clipboard_cmd=(pbpaste)
    else
      echo "No clipboard tool found. Install wl-clipboard, xclip, xsel, or use pbpaste on macOS." >&2
      exit 1
    fi

    token="$("${clipboard_cmd[@]}")"
    if [[ -z "$token" ]]; then
      echo "Clipboard is empty." >&2
      exit 1
    fi

    mkdir -p k8s/cert-manager
    tmp_secret="$(mktemp)"
    trap 'rm -f "$tmp_secret"' EXIT

    kubectl create secret generic cloudflare-api-token-secret \
      --namespace cert-manager \
      --from-literal=api-token="$token" \
      --dry-run=client -o yaml > "$tmp_secret"

    kubeseal -f "$tmp_secret" \
      -w k8s/cert-manager/cloudflare-api-token-sealed-secret.yaml \
      --namespace cert-manager \
      --name cloudflare-api-token-secret

    git add k8s/cert-manager/cloudflare-api-token-sealed-secret.yaml
    if git diff --cached --quiet; then
      echo "No sealed secret changes to commit."
      exit 0
    fi

    git commit -m "Add cert-manager Cloudflare API token"

    echo "Updated and committed k8s/cert-manager/cloudflare-api-token-sealed-secret.yaml"

seal-posse-party:
    #!/usr/bin/env bash
    set -euo pipefail
    just private-secret "posse-party" "private/posse-party.env" "posse-party-secret" "posse-party"
    just seal-secret "posse-party" "posse-party-secret" "posse-party" "private/posse-party.yaml" "k8s/posse-party/posse-party-sealed-secret.yaml"

seal-posse-party-db:
    #!/usr/bin/env bash
    set -euo pipefail
    just private-secret "posse-party-db-credentials" "private/posse-party-db-credentials.env" "posse-party-db-credentials" "posse-party"
    just seal-secret "posse-party" "posse-party-db-credentials" "posse-party" "private/posse-party-db-credentials.yaml" "k8s/posse-party/posse-party-db-credentials-sealed-secret.yaml"

seal-old:
    kubeseal -f private/minio-secret.yaml -w active/sealed-minio-secret.yaml --namespace minio-homelab --name minio-secret
    kubeseal -f private/minio-minio-secret.yaml -w minio/minio-minio-secret.yaml --namespace minio --name minio-secret
    kubeseal -f private/wyze-bridge-secret.yaml -w wyze-bridge/wyze-bridge-secret.yaml --namespace wyze-bridge --name wyze-bridge
    kubeseal -f private/play-outside-regcred.yaml -w play-outside/sealed-regcred.yaml
    kubeseal -f private/play-outside-secrets.yaml -w play-outside/sealed-play-outside-secrets.yaml
    kubeseal -f private/home-regcred.yaml -w home/sealed-regcred.yaml
    kubeseal -f private/regcred.yaml -w k8s/registry/sealed-regcred.yaml --namespace registry --name regcred
    kubeseal -f private/regcred.yaml -w installer/sealed-regcred.yaml --namespace installer --name regcred
    cat private/registry.password | kubeseal create secret --namespace registry --name registry.password
    cat private/registry.password | kubectl create secret generic registry-password --dry-run=client --from-file=htpasswd=/dev/stdin -o yaml > private/registry-password.yaml
    kubeseal -f private/registry-password.yaml -w k8s/registry/sealed-registry-password.yaml --namespace registry --name registry-password
    kubectl create configmap registry-config --dry-run=client --from-file=k8s/registry/config.yml -o yaml > k8s/registry/registry-config.yaml
    kubeseal < private/wyze-bridge-htpasswd-secret.yaml > wyze-bridge/htpasswd-sealed.yaml -o yaml
    kubeseal -f private/shots-secret.yaml -w shots/sealed-shots-secret.yaml --namespace shot --name minio-shots
    kubeseal -f private/basic-auth.yaml -w basic-auth/basic-auth-secret.yaml --namespace basic-auth --name basic-auth
    kubeseal -f private/reader.yaml -w reader/reader.yaml --namespace basic-auth --name basic-auth

seal name:
    #!/bin/bash
    set -euxo pipefail
    if [[ "{{name}}" == "all" ]]; then
        just seal-all
        exit 0
    fi
    git diff --cached --quiet
    kubeseal -f private/{{name}}.yaml -w {{name}}/{{name}}-sealed-secret.yaml --namespace {{name}} --name {{name}}-secret
    git add {{name}}/{{name}}-sealed-secret.yaml
    git commit -vm "seal {{name}}"

# Log Podman into the private registry using a namespace-local pull Secret.
registry-login namespace="thoughts":
    #!/usr/bin/env bash
    set -euo pipefail
    python3 - {{quote(namespace)}} <<'PY'
    import base64
    import json
    import re
    import subprocess
    import sys

    namespace = sys.argv[1]
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", namespace):
        raise SystemExit("Namespace must be a DNS-compatible Kubernetes name.")

    try:
        result = subprocess.run(
            ["kubectl", "get", "secret", "registry-pull", "--namespace", namespace, "-o", "json"],
            check=True,
            capture_output=True,
            text=True,
        )
        secret = json.loads(result.stdout)
        if secret.get("type") != "kubernetes.io/dockerconfigjson":
            raise ValueError
        config = json.loads(base64.b64decode(secret["data"][".dockerconfigjson"]))
        entry = config["auths"]["registry.wayl.one"]
        username, password = base64.b64decode(entry["auth"]).decode().split(":", 1)
    except Exception:
        raise SystemExit(f"Could not read registry-pull credentials from namespace {namespace}.")

    result = subprocess.run(
        ["podman", "login", "--username", username, "--password-stdin", "registry.wayl.one"],
        input=password,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit("Podman login failed; no credential data was displayed.")
    print(f"Podman logged into registry.wayl.one using registry-pull from namespace {namespace}.")
    PY

regcred name:
    #!/bin/bash
    set -euxo pipefail
    kubeseal -f private/regcred.yaml -w {{name}}/sealed-regcred.yaml --namespace {{name}} --name regcred

seal-all:
    #!/usr/bin/env bash
    set -euxo pipefail

    secrets="
    basic-auth
    minio
    play-outside
    reader
    shots
    "
    for secret in $secrets; do
        echo "sealing $secret"
        just seal $secret
    done

argo-patch-insecure:
    kubectl patch configmap argocd-cmd-params-cm -n argocd --type merge -p '{"data":{"server.insecure":"true"}}'

forward: argo-echo-password argo-copy-password argo-forward

argo-forward:
    kubectl port-forward svc/argocd-server -n argocd 8080:443

argo-password: argo-echo-password argo-copy-password

argo-echo-password:
    #!/bin/bash
    echo -n 'admin password: '
    kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}" | base64 -d; echo
argo-copy-password:
    #!/bin/bash
    kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}" | base64 -d | xclip -selection clipboard
    echo 'password copied to clipboard'

argo-workflows-token: argo-workflows-echo-token argo-workflows-copy-token

argo-workflows-echo-token:
    #!/bin/bash
    echo 'workflows token: '
    kubectl get secret waylon.service-account-token -o=jsonpath='{.data.token}' -n argo-workflows | base64 --decode | tr -d '\n' | xargs -I {} echo 'Bearer {}'; echo

argo-workflows-copy-token:
    #!/bin/bash
    kubectl get secret waylon.service-account-token -o=jsonpath='{.data.token}' -n argo-workflows | base64 --decode | tr -d '\n' | xargs -I {} echo 'Bearer {}' | xclip -selection clipboard
    echo 'token copied to clipboard'

argo-workflows-copy-token-reader:
    #!/bin/bash
    kubectl get secret reader.service-account-token -o=jsonpath='{.data.token}' -n reader | base64 --decode | tr -d '\n' | xargs -I {} echo 'Bearer {}' | xclip -selection clipboard
    echo 'token copied to clipboard'

play playbook='common':
    #!/bin/bash
    set -euxo pipefail
    ansible-playbook -i ansible/inventory.ini ansible/{{playbook}}.yaml --vault-password-file ansible/vault_password

edit-ansible-secret:
    #!/bin/bash
    set -euxo pipefail
    ansible-vault edit ansible/secrets.yml --vault-password-file ansible/vault_password

s3-ls:
    #!/bin/bash
    set -euxo pipefail
    aws s3 cp requirements.txt s3://my-test-bucket
    aws s3 ls s3://my-test-bucket

cloudflared-token:
    kubectl create secret generic cloudflared-token --from-file=token=private/cloudflared-token.txt --dry-run=client -o yaml > private/cloudflared-secret.yaml
    kubeseal -f private/cloudflared-secret.yaml -w cloudflared/cloudflared-sealed-secret.yaml --namespace cloudflared --name cloudflared-token


update-markata-image-pin image_tag="" scope="all":
    #!/usr/bin/env bash
    set -euo pipefail
    image_tag="{{image_tag}}"
    scope="{{scope}}"
    image="ghcr.io/waylonwalker/markata-go-builder"
    all_files=(
      argo-apps/apps/waylonwalker-com-prod.yaml
      argo-apps/apps/wyattbubbylee-com-prod.yaml
      argo-apps/apps/rhiannonwalker-com-prod.yaml
      k8s/homelab-docs/helm-values.yaml
      k8s/markata-docs/helm-values.yaml
    )
    case "$scope" in
      all) files=("${all_files[@]}") ;;
      prod-builder) files=(argo-apps/apps/waylonwalker-com-prod.yaml) ;;
      homelab-docs) files=(k8s/homelab-docs/helm-values.yaml) ;;
      markata-docs) files=(k8s/markata-docs/helm-values.yaml) ;;
      *)
        echo "Usage: just update-markata-image-pin [sha-<published-commit>] [all|prod-builder|homelab-docs|markata-docs]" >&2
        exit 1
        ;;
    esac

    registry_token="$(curl --fail --silent --show-error \
      "https://ghcr.io/token?service=ghcr.io&scope=repository:waylonwalker/markata-go-builder:pull" | jq -r '.token')"
    if [[ -z "$registry_token" || "$registry_token" == "null" ]]; then
      echo "Could not obtain a GHCR pull token for $image." >&2
      exit 1
    fi

    if [[ -z "$image_tag" ]]; then
      latest_manifest="$(curl --fail --silent --show-error \
        -H "Authorization: Bearer $registry_token" \
        -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json' \
        "https://ghcr.io/v2/waylonwalker/markata-go-builder/manifests/latest")"
      platform_digest="$(printf '%s' "$latest_manifest" | jq -r 'first(.manifests[]? | select(.platform.os == "linux" and .platform.architecture == "amd64") | .digest) // empty')"
      if [[ -n "$platform_digest" ]]; then
        latest_manifest="$(curl --fail --silent --show-error \
          -H "Authorization: Bearer $registry_token" \
          -H 'Accept: application/vnd.oci.image.manifest.v1+json' \
          "https://ghcr.io/v2/waylonwalker/markata-go-builder/manifests/$platform_digest")"
      fi
      config_digest="$(printf '%s' "$latest_manifest" | jq -r '.config.digest // empty')"
      if [[ -z "$config_digest" ]]; then
        echo "Could not read the config digest for $image:latest." >&2
        exit 1
      fi
      commit="$(curl --fail --location --silent --show-error \
        -H "Authorization: Bearer $registry_token" \
        "https://ghcr.io/v2/waylonwalker/markata-go-builder/blobs/$config_digest" | \
        jq -r '.config.Labels["org.opencontainers.image.revision"] // empty')"
      if [[ ! "$commit" =~ ^[0-9a-f]{40}$ ]]; then
        echo "Could not read a source revision from $image:latest." >&2
        exit 1
      fi
      image_tag="sha-${commit:0:7}"
      echo "Resolved $image:latest to $image_tag"
    fi

    if [[ ! "$image_tag" =~ ^sha-[0-9a-f]{7,64}$ ]]; then
      echo "Usage: just update-markata-image-pin [sha-<published-commit>]" >&2
      exit 1
    fi

    if ! curl --fail --silent --show-error --head \
      -H "Authorization: Bearer $registry_token" \
      -H 'Accept: application/vnd.oci.image.index.v1+json' \
      "https://ghcr.io/v2/waylonwalker/markata-go-builder/manifests/$image_tag" >/dev/null; then
      echo "Image $image:$image_tag is not published yet; wait for its image workflow." >&2
      exit 1
    fi

    for file in "${files[@]}"; do
      tag_count="$(grep -Ec '^[[:space:]]+tag: sha-[0-9a-f]+$' "$file")"
      expected_tag_count=3
      if [[ "$file" == "k8s/homelab-docs/helm-values.yaml" ]]; then
        expected_tag_count=2
      fi
      if [[ "$file" == "k8s/markata-docs/helm-values.yaml" ]]; then
        expected_tag_count=1
      fi
      if [[ "$tag_count" != "$expected_tag_count" ]]; then
        echo "Expected $expected_tag_count Markata image tags in $file; found $tag_count." >&2
        exit 1
      fi
    done

    if ! git diff --quiet -- "${files[@]}"; then
      echo "Markata application manifests have uncommitted changes; refusing to overwrite them." >&2
      exit 1
    fi

    for file in "${files[@]}"; do
      if [[ "$scope" == "prod-builder" ]]; then
        sed -i -E "/^[[:space:]]*build:[[:space:]]*$/,/^[[:space:]]*builderAdmin:[[:space:]]*$/ s/tag: sha-[0-9a-f]+/tag: ${image_tag}/g" "$file"
      else
        sed -i -E "s/(tag: )sha-[0-9a-f]+/\\1${image_tag}/g" "$file"
      fi
      echo "Updated $file to $image_tag"
    done

    if git diff --quiet -- "${files[@]}"; then
      echo "All Markata application manifests already use $image_tag."
      exit 0
    fi

    git add -- justfile "${files[@]}"
    git commit -m "chore(markata): update image pin to $image_tag ($scope)"
    git push origin HEAD:main
    revision="$(git rev-parse HEAD)"
    kubectl patch application 1-apps -n argocd --type merge \
      -p "{\"operation\":{\"sync\":{\"revision\":\"${revision}\",\"prune\":true}}}"
    kubectl wait \
      --for="jsonpath={.status.operationState.operation.sync.revision}=${revision}" \
      application/1-apps -n argocd --timeout=600s
    kubectl wait \
      --for=jsonpath='{.status.operationState.phase}'=Succeeded \
      application/1-apps -n argocd --timeout=600s

    kubectl annotate application 1-apps -n argocd argocd.argoproj.io/refresh=hard --overwrite
    apps=(waylonwalker-com-prod wyattbubbylee-com-prod rhiannonwalker homelab-docs markata-docs)
    for app in "${apps[@]}"; do
      kubectl annotate application "$app" -n argocd argocd.argoproj.io/refresh=hard --overwrite
      kubectl wait \
        --for="jsonpath={.status.sync.revisions[0]}=${revision}" \
        "application/${app}" -n argocd --timeout=600s
      kubectl wait \
        --for=jsonpath='{.status.sync.status}'=Synced \
        "application/${app}" -n argocd --timeout=600s
    done

    kubectl annotate application 1-apps -n argocd argocd.argoproj.io/refresh=hard --overwrite
    kubectl wait \
      --for=jsonpath='{.status.sync.status}'=Synced \
      application/1-apps -n argocd --timeout=600s

# Backward-compatible alias for the original single-site recipe name.
update-go-image-pin image_tag="":
    just update-markata-image-pin "{{image_tag}}"

update-system-upgrade-controller:
    #!/bin/bash
    set -euxo pipefail
    curl -fsSL https://github.com/rancher/system-upgrade-controller/releases/latest/download/system-upgrade-controller.yaml > system-upgrade-controller/system-upgrade-controller.yaml
    curl -fsSL https://github.com/rancher/system-upgrade-controller/releases/latest/download/crd.yaml > system-upgrade-controller/crd.yaml

minio-access name:
    #!/usr/bin/env bash
    set -uexo pipefail
    NEWPASSWORD=`openssl rand -hex 32`
    echo USERNAME: {{name}}
    echo PASSWORD: $NEWPASSWORD

    copier copy templates/minio private/{{name}} -d name={{name}} --overwrite

    mkdir -p private/{{name}}
    mkdir -p private/{{name}}/minio-access

    mcli admin policy create minio-wayl-one {{name}}-readwrite private/{{name}}/minio-rw-policy.json
    mcli admin user add minio-wayl-one {{name}} $NEWPASSWORD
    mcli admin policy attach minio-wayl-one {{name}}-readwrite --user {{name}}
    # mcli config host add minio-wayl-one https://minio.wayl.one {{name}} $NEWPASSWORD
    mcli admin user svcacct add                       \
    minio-wayl-one {{name}}                     \
    --name "{{name}}-RW-Access"                         \
    --description "{{name}} Key for read write access" \
    --json > private/{{name}}/minio-access.json
    kubectl create secret generic {{name}}-minio-secret \
    --namespace {{name}} \
    --from-literal=AWS_ACCESS_KEY_ID=$(jq -r '.accessKey' private/{{name}}/minio-access.json) \
    --from-literal=AWS_SECRET_ACCESS_KEY=$(jq -r '.secretKey' private/{{name}}/minio-access.json) \
    --from-literal=AWS_BUCKET_NAME={{name}} \
    --from-literal=AWS_ENDPOINT_URL=https://minio.wayl.one \
    --from-literal=AWS_REGION=us-east-1 \
    --dry-run=client -o yaml > private/{{name}}/minio-secret.yaml
    kubeseal -f private/{{name}}/minio-secret.yaml -w k8s/{{name}}/sealed-minio-secret.yaml --namespace {{name}} --name {{name}}-minio-secret

create-secret:
    kubectl create secret generic dropper-secret --from-env-file=.env -n dropper --dry-run=client -o yaml > ../homelab-argo/private/dropper.yaml

create-github-token namespace="argocd" name="git-creds":
    mkdir -p "private/{{namespace}}"
    mkdir -p "{{namespace}}"
    gh auth token | kubectl create secret generic {{name}} \
        --namespace={{namespace}} \
        --from-file=token=/dev/stdin \
        --dry-run=client \
        -o yaml > "private/{{namespace}}/{{name}}.yaml"
    kubeseal -f "private/{{namespace}}/{{name}}.yaml" \
        -w "{{namespace}}/sealed-{{name}}.yaml" \
        --namespace {{namespace}} \
        --name {{name}}
    @echo "Created sealed secret in {{namespace}}/sealed-{{name}}.yaml"

create-kustomization app:
    #!/usr/bin/env bash
    set -euo pipefail
    
    if [ ! -d "{{app}}" ]; then
        echo "Error: Directory {{app}} does not exist"
        exit 1
    fi
    
    # Find kubernetes manifests
    manifests=$(find {{app}} -maxdepth 1 -name "*.yaml" ! -name "kustomization.yaml")
    
    # Create resources list
    resources=""
    for manifest in $manifests; do
        resources="${resources}  - $(basename $manifest)\n"
    done
    
    # Get current image and tag from deployment
    current_image=$(grep -o 'image: .*' {{app}}/deployment.yaml | cut -d: -f2- | xargs)
    image_name=$(echo $current_image | cut -d: -f1)
    image_tag=$(echo $current_image | cut -d: -f2)
    
    # Create kustomization.yaml
    cat > {{app}}/kustomization.yaml << EOF

create-redis name="":
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ ! "{{name}}" == "" ]]; then
    password=`openssl rand -hex 32`
    clean_name=`echo {{name}} | sed 's/-/_/g'`
    echo "REDIS_PASSWORD_${clean_name^^}=$password" >> private/redis/.env
    echo "REDIS_URL_${clean_name^^}=redis://${clean_name,,}:${password}@redis.svc.cluster.local:6379" >> private/redis/.env
    fi
    kubectl create secret generic redis-acl-secret --from-env-file=private/redis/.env -n redis --dry-run=client -o yaml > ../homelab-argo/private/redis/redis-acl-secret.yaml
    kubeseal -f private/redis/redis-acl-secret.yaml -w redis/sealed-redis-acl-secret.yaml --namespace redis --name redis-acl-secret

external-dns-secret:
    ./scripts/secrets/external-dns-cloudflare

storage-backup-check:
    #!/usr/bin/env bash
    set -euo pipefail
    bash scripts/storage-backup-check.sh
