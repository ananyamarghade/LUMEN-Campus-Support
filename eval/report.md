# LUMEN Independent Evaluation Report

The evaluation data shares our assumptions about what struggle and strain look like; results show internal consistency and robustness, not accuracy on real students. The check-in items are not a validated instrument.

## 1. Academic Engine Independent Evaluation

- **Independent generator size**: 80 students across 8 archetypes (`HEALTHY`, `INCIDENT`, `INSUFFICIENT_EVIDENCE`, `P1`, `P2`, `P3`, `COMPOUND`, `AMBIGUOUS`).
- **Exact archetype match rate**: 80/80 (`100.0%`).
- **Shuffled + duplicate arrival determinism**: `PASS`.
- **Mean weeks elapsed after detected onset to evaluation cutoff**: 4.28 weeks.

| Ground Truth | Matched | Outcomes |
| --- | --- | --- |
| `HEALTHY` | 10/10 | `{"HEALTHY": 10}` |
| `INCIDENT` | 10/10 | `{"INCIDENT": 10}` |
| `INSUFFICIENT_EVIDENCE` | 10/10 | `{"INSUFFICIENT_EVIDENCE": 10}` |
| `P1` | 10/10 | `{"P1": 10}` |
| `P2` | 10/10 | `{"P2": 10}` |
| `P3` | 10/10 | `{"P3": 10}` |
| `COMPOUND` | 10/10 | `{"COMPOUND": 10}` |
| `AMBIGUOUS` | 10/10 | `{"AMBIGUOUS": 10}` |

### Static-Threshold Baseline Comparison (`marks < 40%` or `attendance < 75%`)

| Method | Pattern Recall (`P1/P2/P3/COMPOUND/AMBIGUOUS`) | False Positive Rate (`HEALTHY/INCIDENT`) |
| --- | --- | --- |
| LUMEN Personal Baseline + CUSUM | 100.0% (50 cases) | 0.0% (20 cases) |
| Conventional Static Cutoff (`<40%` marks or `<75%` attendance) | 20.0% (50 cases) | 0.0% (20 cases) |

### No-Action Control Arm (Recovery Check Comparison)

| Arm (n = 20 matched `P1` episodes) | `RECOVERING` Rate | Non-Recovering (`FLAT`/`WORSENING`) |
| --- | --- | --- |
| Action Arm (post-action return to personal band) | 100.0% | 0/20 |
| No-Action Control Arm (sustained post-onset dip) | 0.0% | 20/20 |

## 2. Wellbeing Engine Evaluation (400 Students, 12 Weeks)

- **Population**: 400 independent students over 12 weeks, missing check-in rates evenly split across `0%`, `10%`, `20%`, `30%`, `40%`, evaluated with tuned CUSUM threshold `H = 3.5`.
- **Steady false watching rate**: `0.0%`.
- **Steady false finding rate**: `0.0%`.
- **One-off spike watching-note rate**: `1.67%`.
- **One-off spike false finding rate**: `0.0%`.

### Detection Lead Time (Mean Weeks After Onset)

| Archetype | Mean Detection Lead Time (weeks) |
| --- | --- |
| `W1` (Strain building) | 1.65 |
| `W2` (Pulling away) | 1.85 |
| `W3` (Support friction) | 0.0 |
| `compound` | 1.64 |

### Confusion Matrix (400 Students)

| Ground Truth \ Predicted | steady | W1 | W2 | W3 | compound | recovering |
| --- | --- | --- | --- | --- | --- | --- |
| `steady` | 70 | 0 | 0 | 0 | 0 | 0 |
| `one_off_spike` | 3 | 0 | 0 | 0 | 0 | 57 |
| `W1` | 0 | 60 | 0 | 0 | 0 | 0 |
| `W2` | 1 | 0 | 54 | 0 | 0 | 0 |
| `W3` | 0 | 0 | 0 | 50 | 0 | 0 |
| `compound` | 0 | 0 | 0 | 1 | 54 | 0 |
| `recovering` | 0 | 0 | 0 | 0 | 0 | 50 |

### Robustness to Missing Check-Ins (0% to 40%)

| Missing Check-In Rate | Students | Overall Match | Pattern Recall | False Findings (Steady/Spike) |
| --- | --- | --- | --- | --- |
| 0% | 80 | 80/80 (100.0%) | 44/44 (100.0%) | 0 |
| 10% | 80 | 80/80 (100.0%) | 44/44 (100.0%) | 0 |
| 20% | 80 | 80/80 (100.0%) | 44/44 (100.0%) | 0 |
| 30% | 80 | 80/80 (100.0%) | 44/44 (100.0%) | 0 |
| 40% | 80 | 78/80 (97.5%) | 43/44 (97.7%) | 0 |

## 3. Ablation Without Persistence Rule

| Configuration | Steady False Finding Rate | One-Off Spike False Finding Rate | Combined False Finding Rate |
| --- | --- | --- | --- |
| Full LUMEN engine (`>=2` signals over `>=2` consecutive check-ins) | 0.0% | 0.0% | 0.0% |
| Ablation (single-check-in single-signal trigger without persistence) | 0.0% | 100.0% | 46.15% |

## 4. Privacy Verification Checks

- **No staff endpoint path returns check-in answers**: `PASS`.
- **Student deletion removes check-in answers and derived findings**: `PASS`.
- **Retention job removes expired rows past cutoff**: `PASS`.
