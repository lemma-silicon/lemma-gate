# secure_reg_alert_ctrl

A block with eight 32-bit registers behind a valid/ready bus. It watches a stream of samples and
reports each sample that is out of range. Software can lock the configuration until the next reset.
A corrupted request or a broken bus protocol raises a fatal alert that only a reset clears.

"Cycle t" is a rising edge of `clk_i` and the values of all signals just before it. All outputs
except `req_ready_o` come from registers. `req_ready_o` also depends on `rsp_ready_i` in the same
cycle.

## Reset

`rst_ni` is asynchronous and active low. While it is 0:

- `rsp_valid_o`, `rsp_error_o`, `irq_o`, `recov_alert_o` and `fatal_alert_o` are 0, and
  `rsp_rdata_o` is 0.
- Every register has its reset value.
- No request is accepted, no sample is taken, and nothing is recorded, whatever the inputs are.

## Bus

### Request

A request is accepted in cycle t if `rst_ni`, `req_valid_i` and `req_ready_o` are 1 in cycle t.

- `req_ready_o` is 1 exactly if `rsp_valid_o` is 0 or `rsp_ready_i` is 1. So a new request can be
  accepted in the same cycle in which the last response is taken.
- `req_write_i` is 1 for a write and 0 for a read. A write always writes all 32 bits.
- `req_parity_i` makes the number of ones in `req_write_i`, `req_addr_i`, `req_wdata_i` and
  `req_parity_i` together even. This holds for reads too, where `req_wdata_i` has no other use.

### Response

Each accepted request gets one response, and there is at most one open response.

- If a request is accepted in cycle t, `rsp_valid_o` is 1 in cycle t+1. Until then there is no
  response to it.
- The response stays, with the same `rsp_rdata_o` and `rsp_error_o`, until a cycle in which
  `rsp_ready_i` is 1.
- After the response is taken in cycle t, `rsp_valid_o` is 0 in cycle t+1, unless another request
  was accepted in cycle t.
- While `rsp_valid_o` is 0, `rsp_rdata_o` and `rsp_error_o` are 0.

`rsp_error_o` is 1 if the access is refused:

1. The parity is wrong.
2. `req_addr_i` is not a multiple of 4.
3. `req_addr_i` is 0x20 or more.
4. It is a write to a read-only register.
5. It is a write to `CTRL`, `THRESH_LO` or `THRESH_HI` while `REGWEN` is 0.
6. It is a write while `fatal_alert_o` is 1.

A refused access changes no register, and its `rsp_rdata_o` is 0. All other accesses succeed with
`rsp_error_o` 0. A successful write also returns `rsp_rdata_o` 0. A successful read returns the
value that the register has in the cycle in which the request is accepted.

### Rule for a request that waits

If `req_valid_i` is 1 and `req_ready_o` is 0 in cycle t, the request must still be there in cycle
t+1: `req_valid_i` is 1, and `req_write_i`, `req_addr_i`, `req_wdata_i` and `req_parity_i` have the
same values as in cycle t. If not, cycle t+1 has a protocol violation. A request that breaks this
rule is otherwise treated like any other.

## Registers

A successful write in cycle t changes the register from cycle t+1 on. Bits that are not listed read
as 0, and a write to them has no effect.

| Address | Name | Access | Reset | Content |
| --- | --- | --- | --- | --- |
| 0x00 | `CTRL` | read, write, locked by `REGWEN` | 0x0 | bit 0 `ENABLE`: the monitor takes samples; bit 1 `IRQ_EN`: `irq_o` is enabled |
| 0x04 | `THRESH_LO` | read, write, locked by `REGWEN` | 0x0000 | bits 15:0, the lowest value in range |
| 0x08 | `THRESH_HI` | read, write, locked by `REGWEN` | 0xFFFF | bits 15:0, the highest value in range |
| 0x0C | `REGWEN` | read, write 0 to clear | 0x1 | bit 0: 1 = the locked registers can be written |
| 0x10 | `INTR_STATE` | read, write 1 to clear | 0x0 | bit 0: there was a range event |
| 0x14 | `EVENT_COUNT` | read only | 0x0 | bits 2:0, the number of range events, at most 7 |
| 0x18 | `FAULT_CAUSE` | read only | 0x0 | bit 0 parity, bit 1 protocol: the reason for the fatal alert |
| 0x1C | `SCRATCH` | read, write | 0x0 | bits 31:0, free for software |

`REGWEN` can only go from 1 to 0. A write with bit 0 = 0 clears it. A write with bit 0 = 1
succeeds and has no effect. After it is 0, only a reset makes it 1 again. `REGWEN` does not lock
`REGWEN`, `INTR_STATE` or `SCRATCH`.

## Range monitor

There is a range event in cycle t if `rst_ni` and `sample_valid_i` are 1, `ENABLE` is 1, and
`sample_i` is less than `THRESH_LO` or greater than `THRESH_HI`. The comparison is unsigned and uses
the register values of cycle t. A sample that is equal to a threshold is in range.

For each range event in cycle t:

- `INTR_STATE` bit 0 is 1 in cycle t+1. If a write clears the bit in the same cycle t, the event
  wins.
- `EVENT_COUNT` is one higher in cycle t+1. It stays at 7 when it has reached 7.
- `recov_alert_o` is 1 in cycle t+2.

`recov_alert_o` is 1 in no other cycle. So it is a pulse of one cycle for a single event, and events
in consecutive cycles give a longer pulse. A write to `CTRL` after the event does not stop the alert.
A reset does.

`irq_o` is 1 exactly while `INTR_STATE` bit 0 and `IRQ_EN` are both 1.

## Fatal alert

There is a violation in cycle t if one of these is true:

- **Parity:** a request with wrong parity is accepted in cycle t.
- **Protocol:** cycle t has a protocol violation, see "Rule for a request that waits".

If there is a violation in cycle t, `fatal_alert_o` is 1 in cycle t+1, not earlier and not later.
It stays 1 until reset. Without a violation it is never 1.

`FAULT_CAUSE` records the first violation from cycle t+1 on. Both bits are set if both kinds occur in
that same cycle. Later violations do not change it.

After a fatal alert, reads and the range monitor work as before. Writes are refused.
