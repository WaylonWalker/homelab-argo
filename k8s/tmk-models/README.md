# TMK Models — isolated MVP

Only merge a reviewed release with its immutable source commit and all
exact file hashes pinned. The current manifest and mount are pinned to
source commit `5e833b15385e3718264eb9cb92cb834ca9668bc7`.

The private source repo remains the existing Tickle My Keys website repository.
The new, one-shot `tmk-models-source` Argo app runs in the existing
`ticklemykeys-com` namespace solely to access the read-only deploy key already
authorized for that same repository. It does not edit the active site builder,
site ConfigMap, NGINX routes, wildcard router, or site PVC. It reads exact
Git blobs and materializes only the reviewed application runtime files, never
the Git checkout, secret, other website source, or private model library.
The public GitOps repo contains only deployment instructions and file hashes.

The new `tmk-models` app has its own namespace, Longhorn 5Gi RWO persistent
data/cache PVC, ClusterIP service, and exact host route. It mounts the
commit-specific NAS bundle read-only on falcon3. The runtime mounts no
credentials, has no service account token, runs as nonroot with read-only root
filesystem and denied network egress. No printer/farm/payment network actions
are allowed. New slicing jobs are limited to the application's checked
diagnostic fixture; real Orca and arbitrary uploads require separate design
and approval. The temporary runtime storage is bounded.

## Repeatable release sequence

The source staging and runtime promotion are intentionally **two separate
reviewed commits**. Never selectively sync individual runtime resources:
[Argo CD PreSync hooks are skipped during selective sync](https://argo-cd.readthedocs.io/en/latest/user-guide/sync-waves/).

1. From a checkout of the public GitOps repository based on fetched main,
   pin a new source commit with:

   ```sh
   python3 k8s/tmk-models-source/pin_release.py stage SOURCE_COMMIT      --source-repo /path/to/private/website
   ```

   The committed explicit `k8s/tmk-models-source/allowlist.json` lists
   the reviewed runtime files. For approved editorial additions, only add
   exact approved paths (e.g. `backend/editorial/receipt.json` and each
   individual `backend/editorial/filename.webp`) in the stage PR. Missing
   or extra manifest paths, arbitrary paths, symlinks and unapproved files
   are rejected; previous immutable staged bundles are not altered.
   This reads exact Git objects at the full commit, rejects symlink/submodule
   blobs, and hashes the approved runtime allowlist. If the agent only has
   an independently verified runtime directory, use
   `--verified-runtime-dir DIR --upstream-blob-proof PROOF.json`, where
   the proof is the exact trusted remote readback, with fields `commit`
   and `blobs` mapping each relative file path to its Git blob SHA1.
   Only the source-stage Job and release manifest change. Run
   `python3 k8s/tmk-models-source/test_publish.py` and
   `python3 k8s/tmk-models/test_release.py`, render both overlays, review
   the stage-only diff, then merge. The source Job retains the previous
   immutable NAS release and atomically creates the new one. The running
   app, service, ingress and persistent cache remain untouched.

2. If cluster logs are accessible, verify the Job's exact
   `STAGED commit=… manifest_sha256=…` receipt. Fetch latest main into a new
   promotion branch. Promote the reviewed stage manifest explicitly:

   ```sh
   git fetch origin main
   python3 k8s/tmk-models-source/pin_release.py promote      --manifest-sha256 REVIEWED_MANIFEST_SHA256      --current-commit CURRENT_LIVE_SOURCE_COMMIT
   ```

   Promotion refuses a mismatch or a stage Job/manifest not merged in
   fetched `origin/main`. Only Deployment and PreSync Job pins change for an unchanged contract; reviewed new contract checks are part of this runtime promotion.
   The release gates do not infer a stage receipt from a successful Git
   merge. The separate source stage must be independently verified by the
   runtime hook before the actual Deployment is applied. Review and merge
   the runtime promotion as a separate commit.

3. Argo applies a dedicated deny-all preflight NetworkPolicy (PreSync wave
   -1), then a nonroot PreSync Job (wave 0) in the Models namespace.
   The Job mounts the exact staged directory using read-only
   `hostPath: Directory`, never creates it, and checks the same source
   verifier prefix as the Deployment. It starts the reviewed server
   bound only to loopback and exercises health/readiness, diagnostic-only
   catalogue and profile, and asset byte hashes. For explicit approved
   editorial WebP files, the catalogue must list exactly the approved
   digests and same-origin artifact URLs; each response must match its
   staged image/webp MIME, byte length and SHA256. The document-route release separately verifies the exact twelve approved revision image bindings, empty historical artifacts, no real release/geometry, served exact SSR root, canonical family/part bodies, canonical 174-URL sitemap, and genuine 404s. The owner-approved native preview set is exactly four digest-bound real GLBs with current revision HOLD, no raw CAD or print geometry; synthetic diagnostic GLB remains separately pinned. PreSync checks exact served MIME, bytes, triangle metadata and bounds, historical absence, and same-origin preview module bytes. The live checker pins the independently computed served root SHA for this exact source (not the static shell hash). The Job has fresh bounded
   emptyDir state, no credentials/token, no production PVC, no service
   labels, no ingress and no egress. Bounded deadline and retry prevent
   a never-staged candidate from hanging indefinitely. On a failed/missing
   stage, the PreSync failure prevents application of new runtime manifests;
   the old release remains serving with the old cache. On success, the
   PreSync log records `PREFLIGHT_OK commit=… manifest_sha256=…`.
   The normal Recreate Deployment then starts the exact new release.
   This preserves the single SQLite writer, but involves a short service
   interruption during actual replacement. The hook is a preflight gate,
   not an atomic zero-downtime guarantee or a test of live DB migrations.

4. Verify actual HTTPS edge identity from the known expected manifest:

   ```sh
   python3 k8s/tmk-models/check_live.py k8s/tmk-models-source/release.json
   ```

   Future backend releases should include the public (already GitOps)
   verified manifest SHA256 as `manifest_sha256` in existing
   `/readyz` JSON. No new public route or private information is necessary.
   The checker requires both this actual backend identity and matching
   HTML/assets before claiming exact live release. The original deployment
   lacks the identity field: asset matches are labelled PARTIAL (exit 2),
   not proof of a backend-only update. HTTP failure/digest mismatch exits
   1. Actual 200 readiness is necessary, not sufficient for exact release
   identity. Existing wildcard and exact host behaviour requires no DNS
   changes.

## Rollback and cache safety

If preflight fails, keep the old live release and inspect the isolated
Job logs if available. Fix/stage a new immutable candidate; don't modify
or delete the live service or cache. Argo retries bounded transient
failures; if another sync is necessary, make a reviewed source-stage
or runtime-only Git commit to trigger automated sync. Do not selectively
sync the Deployment because it bypasses the guard.

If a promoted candidate fails after Recreate, revert only its **runtime**
promotion commit, retaining the separate source-stage commit and both
immutable release directories. The previous pinned Deployment and hook
are restored from Git. The production Longhorn PVC is retained and never
mounted by the PreSync Job. This makes rollback safe for unchanged and
backward-compatible SQLite schemas; destructive or incompatible
migrations require a separately reviewed backup/migration/rollback plan
before promotion. Preflight on an empty state cannot prove migration of
existing production data. A new release with schema changes must not
silently mutate the old cache.

Never delete the source bundle directories or data PVC as part of a
normal promotion/rollback. Don't use the unrelated main TMK site or the
private 3D library as cache storage.
