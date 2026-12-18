# Background TV

Manual-sync Argo CD deployment for `tv.wayl.one`. Cloudflare Tunnel terminates
public HTTPS and forwards to Traefik's `web` entrypoint. The app image is pinned
by digest. The media claim maps the read-only `/media/iconic-action-sports`
directory from Jellyfin's Falcon 3 media disk. Registry credentials are
provisioned in the namespace outside Git. Do not enable autosync.

## Runtime layout

- `background-tv-media` is a read-only hostPath PV on `falcon3` for
  `/mnt/main/media/media/iconic-action-sports`.
- `/data` uses the separate Longhorn `background-tv-state` claim.
- The `background-tv-registry` pull secret is created from the cluster's
  existing registry credential and must not be committed.
- Human control routes require the `background-tv:manage` scope through
  hlab-auth. Pairing and display routes use the app's scoped pairing cookies.
- The tunnel ingress uses Traefik's HTTP entrypoint inside the cluster; public
  clients reach it through the HTTPS Cloudflare Tunnel.

The source for this deployment is the public GitOps repository, so Argo CD
does not need credentials for the application source repository.
