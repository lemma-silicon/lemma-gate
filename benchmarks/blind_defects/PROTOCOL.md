# Blind recall of real defects: the protocol

Written and committed before any defect was chosen. The git history of this folder is the evidence for the order of the steps.

**The question.** A suite is written from the ports and the documentation of a module. Does it find a bug that the module really had? And does the certified kill rate of that suite say anything about it?

**Who writes the suites.** An AI model (Claude), which also maintains this repository. It does not look at the bug, at the fix, or at the body of the module. One limit cannot be removed: the repositories are public, so the model may have seen them in training. No defect of `../real_defects/` is used here, because those were read before.

## 1. Choice of the defects, by a script

`select_defects.py` chooses. It prints and writes no commit message, no diff and no line of a module body.

- The repositories, and the commit up to which each one is searched, are in the script.
- A candidate is a commit whose message has the word *fix*, *bug*, *error*, *incorrect* or *wrong*, that is no merge, and that changes exactly one file of synthesizable RTL.
- The module has the same ports and parameters before and after, one clock and one reset.
- Both versions elaborate with their default parameters, with the other files of the same folder and commit.
- The module is small enough: at most 700 bits of registers and memory after synthesis.
- **An output differs** between both versions within 20 cycles after a reset. A bounded search shows it. So a change of a comment or of the style is no candidate.
- At most two defects from one repository, and one from each module.
- The candidates are ordered by the SHA-256 of a fixed word and the hash of the commit. The first eight that pass are taken. Nobody chooses among them.

## 2. The specification that the author gets

For each defect, the script writes `<module>/SPEC.txt`: the text of the file **before the fix**, from its start to the end of the port list. It holds the comments of the authors, the parameters and the ports. The author may also use public standards, such as AXI4-Stream, that the text names.

## 3. The suites, sealed

The author writes `<module>/<module>_sva.sv` and may check it against an empty module with the same ports, for syntax only. Then all suites are committed together with their hashes in `sealed.json`. Up to that commit, no suite has run on any version of a real module.

## 4. After the seal

No suite is edited. Nothing is added.

1. The suite runs on the **fixed** module. An assertion that does not hold there is a wrong guess about the specification. It is taken out by name, by this rule and not by choice, and it is listed. The same for one without a proof, for a cover that is not reached, and for an assertion that is never triggered. An assumption is never taken out.
2. What is left is graded on planted faults of the fixed module: the certified kill rate.
3. The same assertions run on the module **before the fix**. The defect is found if one of them fails. Else it is missed, and a miss is reported like a hit.
4. If a suite has no assertion left, its defect is missed.

Every one of the eight is reported, whatever comes out. If a tool cannot finish one of them, it is reported as not finished, and it counts as missed in the recall.
