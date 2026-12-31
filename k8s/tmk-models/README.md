# TMK Models — isolated MVP

Only merge a reviewed release with its immutable source commit and all
exact file hashes pinned. The current manifest and mount are pinned to
source commit `d968850d4cd356febdabd970ce86efbd48ee5815`.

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

## Release sequence

1. From the **exact reviewed source commit**, generate SHA256 for its explicitly
   allowlisted regular Git blobs under the correct source prefix, populate
   `k8s/tmk-models-source/release.json` and name the Job
   `tmk-models-stage-<first12commit>`. Pin the same full commit and bytewise
   manifest SHA256 in the Deployment, and use the corresponding full commit
   path in the hostPath. The commit must already be reachable in the private
   website Git repository. The release manifest is the exact file bytes.
2. Run `python3 k8s/tmk-models-source/test_publish.py`, parse YAML, and render
   both overlays with Kustomize. Check image/runtime compatibility. Commit
   only the source staging Application/overlay to main first. Wait for Argo
   and inspect the completed Job's single `STAGED commit=… manifest_sha256=…`
   line. The script rejects missing/mismatched digests, unexpected files,
   symlinks, and an unverified commit. It atomically renames a verified bundle;
   it never silently overwrites a previous release.
3. Merge the separately reviewed runtime Application/overlay. If access to
   the staging Job is unavailable, the runtime fails closed while the exact
   commit directory is absent or invalid: the hostPath is Directory (not
   DirectoryOrCreate), the startup verifier checks the exact manifest and
   every file before starting Python, and the Service has no ready endpoint
   until the readiness probe passes. The new exact hostname may return
   unavailable until then. Wait for rollout; confirm startup/readiness
   probes, service, mounted source and persisted cache.
4. Test origin host routing and `/healthz`, `/readyz`, UI, and read-only
   catalogue/diagnostic endpoints. Public `models.ticklemykeys.com` was seen
   redirecting to apex via the existing wildcard on Dec 31. The exact
   priority-200 Ingress is opt-out from ExternalDNS and requires **no new DNS
   changes** if the already-working wildcard/tunnel continues to serve it.
   Verify the real HTTPS edge URL after rollout. If no route exists, do not
   modify apex, wildcard or unrelated DNS records; report the narrow blocker.

The source Job uses the already-running site builder image tag. Exact Python
version and lifecycle behavior must be confirmed via the staged Job logs /
runtime readiness; a local synthetic test does not prove a cluster rollout.

## Rollback

Revert the exact runtime GitOps commit / restore previously verified full
commit, manifest and bundle path. A source staging failure is not a reason to
modify live routes. Keep immutable old source bundles for rollback. Do not
delete the retained cache PVC or the primary site data. Since no DNS records
are changed, removing only the Models route restores wildcard behavior.
