# Operator-managed Auth network policies

Apply [network-policy.yaml](network-policy.yaml) from the release checkout before deploying HLab Auth. The Auth Argo project does not manage NetworkPolicy resources.

```sh
kubectl apply --server-side -f k8s/homelab-auth/operator/network-policy.yaml
```

The Auth HTTP listener accepts traffic from the Traefik deployment in `kube-system`. Auth pods can reach the metadata listener and Redis. Verify those connections and confirm an unrelated pod cannot reach the Auth HTTP listener or Redis.

## Check passkey sign-in after changing the Redis ACL

The Python Redis client sends `INCRBY` for the login rate limiter. The Redis readiness probe checks connectivity. Run this check after deploying an ACL change to exercise rate limiting and challenge storage through the browser's endpoint.

```sh
curl -fsS -H 'Content-Type: application/json' --data '{}' \
  https://auth.waylonwalker.com/api/v1/auth/passkeys/login/challenge |
  jq -e '.challenge_id and .challenge'
```

Update the Redis deployment's `hlab-auth.wayl.one/redis-acl-revision` annotation when changing the sealed ACL so Redis starts with the new rules.
