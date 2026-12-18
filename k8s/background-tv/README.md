# Background TV (staged)

Manual-sync Argo CD registration for `tv.wayl.one`. The manifests are derived
from the Background TV deployment templates, with no application source,
credentials, media, or private catalog. The deployment is intentionally scaled
to zero, the image is a placeholder, and neither ingress file is in the
Kustomization. Do not enable autosync.

## Activation checklist

- Build the application from its trusted repository, push it to an approved
  private registry, and replace the placeholder with the actual digest. If
  required, provision a pull secret in the namespace (never check it in).
- Provision `background-tv-media` in the destination namespace using the
  approved media backing storage. The application mounts it read-only; UID
  65532 must be able to read it. Configure channels and kiosk names.
- Keep the separate Longhorn state PVC writable by UID 65532. Verify there
  is one instance only; the state is single-writer and should survive restarts.
- Register the app and `background-tv:manage` permission in hlab-auth.
  Verify ForwardAuth emits the authenticated user ID and exact scope.
- Verify Traefik pod namespace, labels, and source CIDRs and ensure the live
  CNI enforces NetworkPolicy. Confirm non-Traefik pods cannot reach the service.
- Confirm DNS, TLS, and the certificate issuer. Include `ingress.yaml` only
  after validating the protected routing. Include `ingress-tunnel.yaml` only
  when a trusted HTTPS tunnel is verified and its HTTP entrypoint is not
  publicly reachable in plaintext.
- Scale to one replica, review the Argo diff, then manually sync. Test that
  anonymous or insufficiently scoped requests cannot control the server, paired
  displays cannot control other devices, playback works, and pairing and
  display preferences survive restarts. Do not loosen authentication or network
  controls to make a failing test pass.

The source for this deployment is the public GitOps repository, so Argo CD
does not need credentials for the private application source repository.
Only the container image needs a private registry pull path.
