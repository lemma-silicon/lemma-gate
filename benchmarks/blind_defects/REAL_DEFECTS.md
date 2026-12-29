Real-defect recall: 4 of 7

| Defect | Upstream commit | Found by | Cycle | Certified kill rate of the suite |
| --- | --- | --- | --- | --- |
| Defect of eth_axis_rx, corrected on 2014-09-25 | [alexforencich/verilog-ethernet@ac57a22](https://github.com/alexforencich/verilog-ethernet/commit/ac57a22050804f139cd75ef88995e35104c71f5d) | `a_early` | 5 | held-out 21 of 39, 53.85 %<br>tuning 36 of 58, 62.07 % |
| Defect of ptp_perout, corrected on 2021-03-30 | [alexforencich/verilog-ethernet@42950ab](https://github.com/alexforencich/verilog-ethernet/commit/42950abf127e6247d328d3246032db026c698df4) | `a_step_error` | 4 | held-out 5 of 38, 13.16 %<br>tuning 4 of 57, 7.02 % |
| Defect of axi_ram_wr_if, corrected on 2019-05-06 | [alexforencich/verilog-axi@7b33dde](https://github.com/alexforencich/verilog-axi/commit/7b33dde0699555b04256e07ed751cc133252efe8) | missed: no assertion can fail on it, at any depth | - | held-out 32 of 38, 84.21 %<br>tuning 38 of 58, 65.52 % |
| Defect of cc_lfsr_16bit, corrected on 2026-12-15 | [pulp-platform/common_cells@c2bbfab](https://github.com/pulp-platform/common_cells/commit/c2bbfab99a332ed87cc5b7461b362d9d086e73e6) | missed: no assertion can fail on it, at any depth | - | held-out 4 of 6, 66.67 %<br>tuning 6 of 11, 54.55 % |
| Defect of cc_passthrough_stream_fifo, corrected on 2026-06-30 | [pulp-platform/common_cells@c777d27](https://github.com/pulp-platform/common_cells/commit/c777d27e5aa585f6c53cc68fbbcae6a542d9b1c1) | `a_one_cycle` | 4 | held-out 25 of 26, 96.15 %<br>tuning 33 of 37, 89.19 % |
| Defect of axis_pipeline_fifo, corrected on 2021-09-28 | [alexforencich/verilog-axis@0b5fc5b](https://github.com/alexforencich/verilog-axis/commit/0b5fc5b0e0a0b240ed782637386d74cd2f238306) | `a_not_empty` | 29 | held-out 19 of 25, 76 %<br>tuning 24 of 47, 51.06 % |
| Defect of axil_interconnect, corrected on 2019-06-12 | [alexforencich/verilog-axi@b0cda50](https://github.com/alexforencich/verilog-axi/commit/b0cda50abaaa1786dc6685f6b9bca59eecadf4ca) | missed: no assertion can fail on it, at any depth | - | held-out 12 of 29, 41.38 %<br>tuning 23 of 47, 48.94 % |
