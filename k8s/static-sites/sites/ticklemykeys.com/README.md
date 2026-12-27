# Tickle My Keys

Uses the shared static-site ApplicationSet and nginx hostPath webroot. Content
is built from the private TickleMyKeys website repository and deployed into
the proposed NAS webroot; do not copy private source material into this GitOps
repository.

Before merging, confirm the webroot exists on falcon3 and contains a
complete release. Render this overlay using the repository's
`just static-sites-validate` or `kubectl kustomize k8s/static-sites/sites/ticklemykeys.com`.
Once Argo is healthy, test the exact origin with host routing and HTTPS before
changing any DNS records. Existing ExternalDNS is create-only, so existing
Cloudflare Pages records must be cut over separately and only after testing.
Actual NAS/cluster/DNS changes have not been made by this PR.

The existing shared base makes the same ingress and forwarding assumptions
as the other static sites; verify the apex host and tunnel routing explicitly.
