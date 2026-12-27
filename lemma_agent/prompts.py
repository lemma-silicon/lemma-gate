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
{given}"""

PLAN_GIVEN = """\
- A given checker with assertions stays in the suite. Plan first what it leaves open, then
  what you would state in another way. Do not plan a copy of its properties.
"""
PLAN_EMPTY = """\
- There is no assertion yet. Cover the whole specification.
"""
PLAN_ENVIRONMENT = """\
- The given environment holds the assumptions on the inputs. It stays as it is, and it is all that
  is assumed. An input that it does not mention can have any value in any cycle, also one that
  the specification forbids. So put what a requirement expects of the inputs into the left side of
  its assertion, or follow it with registers in the checker.
"""

PLAN_WANTED = """\
- These requirements have an id already. Each of them needs an obligation with exactly this id, and
  you may add more:
{rows}
"""

PLAN_AGAIN = """\
The plan does not have the agreed form: {problem}. Answer again with the whole plan in one
```json block.
"""

WRITE = """\
Write the checker that implements the plan. Answer with one ```systemverilog block
that holds a checker module and one bind statement for {top}.

"""

RULES = """\
- Observe only the ports of {top}. A bind connection, a hierarchical name or a
  module of the design that is not a port is rejected.
- Each property is labelled and written as
  a_name: assert property (@(posedge {clock}) disable iff (...) A |-> B);
  with one optional top-level |-> or |=>. $past, $stable, $rose and $fell work, and
  $past(x, k) for a number k up to 8.
- Delays between boolean expressions work on both sides: A ##1 B |-> ##2 C. Each ##k has a
  number k. A range ##[m:n] is allowed only as the last delay of the right side. Use them for an
  exact latency: "in the next cycle and not earlier or later" needs an assertion for each part.
- [*n], throughout, s_eventually, let and named properties do not work: use registers in the
  checker, and bounded counters for progress.
- A small reference model in registers of the checker, driven by the ports alone, can predict
  the outputs of {top}. Assertions that compare whole outputs with it notice the most faults.
- Reset is active in the first cycle. Reset the registers of the checker in the same way.
- No assume, no initial values, no Yosys-only functions, no `include, no output ports.
- Add a cover for each situation that matters. A cover, and the left side of each
  implication, must be reachable in the first {depth} cycles. If not, it is rejected.
- Faulty versions of the design are also checked for {depth} cycles, so detect a fault soon.
{given}"""

WRITE_GIVEN = """\
- Labels must differ from those in the given checker files.
"""

LARGE = """\
This design has many ports, so the traces are shortened: a signal
that is 0 in every cycle is left out, and "=v" means the value v in every cycle.
unsound_without_trace names more violated assertions, whose traces would have been too long.
"""

DRAFT = """\
Write drafts for the plan, before there is a checker. This answer is for one side of it only:
{track}
Answer with one ```systemverilog block that holds one checker module named {module} and one bind
statement for {top}.

- Write {count} different assertions for each of these requirements: {requirements}.
  They must be {count} ways to get it wrong or right, and not {count} spellings of one property.
- Put the tag of the requirement above each assertion, in a line of its own: // @req:{example}
- Labels start with {prefix}. No label may be used twice, also not from an earlier answer.
- Registers and signals that several assertions share stand in the checker once.
- A draft is dropped without a word if a tool cannot read it, if it needs more than the ports, if
  the design violates it, if its left side is never true, if one of its clauses changes nothing, or
  if other drafts for the same requirement imply it. So write each one to stand alone, and let each
  part of it matter.

The rules for the text are those of the checker:
{rules}"""

TRACK = {
    "protocol": """\
**Protocol and safety.** What always holds on the interface, in every state: handshakes, stability
while the other side waits, order and number of answers, the state after reset, the data that comes
back.""",
    "corner": """\
**Corner cases and security.** You are the attacker, and the designer was in a hurry. What breaks
first: two events in one cycle, the last and the first value of a counter, a full or an empty
buffer, an error next to a good access, a write while a lock is set, a lock that comes back open, a
reset in the middle of an access, an address that is just out of range.""",
}

SURVIVORS = """\

The checker of round 1 is made of your drafts. Those that are missing did not pass. It is:

```systemverilog
{checker}
```
{open}"""

OPEN = """\
No draft is left for these requirements, so write new assertions for them: {names}.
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
- surviving_mutants: faulty versions of the design that no remaining assertion noticed. You
  see each one as a black box, as a trace of the ports from reset on: the inputs, the outputs
  of the correct design (golden_outputs), and those outputs of the faulty version that differ
  (mutant_outputs). Each value is hexadecimal, one for each cycle from first_cycle on. The last
  one is from differs_in_cycle, the first cycle in which the two differ.
- mutants_without_witness: how many more survive without such a trace.

An empty list is left out. {large}Decide from the specification whether each rejected assertion was
wrong. Do not weaken a correct requirement to make it pass. Do not write an assertion for one
trace: find the requirement of the specification that the faulty outputs break, and assert it
for all inputs. Answer with the complete new checker in one ```systemverilog block. It
replaces the old one, so repeat the assertions that were good.
"""
