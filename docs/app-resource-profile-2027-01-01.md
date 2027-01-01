# Custom app resource profile: 2027-01-01

This is a pre-tune baseline from the live `default` Kubernetes context. It
records Kubernetes container metrics, Prometheus CPU and memory series, Shot's
queue status endpoint, and recent Tempo spans. It contains no request URLs or
request payloads.

## Baseline

| App | Live container use | 24h / recent trend | Findings |
| --- | --- | --- | --- |
| Shot | API: 4 pods at about 220 Mi each; workers: about 895 Mi total. Workers used about 676m CPU in the spot sample. | Worker CPU averaged 0.69 cores over 24h; 6h per-pod means were 0.332 and 0.357 cores. Worker memory averaged about 763 Mi total. | `/queue/stats` reported 0 queued, 0 processing, and 4 completions in the last hour. Average processing time was 0.946s. Recent traces were mostly Redis queue polls. |
| Dropper | The sample caught a rollout: four app pods were visible against three desired replicas, using about 1.3 Gi total; two new pods briefly used about 1.7 CPU cores combined. | Deduplicated Prometheus series averaged about 1.7 Gi memory and 0.29 CPU cores over 24h. | Recent traces were mostly health checks, with low request durations. The rollout explains the temporary CPU burst; retain this as a separate data point. |
| Stillframe | 581 Mi and 868m CPU in the spot sample. | About 576 Mi and 0.65 CPU cores averaged over 24h. Recent HTTP spans had a 2ms median and 27ms maximum among the sampled traces. | The recent HTTP trace sample does not explain the sustained CPU use; background indexing or media/model work is a stronger profiling target. |
| Kokoro | 1,300 Mi and 1m CPU in the spot sample. | About 1.28 Gi memory and negligible CPU averaged over 24h. | No Tempo traces matched the `kokoro` service name. Memory is consistent with the loaded speech model baseline; no worker setting was changed. |

Prometheus has multiple kubelet scrape targets. Container series were
deduplicated by pod and container before aggregation. CPU averages represent
observed usage, not requests or limits. The live sample is a momentary
`kubectl top` reading and includes a Dropper rollout.

## Shot worker tune

Keep both worker replicas for availability, but cap each at two queue workers
and two concurrent renders, with one postprocessor. The queue was empty and
the observed six-hour CPU average left headroom, so the lower concurrency
should reduce peak browser memory and CPU contention without removing a worker
replica. The API deployment remains unchanged.

## Next inventory

After this setting is active and has had time to settle, compare the same
container-level CPU and memory windows, Shot queue depth and completion rate,
and app trace durations. For Stillframe, add process-level samples or
background-work counters before changing its worker count. For Dropper, compare
steady-state data outside a rollout. For Kokoro, record model load and idle
eviction state alongside memory.
