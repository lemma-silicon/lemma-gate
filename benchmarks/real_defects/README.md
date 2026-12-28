# Would the suite have found a bug that really happened?

A planted fault is a model of a bug. This benchmark takes five real ones: files of two open-source projects from before and after the commit that corrected them.

1. The suite is proven on the **corrected** file, with an unbounded proof for each assertion.
2. It is graded there with planted faults, as every suite is. That gives the certified kill rate.
3. The whole file is replaced by the one from **before** the correction, and this change is graded like one single fault, with the same three stages and the same budgets.

The result is in [REAL_DEFECTS.md](REAL_DEFECTS.md), and [real_defects.json](real_defects.json) has the details. To repeat it:

```sh
python3 benchmarks/real_defects/replay.py
```

## What this shows, and what it does not

- **The suites are not blind.** Their author knew the five corrections, because choosing them means reading them. So the recall does not say how many unknown bugs a suite finds. It says that the method carries over from planted faults to real files, and that the assertions, written from the comments of each module and not from the diff, see these five.
- **What was fixed in advance:** the suites and configs were committed before any of them met a defective file, in the commit "Freeze the suites for five historical defects". No assertion was changed after that.
- **Five is no sample.** They were chosen by hand: one clock, small enough for a short proof, a public correction of behaviour and not of style, and a licence that allows a copy. There is no interval beside the number, because there is nothing that it could be an interval for.
- **One of the five never reaches an assertion.** The front end refuses the old `delta_counter`, because the level of its reset does not fit the edge. That is a good result for the user and no merit of the suite, so it is counted apart.

## What the suites assume

| Suite | Assumption | Why |
| --- | --- | --- |
| `fifo_v3`, `delta_counter` | none | |
| `stream_throttle` | a response belongs to an open request | the module says so in its first comment |
| `axis_frame_len` | `tkeep` has no holes | a rule of the library |
| `axis_fifo` | `tvalid` is low during reset; a reset lasts at least two cycles | the first is a rule of AXI4-Stream. The second is a need of this old version: after a reset of one cycle in the middle of a frame, its write address is one off. Upstream removed those address registers in 2020 (`84cffec`) |

## Sources and licences

[defects.yaml](defects.yaml) has the repository, the full commit, the date, the path and the SHA-256 of every file. The runner checks each hash first. The files are unchanged copies.

| Project | Licence |
| --- | --- |
| [pulp-platform/common_cells](https://github.com/pulp-platform/common_cells), Copyright ETH Zurich and University of Bologna | Solderpad Hardware License 0.51, [text](licenses/common_cells.LICENSE) |
| [alexforencich/verilog-axis](https://github.com/alexforencich/verilog-axis), Copyright Alex Forencich | MIT, [text](licenses/verilog-axis.COPYING) |

`stream_throttle` also needs the package `cc_pkg.sv` and two headers. Both versions use them as they are in the corrected commit. That commit changed one function of the package too, for a width of 2^32 only.

## Adding one

Add a section to `defects.yaml`, the two files, a suite and a `lemma.yaml`. Commit the suite before you run it on the defective file. If it misses the defect, that is the result: please do not repair the suite afterwards.
