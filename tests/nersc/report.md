# NERSC TaskFarmer campaign report

Prepared: November 20, 2026. Status: initial measurements recorded; scaling runs planned.

## Introduction

This report evaluates how to run CLAS12 simulation submissions on NERSC Perlmutter using TaskFarmer
and Podman-HPC. The first objective is to compare two container layouts under the same workload:
layout B creates a separate container for every simulation task, while layout C shares one container
among the tasks on each worker node. The second objective is to validate execution at 500 tasks and
then prepare a 10,000-task submission.

Each task requests 5,000 events and executes GEMC, reconstruction, HIPO integrity checks, DST creation,
and a Pelican upload to JLab. The current benchmark uses GEMC's internal electron generator; despite
the `clasdis` workflow name, it does not run the external clasdis generator. A production portal
submission must use its own generated nodescript, input data, and configuration.

A TaskFarmer task is one simulation workflow. It is not a separate Slurm allocation. The allocation
contains one TaskFarmer manager node and one or more worker nodes; `THREADS` controls the concurrent
workflow slots on each worker. TaskFarmer assigns more work as slots become available.

| Campaign size | Events requested per task | Total requested events |
|---|---:|---:|
| B/C comparison | 5,000 | 500,000 for 100 tasks |
| Scaling pilot | 5,000 | 2,500,000 for 500 tasks |
| Large submission | 5,000 | 50,000,000 for 10,000 tasks |

Requested events are not a measured count of successfully processed events. Record processed-event
counts and validated output results separately when those measurements become available.

## Evidence and current status

The initial results below come from the supplied NERSC stdout, stderr, Slurm accounting, and reported
JLab output checks. They have not been independently queried from NERSC or JLab. Current implementation
details come from this checkout. Pending entries must be filled from subsequent runs rather than inferred.

| Run | Slurm ID | Tasks | Successes | Driver elapsed | Outcome |
|---|---|---:|---:|---|---|
| Original B | 61609884 | 100 | 97 | 4,777 s | Three reconstruction failures |
| Original C | 61609889 | 100 | 0 | 606 s | Startup collisions and unfinished workflows |
| C startup trial | 61656225 | 2 | 2 | Not supplied | Both files reached JLab; cleanup failed |
| Updated full C | Not recorded | 100 | Pending | Pending | Awaiting results |
| Matched successful B | Not recorded | 100 | Pending | Pending | Rerun if needed for comparison |

### Original B run

The batch summary reported `Completed: 97/100`. Three task errors returned code 207, which the shared
wrapper defines as reconstruction failure. The underlying recon-util errors still require the
individual task logs. The reported count of 98 files at JLab has not been reconciled with the 97
successful task records; compare the expected task IDs and exact HIPO filenames before using a file count.

The driver measured 4,777 seconds, or 79 minutes 37 seconds, across two allocated nodes. That interval
corresponds to approximately 2.65 allocated node-hours and 73.1 successful workflows per worker-node-hour.
These are derived from the driver interval, which excludes campaign preparation and later cleanup.
Use Slurm allocation elapsed time for the complete allocation cost, and report failures and retries too.

### Original C run

Several tasks tried to create the same named container and returned 125 because the name was already
reserved. Other tasks entered the container and started GEMC; therefore `0/100` means no successful
completions, not that no work started. TaskFarmer returned while workflows were unfinished. The driver
then failed the campaign and attempted shared-container cleanup, whose Slurm step also returned 125.

The exact cause of TaskFarmer's return after roughly ten minutes remains unresolved. The available
accounting does not identify a Slurm walltime or out-of-memory termination. A task-dependent `TMPDIR`
was a possible weakness in the old lock placement, not a confirmed explanation of the production race.

### C startup trial and implemented changes

The two-task trial completed both workflows and produced two files at JLab. Its overall allocation
and workload step were `COMPLETED`; the subsequent cleanup step failed with a container-monitor error.
This validates the revised startup path at two concurrent tasks. It does not validate 100-way or
multi-node worker concurrency, nor the cleanup change introduced after the trial.

Upcoming in the next release, the checkout includes:

- One startup lock path per campaign and host, independent of task-specific temporary directories.
- Separate handling of absent containers and container-lookup errors, plus an exec readiness check.
- Closed lock descriptors in Podman child processes to prevent monitor inheritance.
- Explicit TaskFarmer return-code logging and configurable fresh campaigns of 1 through 100 tasks.
- A removal check after a failed container stop; only confirmed absence overrides the stop error.

Local mocked regression checks cover concurrent startup, token reuse, failure propagation, and cleanup
postconditions. Real Podman-HPC behavior and scratch-filesystem locking still need runtime validation.

The trial recorded `mem=975604M` across two nodes, approximately 953 GiB total or 476 GiB per node if
evenly allocated. Its workload `MaxRSS=6117676K` is approximately 5.83 GiB for the largest reported
Slurm-task memory peak. This is neither a whole-allocation memory total nor a proven per-workflow
requirement. Do not extrapolate it directly to 100 concurrent workflows.

## B/C comparison method

Run both layouts with 100 tasks, 5,000 requested events per task, two allocated nodes, and `THREADS=100`.
Keep task IDs, seeds, image contents, CLAS12 versions, reconstruction settings, and output validation
unchanged. Record the repository revision, container image digest, module/configuration versions,
TaskFarmer version and settings, node names, and campaign path for every run. A mutable image tag or
CVMFS path alone does not establish identical software contents.

B renews upload credentials in each task container; C shares a token initialized in its node container.
The end-to-end comparison therefore includes credential handling as well as container lifecycle costs.
Use stage timings to distinguish launch, physics, and upload differences, and repeat matched runs before
drawing a stable performance conclusion.

| Measurement | B baseline | Updated full C | Matched successful B |
|---|---|---|---|
| Slurm ID | 61609884 | Pending | Pending |
| Successful / failed / no-result tasks | 97 / 3 / 0 | Pending | Pending |
| TaskFarmer return code | Not supplied | Pending | Pending |
| Driver elapsed seconds | 4,777 | Pending | Pending |
| Allocation elapsed and node-hours | Pending | Pending | Pending |
| Validated JLab outputs | Reconcile reported 98 files | Pending | Pending |
| Launch-delay distribution | Pending | Pending | Pending |
| GEMC / reconstruction / upload timings | Pending | Pending | Pending |
| Memory accounting and CPU utilization | Pending | Pending | Pending |
| Cleanup result | Per-task containers | Pending | Pending |

An unfinished or failed campaign remains useful reliability evidence. Its elapsed time cannot establish
a speed advantage over a campaign completing all 100 workflows. Compare successful-output throughput,
failure rate, retry cost, and total allocation cost, then repeat B successfully if needed.

## Plan for 500 tasks

The proposed pilot uses five worker nodes plus one manager, with up to 100 concurrent workflows per
worker. It requests 2.5 million events and tests shared-container startup on multiple hosts, scheduling,
CVMFS access, upload load, memory use, and container cleanup. It permits up to 500 active workflows.
An optional repeat with fewer slots can test dispatch and reuse across multiple tasks per slot.

Before this pilot, complete the full C comparison and raise the driver's current 100-task limit with
validation and regression coverage. Confirm that the installed TaskFarmer module uses the intended
manager/worker placement and `THREADS` behavior across six nodes. Size walltime from the observed C
task-duration tail and transfer time, and check that token lifetime covers the allocation.

The following is a planned command, not supported by the current task-count limit. Two hours is a
provisional request that must be checked against the full C results and applicable queue limits:

```shell
module load taskfarmer
mkdir -p full-c
unset SIMGRID_FULL_CAMPAIGN SIMGRID_FULL_PREPARE_ONLY
SIMGRID_FULL_TASKS=500 THREADS=100 sbatch --nodes=6 --time=02:00:00 full-c.sbatch
```

Accept the pilot when all 500 tasks have successful results, all 500 unique expected outputs are
validated at JLab, all worker containers are cleaned up or their state is explained, and accounting
shows no memory exhaustion. Record any retries, transfer bottlenecks, missing status records, and
uneven worker utilization. Reconcile the task list, result records, and uploaded filenames explicitly.

## Plan for 10,000 tasks

Use one durable campaign with a 10,000-task queue. Keep total task count independent from concurrency:
for example, 20 workers with 100 slots each allow about 2,000 simultaneous workflows while TaskFarmer
continues dispatching from the remaining queue. A shared container is reused on each worker node.
Choose the actual node count and walltime after the 500-task pilot, within available project resources
and queue limits. Preserve the same campaign across allocations if one allocation cannot finish it.

The following work is required before treating this as a production submission:

1. Support and validate larger task lists, including 500 and 10,000 tasks.
2. Give the submission and each task stable identities, seeds, and output destinations across retries
   and allocations. Current output names and JLab paths include the changing Slurm allocation ID.
3. Record attempts separately, verify existing outputs before skipping completed work, and bound retries
   with backoff and failure classification. Do not retry deterministic configuration errors indefinitely.
4. Implement or verify a drain mechanism that stops new dispatch early enough for active tasks to finish.
   The current early TERM handler terminates TaskFarmer; it does not provide a drain period or checkpoint.
5. Renew shared credentials before expiration without concurrent writers, and handle renewal failures.
6. Measure and control transfer concurrency separately from physics concurrency if JLab uploads bottleneck.
7. Budget scratch space for retained DSTs, active intermediates, and logs. Clean successful working data
   only after verified transfer, preserving campaign state needed for recovery and analysis.
8. Exercise interruption, restart, upload failure, and token-renewal failure before the large campaign.

### Preliminary capacity estimates

Let `r` be measured successful workflows per worker-node-hour and `W` the worker count. The idealized
duration is `tasks / (r * W)` hours. Include the manager in allocated node-hours as `(W + 1) * hours`.
Use measured C pilot throughput for the final resource request.

The estimates below use the incomplete B baseline of approximately 73.1 successes per worker-node-hour.
They assume proportional scaling and do not model additional retries, transfer saturation, queue wait,
startup imbalance, or the final task-duration tail. They are planning estimates, not measured C results.

| Tasks | Workers | Total nodes | Estimated driver hours |
|---:|---:|---:|---:|
| 500 | 5 | 6 | 1.4 |
| 10,000 | 10 | 11 | 13.7 |
| 10,000 | 20 | 21 | 6.8 |
| 10,000 | 50 | 51 | 2.7 |
| 10,000 | 100 | 101 | 1.4 |

A possible 20-worker resource request is shown below. It is gated on the implementation and pilot
checks above, a measured throughput supporting the walltime, and permission under the applicable QOS:

```shell
SIMGRID_FULL_TASKS=10000 THREADS=100 sbatch --nodes=21 --time=08:00:00 full-c.sbatch
```

## Execution record

Update this table after each submitted campaign. Retain failed runs as separate entries rather than
replacing them with a later successful result.

| Campaign | Status | Slurm ID | Workers | Task results | Uploaded outputs | Elapsed |
|---|---|---|---:|---|---|---|
| Full C comparison | Results pending | Pending | 1 | Pending | Pending | Pending |
| 500-task pilot | Planned; driver limit blocks it | Pending | 5 proposed | Pending | Pending | Pending |
| 10,000-task submission | Planned; changes needed | Pending | To select | Pending | Pending | Pending |

For each run, add the execution date, software provenance, allocation/node details, scratch campaign
path, JLab destination, submitted command, TaskFarmer return code, failure classification, retry counts,
stage timings, memory observations, and cleanup outcome. Record the decision to proceed, repeat, or fix
an issue, with the evidence supporting it. No 500- or 10,000-task execution has been reported yet.

### Evidence collection

Run from the NERSC submission directory with the actual allocation ID:

```shell
job_id=61656225  # Replace for each campaign.
campaign="$SCRATCH/simgrid/full-c/$job_id"  # Use the printed path for resumed/overridden campaigns.
cat "full-c/full-c-$job_id.out"
tail -n 80 "full-c/full-c-$job_id.err"
sacct -X -j "$job_id" --format=JobID,State,ReqMem,AllocTRES%80
sstat --allsteps -j "$job_id" --format=JobID,NTasks,AveRSS,MaxRSS,MaxRSSNode
sacct -j "$job_id" --format=JobID%25,State%25,ExitCode,Elapsed,MaxRSS,MaxRSSNode
```

Use `sstat` while the allocation is running and `sacct` for recorded allocation/step results. Use the
[task-count procedure](README.md#count-successful-and-failed-bc-tasks-during-or-after-a-run) for the
simulation outcomes; Slurm step counts are not TaskFarmer task counts. Missing records are unknown,
not successful. Accounting memory peaks are not instantaneous whole-node totals; see the
[memory-accounting guide](README.md#memory-requests-live-usage-and-completed-job-accounting).

Slurm logs live under the submission directory. Task logs, results, script snapshots, TaskFarmer
progress, and retained outputs live under the scratch campaign by default. Keep the complete campaign
while diagnosing or resuming it. A successful upload does not automatically delete its scratch copy.

## Conclusions to update after execution

- B/C reliability and performance conclusion: pending matched full-workload results.
- Multi-node scheduling, transfer, and cleanup conclusion: pending the 500-task pilot.
- Selected 10,000-task resources, recovery behavior, and final delivery: pending implementation and execution.

Implementation walkthroughs are in the [B guide](README_b.md) and [C guide](README_c.md). This report
records campaign evidence and decisions; the [main README](README.md) contains operational commands.
