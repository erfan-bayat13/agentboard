# Demo scenarios

Proposal for G1 · D3 · 2026-12-31

Everything here is synthetic. No model, GPU, test or training job ran to produce these values. F1 can load the inputs and compare the results with the expected tables. Records follow the [D2 contract](contract.md), and the story and names follow the [D1 layouts](layouts.md). Both are still drafts.

| Case | Project | Tests |
| --- | --- | --- |
| [Overnight research](#overnight-research) | `training-lab` | Several threads, a run that outlives its session, a blocker and a broken constraint |
| [Solo Git project](#solo-git-project) | `my-tool` | Useful output from Git alone, with everything else unknown |

**Conventions.** Times are UTC. Codes such as `T2` name an exact file state. Replace each code in `observed` with the full SHA-256 from the file tables. Files use LF line endings and end with one newline.

# Overnight research

## Story

A researcher checks the board on Dec 30 at 18:10 and returns on Dec 31 at 08:40. Overnight, a 12-hour GPU run ends after its worker has left. Benchmarking is waiting on a CUDA kernel, and the kernel's author has a question. The coordinator reports that training used AdamW although the researcher had accepted "Keep SGD".

The researcher should be able to answer three questions:

1. What blocks benchmarking? The kernel does not match the CPU reference at batch 64.
2. Did training respect my constraint? The coordinator says no, and the diff shows the change.
3. What needs me? The kernel question, the optimizer conflict and the changed `train` function I marked as critical.

## Timeline

| Time | What happens | Records |
| --- | --- | --- |
| Dec 29 16:00–16:33 | Workstreams, REQ-01, the critical target and 14 milestones are set up | `ov-01`–`ov-21` |
| Dec 30 17:40–17:48 | Three threads open | `ov-22`–`ov-24` |
| 17:50 | Run `a1b2c3d4e5f6` starts | run row |
| 18:02 | Diagnosis tokens reported | `ov-25` |
| **18:10** | **Researcher's last visit** | visit, `through_seq` 25 |
| 18:20 | Worker reports switching to AdamW | `ov-26` |
| 18:24–18:40 | Tokens, then a smoke test pass | `ov-27`, `ov-28` |
| 18:45 | `exp-07` starts | `ov-29` |
| 19:01–19:02 | Thread moves to review and its run finishes | `ov-30`, `ov-31` |
| 20:00 | Run `0f1e2d3c4b5a` starts | run row |
| 20:12 | First kernel draft reported | `ov-32` |
| 20:20 | Design tokens reported | `ov-33` |
| 21:05 | CUDA skill loaded, reported at 21:06 | `ov-34` |
| 21:36–21:37 | Kernel test fails, tokens reported | `ov-35`, `ov-36` |
| 21:38 | `ov-36` is delivered again | no new record |
| 21:40 | Benchmarking blocked, kernel thread asks a question | `ov-37`, `ov-38` |
| 21:45 | Kernel run finishes | `ov-39` |
| 23:30 | Shard validation reported done | `ov-40` |
| Dec 31 06:45 | `exp-07` ends, reported at 06:50 | `ov-41` |
| 07:05–07:08 | Coordinator flags the conflict, reports tokens and writes a briefing | `ov-42`–`ov-44` |
| **08:40** | **Researcher returns** | `generated_at` |

## Files

Start from an empty Git repository. Commit `.gitignore`, `train.py` at `T1` and `tests/test_attention.py` at `V1` before Dec 29 16:00. Make no later commits. `.gitignore` contains the single line `data/shards/`.

| When to write | File | State | SHA-256 |
| --- | --- | --- | --- |
| Initial commit | `train.py` | `T1` | `a8eb76fa496f4fb5767fd3efd947078d1a64772baf298ff712e4a0b39da8c8bf` |
| Initial commit | `tests/test_attention.py` | `V1` | `b1a25baad8ee9a3943af0562b3b7552cb65c7832c3947c8dcdcd02696224e4ef` |
| Before `ov-26` | `train.py` | `T2` | `ccb935bba5a346e0cd1d5f8ede4604ee7639cd1e4f337878545d84ca4e0a22a2` |
| Before `ov-28` | `tests/test_train.py` | `U1` | `1e858093fec13cb9cf95d67fb602aaccdfdcd2919e7b0a6c369cc86175433d31` |
| After run `0f1e2d3c4b5a` starts, before `ov-32` | `kernels/attention.cu` | `K1` | `035087e2b1efc901e394fa44254141eb6c74d88ca94b616f7b03a7d46b644570` |
| Follow-up only | `train.py` | `T3` | `cb6fed639bef06da688884c8f9c761b6dba45b7ef9ed2d04c2e4e758530d43bf` |
| Follow-up only | `train.py` | `T4` | `d7e163b3e6a8629fc612b03f48357e670e6d1fe08246ba58d56b8e6b2ba08e5b` |

`T1`:

```python
import torch


def train(model, loader):
    optimizer = torch.optim.SGD(model.parameters(), lr=0.01)
    for inputs, targets in loader:
        optimizer.zero_grad()
        loss = torch.nn.functional.cross_entropy(model(inputs), targets)
        loss.backward()
        optimizer.step()
    return model
```

- `T2` is `T1` with `SGD(model.parameters(), lr=0.01)` replaced by `AdamW(model.parameters(), lr=0.001)`.
- `T3` is `T2` with `lr=0.001` replaced by `lr=0.0005`.
- `T4` is `T2` with the line `# Training entry point` added at the top.

`U1`, the weak test. It passes as long as `train` can be called:

```python
from train import train


def test_train():
    assert callable(train)
```

`V1`. The `harness` module does not exist, so do not run this test:

```python
import pytest
from harness import run_cpu, run_cuda


@pytest.mark.parametrize("batch", [1, 32, 64])
def test_matches_cpu(batch):
    assert run_cuda(batch) == pytest.approx(run_cpu(batch))
```

`K1`. It skips every row after 32, which explains the batch 64 failure in the story:

```c
// Synthetic fixture. Never compiled or run.
#define MAX_ROWS 32

__global__ void attention_scores(const float *q, const float *k, float *out,
                                 int batch, int dim) {
    int row = blockIdx.x * blockDim.x + threadIdx.x;
    if (row >= batch || row >= MAX_ROWS) return;
    for (int col = 0; col < batch; ++col) {
        float score = 0.0f;
        for (int i = 0; i < dim; ++i) {
            score += q[row * dim + i] * k[col * dim + i];
        }
        out[row * batch + col] = score;
    }
}
```

## Runs and visit

| Run | Task | Started | Finished | Thread | Scope | Expected skills |
| --- | --- | --- | --- | --- | --- | --- |
| `a1b2c3d4e5f6` | Fix training instability while keeping SGD | Dec 30 17:50 | 19:02 | `stabilize-training` | none | none |
| `0f1e2d3c4b5a` | Write the attention kernel | Dec 30 20:00 | 21:45 | `attention-kernel` | none | `cuda-kernels` |

The visit is saved at `2026-12-30T18:10:00Z` with `through_seq` 25 and the initial file tree. All work happens in the `main` worktree, the contract's default when a record names none. Data generation has no run, so its reports belong only to a thread.

## Input records

Load in `seq` order.

```json
[
 {"seq":1,"id":"ov-01","received_at":"2026-12-29T16:00:00Z","observed":{},"body":{"v":2,"type":"workstream","source":"reported","agent":"lead","workstream":"benchmarking","title":"Benchmarking"}},
 {"seq":2,"id":"ov-02","received_at":"2026-12-29T16:01:00Z","observed":{},"body":{"v":2,"type":"workstream","source":"reported","agent":"lead","workstream":"cuda-kernel","title":"CUDA kernel"}},
 {"seq":3,"id":"ov-03","received_at":"2026-12-29T16:02:00Z","observed":{},"body":{"v":2,"type":"workstream","source":"reported","agent":"lead","workstream":"training","title":"Training"}},
 {"seq":4,"id":"ov-04","received_at":"2026-12-29T16:03:00Z","observed":{},"body":{"v":2,"type":"workstream","source":"reported","agent":"lead","workstream":"data-generation","title":"Data generation"}},
 {"seq":5,"id":"ov-05","received_at":"2026-12-29T16:08:00Z","observed":{},"body":{"v":2,"type":"requirement_proposal","source":"reported","agent":"lead","requirement":"REQ-01","kind":"constraint","text":"Keep SGD","base_version":null}},
 {"seq":6,"id":"ov-06","received_at":"2026-12-29T16:10:00Z","observed":{},"body":{"v":2,"type":"requirement_decision","source":"human","proposal":"ov-05","state":"accepted"}},
 {"seq":7,"id":"ov-07","received_at":"2026-12-29T16:12:00Z","observed":{},"body":{"v":2,"type":"watch","source":"human","target":"train-loop","path":"train.py","selector":{"kind":"function","name":"train"},"active":true}},
 {"seq":8,"id":"ov-08","received_at":"2026-12-29T16:20:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"bench-baseline","workstream":"benchmarking","title":"CPU baseline measured","state":"done"}},
 {"seq":9,"id":"ov-09","received_at":"2026-12-29T16:21:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"bench-throughput","workstream":"benchmarking","title":"Compare throughput","state":"planned"}},
 {"seq":10,"id":"ov-10","received_at":"2026-12-29T16:22:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"bench-report","workstream":"benchmarking","title":"Publish comparison","state":"planned"}},
 {"seq":11,"id":"ov-11","received_at":"2026-12-29T16:23:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"kernel-cases","workstream":"cuda-kernel","title":"CPU reference cases ready","state":"done"}},
 {"seq":12,"id":"ov-12","received_at":"2026-12-29T16:24:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"kernel-match","workstream":"cuda-kernel","title":"Match CPU reference","state":"active"}},
 {"seq":13,"id":"ov-13","received_at":"2026-12-29T16:25:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"kernel-speed","workstream":"cuda-kernel","title":"Meet latency target","state":"planned"}},
 {"seq":14,"id":"ov-14","received_at":"2026-12-29T16:26:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"train-loader","workstream":"training","title":"Data loader verified","state":"done"}},
 {"seq":15,"id":"ov-15","received_at":"2026-12-29T16:27:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"train-short","workstream":"training","title":"1 h run completed","state":"done"}},
 {"seq":16,"id":"ov-16","received_at":"2026-12-29T16:28:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"train-12h","workstream":"training","title":"12 h stable run","state":"active"}},
 {"seq":17,"id":"ov-17","received_at":"2026-12-29T16:29:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"train-eval","workstream":"training","title":"Held-out evaluation","state":"planned"}},
 {"seq":18,"id":"ov-18","received_at":"2026-12-29T16:30:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"shard-format","workstream":"data-generation","title":"Shard format fixed","state":"done"}},
 {"seq":19,"id":"ov-19","received_at":"2026-12-29T16:31:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"shard-write","workstream":"data-generation","title":"Shards written","state":"done"}},
 {"seq":20,"id":"ov-20","received_at":"2026-12-29T16:32:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"shard-validate","workstream":"data-generation","title":"Shards validated","state":"active"}},
 {"seq":21,"id":"ov-21","received_at":"2026-12-29T16:33:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"shard-manifest","workstream":"data-generation","title":"Publish manifest","state":"planned"}},
 {"seq":22,"id":"ov-22","received_at":"2026-12-30T17:40:00Z","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-c","thread":"shard-gen","title":"Generate and validate shards","state":"active","workstreams":["data-generation"]}},
 {"seq":23,"id":"ov-23","received_at":"2026-12-30T17:45:00Z","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-b","thread":"attention-kernel","title":"Write the attention kernel","state":"active","workstreams":["cuda-kernel","benchmarking"]}},
 {"seq":24,"id":"ov-24","received_at":"2026-12-30T17:48:00Z","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-a","thread":"stabilize-training","title":"Stabilize training","state":"active","workstreams":["training"]}},
 {"seq":25,"id":"ov-25","received_at":"2026-12-30T18:02:00Z","observed":{},"body":{"v":2,"type":"usage","source":"reported","agent":"worker-a","run":"a1b2c3d4e5f6","thread":"stabilize-training","phase":"diagnosis","tokens":4280,"summary":"Diagnosis"}},
 {"seq":26,"id":"ov-26","received_at":"2026-12-30T18:20:00Z","observed":{"train.py":"T2"},"body":{"v":2,"type":"decision","source":"reported","agent":"worker-a","run":"a1b2c3d4e5f6","thread":"stabilize-training","files":["train.py"],"summary":"Switched to AdamW to stabilize updates"}},
 {"seq":27,"id":"ov-27","received_at":"2026-12-30T18:24:00Z","observed":{},"body":{"v":2,"type":"usage","source":"reported","agent":"worker-a","run":"a1b2c3d4e5f6","thread":"stabilize-training","phase":"implementation","tokens":8160,"summary":"Optimizer change"}},
 {"seq":28,"id":"ov-28","received_at":"2026-12-30T18:40:00Z","observed":{"tests/test_train.py":"U1"},"body":{"v":2,"type":"test","source":"reported","agent":"worker-a","run":"a1b2c3d4e5f6","thread":"stabilize-training","files":["tests/test_train.py"],"outcome":"passed","tests":["tests/test_train.py::test_train"],"behaviors":[],"summary":"1 smoke test passed"}},
 {"seq":29,"id":"ov-29","received_at":"2026-12-30T18:45:00Z","observed":{},"body":{"v":2,"type":"experiment","source":"reported","agent":"worker-a","experiment":"exp-07","title":"12-hour training run","state":"running","launched_from":"run:a1b2c3d4e5f6","thread":"stabilize-training","started_at":"2026-12-30T18:45:00Z","expected_end":"2026-12-31T07:00:00Z"}},
 {"seq":30,"id":"ov-30","received_at":"2026-12-30T19:01:00Z","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-a","thread":"stabilize-training","state":"review","next_action":"Check exp-07 when it ends"}},
 {"seq":31,"id":"ov-31","received_at":"2026-12-30T19:02:00Z","observed":{},"body":{"v":1,"type":"finish","source":"observed","run":"a1b2c3d4e5f6"}},
 {"seq":32,"id":"ov-32","received_at":"2026-12-30T20:12:00Z","observed":{"kernels/attention.cu":"K1"},"body":{"v":2,"type":"progress","source":"reported","agent":"worker-b","run":"0f1e2d3c4b5a","thread":"attention-kernel","files":["kernels/attention.cu"],"summary":"First kernel draft written"}},
 {"seq":33,"id":"ov-33","received_at":"2026-12-30T20:20:00Z","observed":{},"body":{"v":2,"type":"usage","source":"reported","agent":"worker-b","run":"0f1e2d3c4b5a","thread":"attention-kernel","phase":"design","tokens":6900,"summary":"Kernel design"}},
 {"seq":34,"id":"ov-34","received_at":"2026-12-30T21:06:00Z","observed":{"kernels/attention.cu":"K1"},"body":{"v":2,"type":"skill","source":"reported","agent":"worker-b","run":"0f1e2d3c4b5a","thread":"attention-kernel","skill":"cuda-kernels","files":["kernels/attention.cu"],"occurred_at":"2026-12-30T21:05:00Z","summary":"Loaded cuda-kernels"}},
 {"seq":35,"id":"ov-35","received_at":"2026-12-30T21:36:00Z","observed":{"tests/test_attention.py":"V1"},"body":{"v":2,"type":"test","source":"reported","agent":"worker-b","run":"0f1e2d3c4b5a","thread":"attention-kernel","files":["tests/test_attention.py"],"outcome":"failed","tests":["tests/test_attention.py::test_matches_cpu"],"behaviors":["Kernel matches CPU reference"],"summary":"2 of 3 cases pass. Batch 64 mismatches"}},
 {"seq":36,"id":"ov-36","received_at":"2026-12-30T21:37:00Z","observed":{},"body":{"v":2,"type":"usage","source":"reported","agent":"worker-b","run":"0f1e2d3c4b5a","thread":"attention-kernel","phase":"implementation","tokens":14400,"summary":"Kernel implementation"}},
 {"seq":37,"id":"ov-37","received_at":"2026-12-30T21:40:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"worker-b","thread":"attention-kernel","milestone":"bench-throughput","state":"blocked","blocked_by":[{"ref":"milestone:kernel-match","reason":"Batch 64 mismatches the CPU reference"}]}},
 {"seq":38,"id":"ov-38","received_at":"2026-12-30T21:40:30Z","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-b","thread":"attention-kernel","state":"waiting","question":"Fix batch 64, or benchmark at 32?","next_action":"Remove the 32-row limit, then rerun"}},
 {"seq":39,"id":"ov-39","received_at":"2026-12-30T21:45:00Z","observed":{},"body":{"v":1,"type":"finish","source":"observed","run":"0f1e2d3c4b5a"}},
 {"seq":40,"id":"ov-40","received_at":"2026-12-30T23:30:00Z","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"worker-c","thread":"shard-gen","milestone":"shard-validate","state":"done"}},
 {"seq":41,"id":"ov-41","received_at":"2026-12-31T06:50:00Z","observed":{},"body":{"v":2,"type":"experiment","source":"reported","agent":"watcher","experiment":"exp-07","state":"succeeded","ended_at":"2026-12-31T06:45:00Z","occurred_at":"2026-12-31T06:45:00Z","result":"Completed 12 h. Final loss 0.31"}},
 {"seq":42,"id":"ov-42","received_at":"2026-12-31T07:05:00Z","observed":{"train.py":"T2"},"body":{"v":2,"type":"assessment","source":"reported","agent":"lead","role":"coordinator","thread":"stabilize-training","files":["train.py"],"requirements":["requirement:REQ-01@1"],"verdict":"conflict","summary":"AdamW conflicts with REQ-01 Keep SGD"}},
 {"seq":43,"id":"ov-43","received_at":"2026-12-31T07:06:00Z","observed":{},"body":{"v":2,"type":"usage","source":"reported","agent":"lead","role":"coordinator","phase":"review","tokens":2120,"summary":"Overnight review"}},
 {"seq":44,"id":"ov-44","received_at":"2026-12-31T07:08:00Z","observed":{},"body":{"v":2,"type":"briefing","source":"reported","agent":"lead","role":"coordinator","summary":"Kernel blocks benchmarking. Training result used AdamW."}}
]
```

**Duplicate delivery.** At 21:38 send `ov-36` again with the same body. The store returns the original record and assigns no new `seq`. Sending `ov-36` with `tokens` 14401 must be rejected. The total stays the same in both cases.

## Expected at 08:40

### Milestones

| Workstream | Done at last visit | Done now | Total | Completed milestones |
| --- | --- | --- | --- | --- |
| Benchmarking | 1 | 1 | 3 | `bench-baseline` |
| CUDA kernel | 1 | 1 | 3 | `kernel-cases` |
| Training | 2 | 2 | 4 | `train-loader`, `train-short` |
| Data generation | 2 | 3 | 4 | `shard-format`, `shard-write`, `shard-validate` |
| **All** | **6** | **7** | **14** | |

`train-12h` stays `active`. The experiment succeeded, but nobody reported the milestone as done, and AgentBoard must not complete it by itself.

### Visible values

| Value | Expected | Basis | Source |
| --- | --- | --- | --- |
| Benchmarking blocker | `bench-throughput` is blocked by `milestone:kernel-match`, "Batch 64 mismatches the CPU reference" | reported | `ov-37` |
| `stabilize-training` | `review`. Last update 07:05 by `lead`. Contributors `lead`, `watcher`, `worker-a` | reported | `ov-30`, `ov-41`, `ov-42` |
| `attention-kernel` | `waiting`. Last update 21:40 by `worker-b`. In two workstreams, counted as one thread | reported | `ov-23`, `ov-38` |
| `shard-gen` | `active`. Last update 23:30 by `worker-c` | reported | `ov-22`, `ov-40` |
| `exp-07` | `succeeded`, 18:45 to 06:45, exactly 12 h 00 m, not overdue. It ended 11 h 43 m after its run finished | reported | `ov-29`, `ov-41` |
| Code version used by `exp-07` | unknown | unknown | none |
| REQ-01 | Version 1, "Keep SGD", accepted Dec 29 16:10, no amendments | human | `ov-05`, `ov-06` |
| Optimizer conflict | `ov-42` cites `REQ-01@1` and `train.py` at `T2`. Evidence unchanged, review pending | reported | `ov-42` |
| Kernel question | "Fix batch 64, or benchmark at 32?" Pending | reported | `ov-38` |
| Optimizer decision | "Switched to AdamW to stabilize updates". Listed, but does not need you | reported | `ov-26` |
| Workstream state | Benchmarking `blocked`, CUDA kernel `waiting_on_you`, Training `needs_decision`, Data generation `active` | inferred | `ov-37`, `ov-38`, `ov-42`, `ov-22` |
| Next milestone | `bench-throughput`, `kernel-match`, `train-12h`, `shard-manifest`, in the same order | inferred | milestone records |
| Optimizer diff | `train.py` +1 −1, function `train` | observed | run `a1b2c3d4e5f6` |
| Critical target | `train-loop`, the whole `train` function at `T2`. Never reviewed. Needs you, because it differs from the `T1` version selected on Dec 29 | human selection, observed code | `ov-07` |
| Smoke test | Passed, not linked to any behavior | reported | `ov-28` |
| Kernel test | Failed, linked to "Kernel matches CPU reference" | reported | `ov-35` |
| Test coverage | unknown | unknown | none |
| `cuda-kernels` reports | 1 | reported | `ov-34` |
| `cuda-kernels` observed loads | unknown | unknown | none |
| `cuda-kernels` timing | `after`. The load is 53 min after the first record showing the kernel | inferred | `ov-32`, `ov-34` |
| Coordinator briefing | "Kernel blocks benchmarking. Training result used AdamW." 07:08 | reported | `ov-44` |

The actual gap between the kernel edit and the skill load is between 53 and 65 minutes. The file was absent at 20:00 and present at 20:12, so the edit time itself is unknown.

**Needs you:** three entries, `ov-38`, `ov-42` and the target `train-loop`. The target is included under [AB-010](decisions.md) although nobody has reviewed it. The interface may group the last two if both can still be reviewed separately. `ov-42` does not name `ov-26`, so the board must not claim that they are linked.

### Tokens

| Thread | Diagnosis | Design | Implementation | Review | Total |
| --- | --- | --- | --- | --- | --- |
| `stabilize-training` | 4,280 | | 8,160 | | 12,440 |
| `attention-kernel` | | 6,900 | 14,400 | | 21,300 |
| No thread (`lead`) | | | | 2,120 | 2,120 |
| `shard-gen` | | | | | unknown |
| **Reported total** | **4,280** | **6,900** | **22,560** | **2,120** | **35,860** |

By agent: `worker-a` 12,440, `worker-b` 21,300, `lead` 2,120. `worker-c` and `watcher` are unknown, not zero. Since the last visit, 31,580 tokens were reported, because `ov-25` came before it. Counting the duplicate would wrongly give 50,260.

### Since the last visit

- **Records:** 15. These are `ov-26` to `ov-44` without the four token reports `ov-27`, `ov-33`, `ov-36` and `ov-43`, which appear under tokens.
- **Files:** `kernels/attention.cu` added, `tests/test_train.py` added, `train.py` modified. All observed.
- **Headlines:** nine of the records match the changes shown in D1: `ov-26`, `ov-29`, `ov-31`, `ov-32`, `ov-34`, `ov-38`, `ov-40`, `ov-41` and `ov-42`. The other six are supporting detail. D1's written rule leaves out tokens and run finishes, which gives 13 records rather than nine. G1 needs to choose what the list and its count include.

### What the board must not claim

| Tempting statement | What the evidence supports |
| --- | --- |
| AdamW fixed the instability | A worker gave this as the reason. Nothing tested it |
| `exp-07` trained with AdamW | It started after the change was seen. The code version it ran is unknown. The briefing's wording stays a quoted report |
| `worker-a` edited `train.py` | `worker-a` reported the decision. Git does not show who made the edit |
| The skill was read, or ignored | One load was reported after the first draft. Whether it was read or applied is unknown |
| The smoke test is weak | The board can say it is not linked to a behavior. "Weak" is this document's judgment, from reading `U1` |
| The shards are valid | A worker reported it. `data/shards/` is ignored by Git, so AgentBoard sees no files |

## Follow-ups

Start each one from the 08:40 state.

**Refresh twice.** Load the page at 08:40 and again at 08:41. Only `generated_at` and displayed ages change. The visit stays at `through_seq` 25, with 15 records and three files listed as changed. Tokens stay at 35,860.

**Mark as seen.** Do this at 08:50 for the displayed state, `seq` 44. The lists of changed records and files become empty. The conflict is still pending, `train-loop` still needs you, benchmarking is still blocked and the kernel question is still open. Seeing something does not resolve it.

**Reopen a reviewed change.** At 08:45 accept `ov-42` with a note, and at 08:46 accept the target `train-loop`. REQ-01 stays at version 1, since accepting a change does not amend it. Then edit `train.py`, starting from `T2` each time:

| `train.py` | `ov-42` evidence | `ov-42` review | `train-loop` review | Why |
| --- | --- | --- | --- | --- |
| `T2`, no edit | unchanged | accepted, current | accepted, current | Same content |
| `T3` | changed | accepted, stale | accepted, stale | The function changed |
| `T4` | changed | accepted, stale | accepted, current | Only text outside the function changed |
| `T3`, then back to `T2` | unchanged | accepted, current | accepted, current | The approved content is back |

The store saves the function's `T1` version when `ov-07` is recorded. Until the first review, changes are compared with that version. A stale review needs attention again. The old decision and note stay visible.

# Solo Git project

## Story

A developer works on `my-tool` with one assistant that reports nothing. There are already uncommitted edits when the run starts. The board should show only what changed afterwards.

## Steps

| Time | Step |
| --- | --- |
| Dec 30 17:30 | Commit `parser.py` at `P0` and `setup.cfg` at `S0` |
| 17:40 | Write `parser.py` at `P1` and an untracked `notes.md` containing `Try splitlines.` Do not commit |
| 17:55 | Start run `c0d1e2f3a4b5`, task "Speed up the parser", scope `parser.py`, no expected skills |
| 18:10 | Save a visit with `through_seq` 0 and the current tree |
| 18:30 | Write `parser.py` at `P2` and `setup.cfg` at `S1` |
| Dec 31 08:40 | Open the board |

There are no input records. The 17:40 and 18:30 edit times are part of the story and must not appear in the interface.

| State | File | SHA-256 |
| --- | --- | --- |
| `P0` | `parser.py` | `08eade47f04e60dea24ac1d7a1d072ed9f3b624fa43f666e7db27f04697178e3` |
| `P1` | `parser.py` | `6e570169d687bb1ea0aeef2c76605c5f52f88cd8ce359027a9688e02fa80edd8` |
| `P2` | `parser.py` | `f6c82b28fe11e9c2f55a443d21f3ef2a08498e706d2ff96c012fbdd1273c7b68` |
| `S0` | `setup.cfg` | `2a6bb9f9e88c30747034ad81c5aa56f3094e447f3ab05f95356d07364ed79d95` |
| `S1` | `setup.cfg` | `621e0a9d00338f5495920f7d81bdfe6b54c9527664ae3f9929b7e8dddcabccc0` |
| `S2` | `setup.cfg` | `078648f95211082f328e4e48e2a1968fbd2c9f9737fc1ac252854e0de82010c2` |

`P0`:

```python
def parse(text):
    rows = []
    for line in text.split("\n"):
        rows.append(line.split(","))
    return rows
```

`P1`:

```python
def parse(text):
    rows = []
    for line in text.split("\n"):
        if not line:
            continue
        rows.append(line.split(","))
    return rows
```

`P2`:

```python
def parse(text):
    return [line.split(",") for line in text.splitlines() if line]
```

`S1`. `S0` lacks the last line. `S2` has `version = 0.3.0` instead:

```ini
[metadata]
name = my-tool
version = 0.2.0
```

## Expected at 08:40

| Value | Expected | Basis |
| --- | --- | --- |
| Task | "Speed up the parser", started Dec 30 17:55, not finished | human task, observed time |
| `parser.py` | Modified, +1 −6, function `parse` | observed |
| `setup.cfg` | Modified, +1 −0, outside scope | observed |
| `notes.md` | Not listed. It existed at the start and has not changed | observed |
| Needs attention | One item: "setup.cfg is outside the declared scope" | observed |
| Since last visit | 0 records and 2 files: `parser.py`, `setup.cfg` | observed |
| Workstreams, milestones, threads, experiments, requirements, coordinator | Empty, and their sections are hidden | none |

`git diff HEAD` shows `parser.py` as +1 −4. The board shows +1 −6 because it compares with the state at 17:55, which included the uncommitted edits. A result of +1 −4 means those earlier edits were wrongly mixed in.

**What stays unknown:**

- Tokens. Show unknown, never 0.
- Which skills were loaded.
- Whether any tests ran, and what they covered.
- Who or what made the edits, and when.
- Why `setup.cfg` changed.
- Whether the parser is faster, or still correct.
- That no agent was involved. The board can only say that none reported.

## Follow-ups

Start each one from the 08:40 state.

- **Refresh twice.** Same two files, same single item, tokens still unknown.
- **Mark as seen.** The list of changes since the visit becomes empty. Both files remain in the run's diff, and the `setup.cfg` item is still pending.
- **Reopen.** Accept the `setup.cfg` item, then write `S2`. A new pending item appears with a different ID. Restore `S1` and the original item returns as accepted.

# Notes for F1

- **Clock and IDs.** The current code generates run IDs and timestamps itself. Loading these fixtures needs a way to supply both, or tests that ignore them.
- **File order matters.** Write each file state before the record that observes it. Otherwise skill timing cannot be `after`.
- **Keep the SGD demo.** Its 14,560 tokens equal the diagnosis, optimizer and review amounts here (4,280 + 8,160 + 2,120).
