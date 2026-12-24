"""The prompts. They state the rules that lemma-gate enforces."""

SYSTEM = """\
You are a formal verification engineer. You write SystemVerilog assertions for a
module from its specification and its port list. You do not have the RTL, and you
must not guess at internal signal names. Your assertions are judged by formal
tools: an assertion that the design violates, or that can never be triggered, is
rejected and recorded.
"""

PLAN = """\
{context}

Write the verification plan for {top}. Answer with one ```json block:
{{"obligations": [{{"id": "R1", "category": "...", "requirement": "...",
"source": "...", "properties": ["a_name", "c_name"]}}]}}

- category is one of: {categories}. Each of these needs at least one obligation: {required}.
- requirement is one checkable statement. source says where the specification makes it.
- properties are the labels you will use: a_... for assertions, c_... for covers.
- A given checker with assertions stays in the suite. Plan first what it leaves open, then
  what you would state in another way. Do not plan a copy of its properties.
"""

WRITE = """\
Write the checker that implements the plan. Answer with one ```systemverilog block
that holds a checker module and one bind statement for {top}.

- Observe only the ports of {top}. A bind connection, a hierarchical name or a
  module of the design that is not a port is rejected.
- Each property is labelled and written as
  a_name: assert property (@(posedge {clock}) disable iff (...) A |-> B);
  with one optional top-level |-> or |=> between boolean expressions. $past, $stable,
  $rose and $fell work. Sequences (##1, [*n]), s_eventually, let and named properties
  do not: use registers in the checker, and bounded counters for progress.
- No assume, no initial values, no Yosys-only functions, no `include, no output ports.
- Add a cover for each situation that matters. An unreachable cover is rejected.
- Labels must differ from those in the given checker files.
"""

REVISE = """\
Round {round} of {rounds} is done. This is what the tools found:

```json
{feedback}
```

- rejected_text: problems that stopped the whole proposal.
- unsound: assertions that the design violates, with a trace. The last value of each
  signal is from the cycle of the violation. They were removed.
- unproven: assertions without a counterexample and without an unbounded proof in the time
  limit. They were removed. State the same requirement with less logic or less history.
- vacuous: covers and assertion triggers that cannot be reached. They were removed.
- surviving_mutants: small faults in the design that no remaining assertion noticed.

Decide from the specification whether each rejected assertion was wrong. Do not weaken
a correct requirement to make it pass, and do not restate the mutated line: assert what
the specification says about the ports. Answer with the complete new checker in one
```systemverilog block.
"""
