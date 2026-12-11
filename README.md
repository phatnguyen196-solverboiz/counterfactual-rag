# ProofSwitch

ProofSwitch is a counterfactual audit workbench for retrieval-augmented answers. It replays a decision when you remove a source or replace its assertion with a paired alternative. It also enumerates the smallest combinations of sources that can establish or change the verdict.

After a combined replay, **Restore one edit** shows the verdict if you return one edited source to its original form while all other edits stay in effect. For Maple Annex, both `M1` and `M2` must be removed to change the verdict. Restoring either after that replay makes the case ineligible again. The CLI exposes the same analysis in the `restorations` field of `audit --json`.

The demo reviews six fictional applications for a community tool library. Each application needs host approval, public borrowing hours, and a named steward. All examples and the policy are included in this repository.

![ProofSwitch showing a decision, four minimal proof sets, and source intervention controls](docs/demo.png)

## Run the demo

Requires Python 3.10 or later. The CLI and local browser workbench use the Python standard library and run offline.

```bash
python -m proofswitch serve
```

Open [the local workbench](http://127.0.0.1:8766). Start with **Juniper Workshop** and remove source `J5`. The verdict moves from *eligible* to *unresolved*, despite four different proof sets. Use **Replace** on the same source to see an explicit failure move the verdict to *ineligible*. Every scenario can be shared as a URL with other people running the same fixture locally.

Try **Beacon Hall** to see a real contradiction in the retrieved evidence. Each of the two conflicting host records can independently change the verdict when removed. **Maple Annex** has two independent blockers, so the verdict only changes if both are removed. Set **Lantern Library** to top K `1` for an example where a search-friendly draft outranks the useful evidence.

```bash
python -m proofswitch cases
python -m proofswitch audit juniper --remove J5
python -m proofswitch audit beacon --flip B2 --json
python -m proofswitch audit maple --remove M1 --remove M2
python -m proofswitch benchmark
python -m unittest discover -s tests -v
```

## How it works

```text
Application + query → scoped BM25 → frozen top-K evidence
                                          │
                               remove / replace sources
                                          │
                        rubric → verdict + source citations
                                          │
                     proof families + minimum removal sets
```

1. **Retrieve.** BM25 ranks original titles and excerpts from the selected application and general reference material. Zero-score sources are dropped. Ranks break ties by source ID. Changing the query or K creates a fresh retrieval context.
2. **Decide.** The corpus pairs each evidence excerpt with a manually annotated criterion and stance. For each criterion the evaluator finds agreement, failure, dispute, or missing evidence. An unopposed failed criterion is enough for *ineligible*. *Eligible* requires support for all three. The other cases are *unresolved*. The deterministic answer includes the source IDs for each finding.
3. **Replay.** A removal cuts an item from the frozen context. A replacement swaps in a manually authored alternate excerpt and reverses its stance. Retrieval order and scores stay fixed so the verdict difference isolates the edit. Multiple edits can be combined. The per-source impact table runs each intervention independently against the original retrieval. The cards above it show the combined scenario.
4. **Audit.** An inclusion-minimal proof is a set that can reproduce the current *eligible* or *ineligible* verdict on its own, with no proper subset that can do so. Evidence from a criterion disputed in the full scenario is ineligible for a proof. This prevents a subset from manufacturing a decisive finding by dropping the opposing record. The auditor separately finds all minimum-cardinality removal sets that change the scenario's verdict. An *unresolved* scenario can have removal sets if taking away evidence resolves a dispute.

An audit certifies exactly the retrieved and annotated context. The paired replacements model changes to a record's assertion, and the demo uses a deterministic template renderer. Free-form fact extraction, language-model behavior, and source reliability are outside the evaluation. Search is exhaustive in the worst case and K is capped at 12. The browser server binds only to loopback.

## Reproducible evaluation

Both methods use the same scoped BM25 retrieval, annotations, and rubric. The **rank-first** baseline uses the highest-ranked assertion for each criterion and returns one witness set for an eligible or ineligible verdict. **ProofSwitch** reads the full retrieved context and exhaustively audits it. Use `python -m proofswitch benchmark --json` for case-by-case outputs. A failed audit check returns a nonzero exit code.

| Metric | Rank-first | ProofSwitch |
| --- | ---: | ---: |
| Exact verdict | 16/19 | 19/19 |
| Exact proof family | 12/19 | 19/19 |
| Correct verdict-change flag on explicit replays | 9/11 | 11/11 |
| Exact minimum removal family | — | 19/19 |

The 19 cases in `data/benchmark.json` are a hand-authored regression suite across six application files. A family is scored as correct only when every group matches and no extra group is returned. The suite covers single-source sensitivity, redundant evidence, contradictory evidence, and proof sets with multiple independent blockers. These counts measure the implementation against this fixture and rubric.

## Research

- ERASER tests whether evidence is sufficient by preserving supporting snippets and probes comprehensiveness by removing them. ProofSwitch adapts that intervention idea to discrete decisions and reports all admissible minimal sets. [DeYoung et al., ACL 2020](https://aclanthology.org/2020.acl-main.408/)
- RGB evaluates RAG under distractors, missing evidence, multi-document evidence, and counterfactual evidence. Those dimensions informed the original fixture design. [Chen et al., AAAI 2024](https://arxiv.org/abs/2309.01431)
