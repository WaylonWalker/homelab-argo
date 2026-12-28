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

## Blog hostname

The source of truth is `https://ticklemykeys.com/blog/`. The alias
`blog.ticklemykeys.com` has its own Ingress and two site-scoped Traefik
RedirectRegex middlewares. The shared nginx configuration and apex
Ingress are unchanged. The existing tunnel forwards unmatched HTTP
hosts to Traefik; nevertheless confirm the actual tunnel and Cloudflare
edge before changing public records.

These are deliberately temporary (302 for GET/HEAD) redirects until the
real origin has passed the following matrix. Switch to permanent only
after testing, to avoid caching an unverified redirect.

```text
alias request                         canonical Location
/                                     https://ticklemykeys.com/blog/
/?q=fit                               https://ticklemykeys.com/blog/?q=fit
/blog                                 https://ticklemykeys.com/blog/
/blog?x=1                             https://ticklemykeys.com/blog/?x=1
/blog/                                https://ticklemykeys.com/blog/
/research/screwed-halves/?x=1          https://ticklemykeys.com/blog/research/screwed-halves/?x=1
/blog/research/screwed-halves/?x=1     https://ticklemykeys.com/blog/research/screwed-halves/?x=1
```

After staging the NAS release, render the overlay and check that the
apex Ingress still names `ticklemykeys.com`, the alias Ingress names
`blog.ticklemykeys.com`, both point to the namespaced `web` Service,
and the two Middleware objects share the site namespace. Run
`just static-sites-validate`. Once the application is staged and the
origin IP is known, test redirects using the origin without following
redirects or changing public DNS:

```sh
curl -sSI -A 'TMK-origin-check' -H 'Accept: text/html' -H 'X-Forwarded-Proto: https' -H 'Host: ticklemykeys.com' "http://ORIGIN_IP/blog/"
curl -sSI -A 'TMK-origin-check' -H 'Accept: text/html' -H 'X-Forwarded-Proto: https' -H 'Host: blog.ticklemykeys.com' "http://ORIGIN_IP/"
curl -sSI -A 'TMK-origin-check' -H 'Accept: text/html' -H 'X-Forwarded-Proto: https' -H 'Host: blog.ticklemykeys.com' "http://ORIGIN_IP/blog/research/screwed-halves/?x=1"
```

Confirm the apex responds with actual staged content, alias responds
with the exact HTTPS Location, and no redirect is applied to the apex.
Repeat through the actual trusted tunnel/edge before the final cutover.
Keep existing Pages DNS and unrelated app/mail records in place until
the staged origin is verified. A local static regex matrix check does
not prove cluster routing or TLS; this PR remains draft until actual
NAS staging and manifest validation complete.

The shared nginx configuration intentionally negotiates .txt/.ansi for terminal
clients and redirects ordinary HTML when the trusted forwarded scheme is not
HTTPS. The site-only readiness patch requests HTML with a forwarded HTTPS
scheme; the explicit smoke-test user agent avoids curl's .ansi negotiation.
Check the actual HTTPS response (without overriding scheme or Host) through
the intended edge before cutover. The shared nginx immutable CSS/font/SVG
cache also means asset URLs must change when their content changes.

## Wildcard hostname

`*.ticklemykeys.com` has its own Ingress and a site-scoped Traefik
RedirectRegex middleware. Unlisted subdomains, including `www`, redirect
to the same path on `https://ticklemykeys.com/`. The apex Ingress and the
`blog.ticklemykeys.com` alias stay more specific and keep their own
routers. `app.ticklemykeys.com` remains on its existing Fly CNAME and
must not be pointed at the tunnel.

These redirects are temporary until the public edge has been verified.

## Homelab rebuild watcher

`builder.yaml` adds a falcon3 poller that clones the private site repo with
the read-only `tmk-source-ssh` deploy key, rebuilds with the site scripts,
and stages a NAS release. `autoActivate` is `1`, so each successful build of
`main` goes live. Set it to `0` to stage only. Bump the
`tmk-builder/config-revision` pod annotation whenever the ConfigMap changes.
Create the secret out of band; do not commit the private key.

## Explicit DNS hold

The apex, blog, and wildcard Ingresses opt out of ExternalDNS with the
documented controller annotation (current and legacy prefixes) so even a
missing record cannot be created during origin validation. Existing
create-only policy additionally prevents updating existing records. Keep
the opt-out through the separate owner-approved manual DNS cutover; only
change it later if intentional ExternalDNS ownership is wanted. Apex and
blog already have Cloudflare Pages records, so create-only cannot move
them. A missing `*.ticklemykeys.com` record can be created later, after
the hold is lifted or the record is added by hand.
See https://kubernetes-sigs.github.io/external-dns/latest/docs/annotations/annotations/#external-dnskubernetesiocontroller.
