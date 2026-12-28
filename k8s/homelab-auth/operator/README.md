# Operator-managed Auth network policies

Apply [network-policy.yaml](network-policy.yaml) from the release checkout before deploying HLab Auth. The Auth Argo project does not manage NetworkPolicy resources.

```sh
kubectl apply --server-side -f k8s/homelab-auth/operator/network-policy.yaml
```

The Auth HTTP listener accepts traffic from the Traefik deployment in `kube-system`. Auth pods can reach the metadata listener and Redis. Verify those connections and confirm an unrelated pod cannot reach the Auth HTTP listener or Redis.
