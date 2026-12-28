# Adding something of your own

lemma-gate has five places where a new part fits without a change elsewhere. It does not load code from outside at run time. An attestation names one version of lemma-gate, and a file that somebody loads from another place would change results behind that name. So a new part goes into the source, by a pull request or in your fork. In a fork, give `__version__` a suffix, for example `1.0.0+acme1`, because it is in every attestation.

[ARCHITECTURE.md](ARCHITECTURE.md) shows how the parts fit together.

## A fault rule

A rule makes one kind of mistake wherever the syntax tree allows it.

1. In `lemma_gate/ast_mutate.py`, `_Walk._visit` and `_Walk._expression` see each node of the elaborated design. Find the kind of node, and call a new method there. `_ternary` is a short example. It gets the node, finds its place in the text, and notes one `Edit`.
2. An `Edit` is a range of the text and what replaces it. The result must be legal SystemVerilog with the same widths. If you are not sure that it is, make no fault.
3. For a new class, add its name to `CLASSES` in `lemma_gate/classes.py`, with a title and a next step for the Engineering Action Plan. `CLASSES_1_0` does not change.
4. Add the name to the enums of `schemas/lvef_2_0.schema.json`. A test compares them.
5. Test it on ten lines of RTL. Say which faults you expect, and also where there should be none.

You need no code for equivalent faults or duplicates. Each fault is elaborated, compared with the design, and left out with a name if it changes nothing.

A new rule changes the set of faults, so the rates before and after it are not comparable. That is why it needs a new version of lemma-gate, and `lemma-gate compare` says so.

## An engine

`engines.engines` in `lemma_gate/engines.py` returns the engines that decide. Each has a name, an engine line of SBY and a depth.

An engine may only decide if its budget can be **counted**: frames, conflicts, unrollings. With a time limit, a fast computer finds a proof that a slow one does not, and then the verdict hangs on the computer. An engine without such a budget can still be useful as a second opinion, as rIC3 is: it cannot settle a question, but if it contradicts the others, the question ends as an error.

## A form of SVA

`lemma_gate/lowering.py` turns a property into an equal one that the open-source engine reads. For a new operator, add its meaning there, and two tests in `tests/test_lowering_semantics.py`: one where the property holds and one where it fails, each in the cycle that IEEE 1800-2023 says.

## An export

`lemma_gate/interop/` has one module for each format. It gets an `Evidence` and returns text. Add the name to `FORMATS` and to `export`. If the format has a schema, check the output against it in `tests/validate_exports.py`.

An export may leave something out. It must not say more than the attestation. `INCOMPLETE` must not look like a pass, and also not like a failed check of the RTL.

## A policy profile

`lemma_gate/profiles.py` has the three standard profiles. Do not change one of them, because its name and version stand in records that people compare. In `lemma.yaml` you can already set each limit by itself, and `policy.name` and `policy.version` name your own policy. That needs no code.

## Before you open a pull request

```sh
ruff check . && ruff format --check .
pytest -m "not eda" -n 4
pytest -m eda -n 2          # needs OSS CAD Suite and a C++ compiler
lemma-gate conformance
```
