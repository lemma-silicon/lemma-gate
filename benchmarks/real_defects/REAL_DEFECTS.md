Real-defect recall: 4 of 4, and 1 more that the front end refused before any assertion

| Defect | Upstream commit | Found by | Cycle | Certified kill rate of the suite |
| --- | --- | --- | --- | --- |
| A fall-through FIFO shows old data while a word is pushed into the empty queue | [pulp-platform/common_cells@7f38705](https://github.com/pulp-platform/common_cells/commit/7f387051a80f91afa65a8f4151da481bd2ec8bfb) | `a_falls_through` | 3 | held-out 26 of 27, 96.3 %<br>tuning 40 of 42, 95.24 % |
| The sticky overflow flag is held in reset while the reset is not active | [pulp-platform/common_cells@554ebbc](https://github.com/pulp-platform/common_cells/commit/554ebbcdd3d4d55f9d94dbee47f957af93a835a8) | refused by the front end before any assertion | - | held-out 13 of 13, 100 %<br>tuning 20 of 20, 100 % |
| A credit of zero lets every request through | [pulp-platform/common_cells@8ae4c68](https://github.com/pulp-platform/common_cells/commit/8ae4c683912846b93134fcd00293e72b7696b977) | `a_ready_limit` | 3 | held-out 6 of 6, 100 %<br>tuning 9 of 9, 100 % |
| A frame that overflowed is accepted again after a pause, with words missing | [alexforencich/verilog-axis@a9c04a4](https://github.com/alexforencich/verilog-axis/commit/a9c04a465150ae5fc9cd8f32906213d9ba9afb06) | `a_long_frame_dropped` | 9 | held-out 44 of 47, 93.62 %<br>tuning 68 of 74, 91.89 % |
| The length of a frame with one transfer includes the frame before it | [alexforencich/verilog-axis@0b2066a](https://github.com/alexforencich/verilog-axis/commit/0b2066abe3d8983a120cb8afe598c2710f2e5be6) | `a_length` | 5 | held-out 7 of 8, 87.5 %<br>tuning 13 of 13, 100 % |
