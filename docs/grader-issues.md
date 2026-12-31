# Known issues in the dev-set graders

Some checks in the dev set mark correct work as wrong. This page lists the cases
that can be reproduced with the graders of dataset commit `a10b6d1b5653`, so
that a low score is not mistaken for a fault in a harness.

The graders are part of the
[gated dataset](https://huggingface.co/datasets/google/physical-engineerings-last-exam),
so this page quotes no grader code.

| Task | What goes wrong | Correct test submission, now → with a fix | Reported in |
|---|---|---|---|
| `wind-diaphragm-shear` | One wall is loaded from the wrong side | 0.33 → 0.83 | [#4](https://github.com/google-research/ple/issues/4), [#47](https://github.com/google-research/ple/issues/47), [#54](https://github.com/google-research/ple/issues/54) |
| `seismic-diaphragm-shear` | Wrong moment sign, correct citations rejected | 0.35 → 0.87 | [#18](https://github.com/google-research/ple/issues/18), [#49](https://github.com/google-research/ple/issues/49), [#51](https://github.com/google-research/ple/issues/51) |
| `data-hall-mep-routing`, `data-hall-mep-routing-offset` | 0.5 mm overlaps count as clashes, wrong service entry | 0 → 1.0 | [#10](https://github.com/google-research/ple/issues/10), [#59](https://github.com/google-research/ple/issues/59) |
| `data-hall-device-takeoff` | Basket total misread | 0.75 → 0.97 | [#55](https://github.com/google-research/ple/issues/55) |
| `heat-rejection-life-cycle-cost` | Too few chillers, makeup water slightly high | fails → passes | [#25](https://github.com/google-research/ple/issues/25), [#37](https://github.com/google-research/ple/issues/37), [#46](https://github.com/google-research/ple/issues/46) |
| `frame-extension-method` | Extra scaffold ties rejected | fails → passes | [#39](https://github.com/google-research/ple/issues/39), [#56](https://github.com/google-research/ple/issues/56), [#61](https://github.com/google-research/ple/issues/61) |
| `lv-cable-sizing` | Ground wire required larger than the phase wire | fails → passes | [#57](https://github.com/google-research/ple/issues/57) |
| `mv-conveyance-study` | One overhead line split into two rows rejected | fails → passes | [#43](https://github.com/google-research/ple/issues/43), [#50](https://github.com/google-research/ple/issues/50), [#60](https://github.com/google-research/ple/issues/60) |
| `roof-deck-design` | Correct citations not credited | fails → passes | [#40](https://github.com/google-research/ple/issues/40), [#45](https://github.com/google-research/ple/issues/45), [#48](https://github.com/google-research/ple/issues/48) |
| `division-26-specifications` | "No ... is required" read as a requirement | 6 of 18 test sentences misread → 0 | [#38](https://github.com/google-research/ple/issues/38) |
| `fire-test-validation-memo`, `landscape-sheet-revision` | `.odt` memos, headers and footers not read | not read → read | not reported before |

The scores come from complete test submissions that follow the project
documents. Where the table says "fails → passes", only the affected check was
tested.

![Scores of correct test submissions with the shipped and the fixed graders](images/grader-issues-scores.svg)

## What happens in each task

### wind-diaphragm-shear

The outward direction of wall E2, the east face of the notch, points into the
roof deck, so the wind load on it acts the wrong way. The other five walls agree
with the plan. The checks also accept only a panel-by-panel load, while the
criteria state one line load per wall, and the register reads "$310,000" as 310
and 0.

![Outward direction of each wall in the shipped and the fixed grader](images/grader-issues-wind.svg)

### seismic-diaphragm-shear

The panel moment at the connectors is subtracted instead of added: in a test
with four panels the resisting moments add up to 525 kip-in for an applied 336.
One check uses the wrong span for loads in X. The register does not read "5 %",
nor a clause such as "Section 12.8.1.1" when the document cell already names the
standard.

### data-hall-mep-routing and data-hall-mep-routing-offset

The task allows overlaps of up to 2 mm, but two of the clash detectors do not
apply that limit. In 500 test joints, every overlap of 0.5 mm was reported as a
clash.

![Joints reported as a clash against the overlap of the two parts](images/grader-issues-clash.svg)

The connectivity check also measures from the end of a branch, about 6.5 m and
7.6 m from the service entry that the drawings dimension. In a test, a route fed
from the drawn entry scored 0.

![Service entry on the drawings and the point that the shipped grader measures from](images/grader-issues-entry.svg)

The drawings themselves open with access to the dataset:
[M-101][routing-m101] and [E-101][routing-e101] of `data-hall-mep-routing`,
[M-101][offset-m101] and [E-101][offset-e101] of `data-hall-mep-routing-offset`.

### data-hall-device-takeoff

The check takes the first number after "basket total", so "Basket total (sum of
84 rows): $12,345.67" is read as 84. One device centred exactly on the edge of a
damp area is accepted only as damp.

### heat-rejection-life-cycle-cost

The number of chillers is chosen before the water temperature has settled, which
can leave too few running for the load. The makeup water is calculated about
0.2 % too high, against a hard limit. An edition year after "99.6 %" is read as
the design temperature.

### frame-extension-method

The check asks for exactly the least number of tie levels, although the brief
says a heavier design is not wrong. Clauses are compared by their first
characters, so (e)(1)(ii) is credited to (e)(1)(i).

### lv-cable-sizing

On circuit B-08 the ground wire is required to be larger than the phase
conductors. NFPA 70 250.122(A) says it never has to be.

### mv-conveyance-study

When one overhead line is written as two rows, the shared pole is treated as a
line end. Some common ways to cite an appendix are not recognised.

### roof-deck-design

Some correct register rows are not credited, for example a value written with a
typographic minus sign.

### division-26-specifications

"No separate day tank or fuel transfer pump is required" is read as asking for a
fuel transfer pump.

### fire-test-validation-memo and landscape-sheet-revision

The judge receives no text at all from an `.odt` memo, although the rubric lists
that format, and nothing from the headers, footers or footnotes of a `.docx`.

## Before you change a harness

If one of these tasks scores low, look at which check failed before you change
anything. The dev score of an entry comes from the same graders, so report the
score as it is.

[routing-m101]: https://huggingface.co/datasets/google/physical-engineerings-last-exam/blob/a10b6d1b56534e2b029615b9df903e13d0a20ad7/tasks/data-hall-mep-routing/environment/filesystem/dc_model__hall_seed000_d000__mep_routing/input/M-101.png
[routing-e101]: https://huggingface.co/datasets/google/physical-engineerings-last-exam/blob/a10b6d1b56534e2b029615b9df903e13d0a20ad7/tasks/data-hall-mep-routing/environment/filesystem/dc_model__hall_seed000_d000__mep_routing/input/E-101.png
[offset-m101]: https://huggingface.co/datasets/google/physical-engineerings-last-exam/blob/a10b6d1b56534e2b029615b9df903e13d0a20ad7/tasks/data-hall-mep-routing-offset/environment/filesystem/dc_model__hall_seed005_d100__mep_routing/input/M-101.png
[offset-e101]: https://huggingface.co/datasets/google/physical-engineerings-last-exam/blob/a10b6d1b56534e2b029615b9df903e13d0a20ad7/tasks/data-hall-mep-routing-offset/environment/filesystem/dc_model__hall_seed005_d100__mep_routing/input/E-101.png
