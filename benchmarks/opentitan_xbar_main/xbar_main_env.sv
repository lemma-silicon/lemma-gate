// The environment of the crossbar: one assumption on its ports, and no assertion.
//
// xbar_main has four clock and reset domains. lemma-gate models one clock, so all four clocks
// tick together. In the chip one reset manager drives the four resets. Here they are assumed to
// be equal in every cycle. Without this, one half of an asynchronous FIFO could be reset while
// the other half keeps its pointers, which the design is not made for.
module xbar_main_env (
  input logic clk,
  input logic rst_main_n,
  input logic rst_fixed_n,
  input logic rst_usb_n,
  input logic rst_io_n
);
  env_resets_together: assume property (@(posedge clk)
    rst_fixed_n == rst_main_n && rst_usb_n == rst_main_n && rst_io_n == rst_main_n);
endmodule

bind xbar_main xbar_main_env u_xbar_main_env (
  .clk(clk_main_i), .rst_main_n(rst_main_ni), .rst_fixed_n(rst_fixed_ni),
  .rst_usb_n(rst_usb_ni), .rst_io_n(rst_io_ni));
