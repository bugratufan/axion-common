# Bus Bridges

Twelve bridges: any of AXI4-Lite, APB and AHB-Lite to any other, and AXI4-Lite to and from Avalon-MM,
Wishbone B4 and OBI 1.x. A bridge has an upstream port for the master and a downstream port for the
slave; only the record types differ. Chain two bridges through AXI4-Lite to connect, say, an OBI core
to APB peripherals.

| Bridge | Upstream (master side) | Downstream (slave side) | Generic |
|--------|------------------------|-------------------------|---------|
| `axion_axi_lite_to_apb` | AXI4-Lite | APB | `G_REJECT_PARTIAL_WRITES` |
| `axion_axi_lite_to_ahb_lite` | AXI4-Lite | AHB-Lite | - |
| `axion_apb_to_axi_lite` | APB | AXI4-Lite | `G_USE_PSTRB` |
| `axion_apb_to_ahb_lite` | APB | AHB-Lite | `G_USE_PSTRB` |
| `axion_ahb_lite_to_apb` | AHB-Lite | APB | `G_REJECT_PARTIAL_WRITES` |
| `axion_ahb_lite_to_axi_lite` | AHB-Lite | AXI4-Lite | - |
| `axion_axi_lite_to_avalon` | AXI4-Lite | Avalon-MM | - |
| `axion_axi_lite_to_wishbone` | AXI4-Lite | Wishbone B4 | `G_PIPELINED` |
| `axion_axi_lite_to_obi` | AXI4-Lite | OBI 1.x | - |
| `axion_avalon_to_axi_lite` | Avalon-MM | AXI4-Lite | - |
| `axion_wishbone_to_axi_lite` | Wishbone B4 | AXI4-Lite | `G_PIPELINED` |
| `axion_obi_to_axi_lite` | OBI 1.x | AXI4-Lite | - |

```vhdl
entity axion_axi_lite_to_apb is            -- axion_<upstream bus>_to_<downstream bus>
    generic (
        G_REJECT_PARTIAL_WRITES : boolean := false   -- bridges with an APB downstream port
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;            -- synchronous, active low
        UP_M2S  : in  t_axi_lite_m2s;       -- upstream port: the master connects here
        UP_S2M  : out t_axi_lite_s2m;
        DN_M2S  : out t_apb_m2s;            -- downstream port: the slave connects here
        DN_S2M  : in  t_apb_s2m
    );
end entity;
```

## What every bridge does

- **One transfer at a time, in order.** A bridge finishes the downstream transfer before it starts the
  next one. There is no timeout: the bridge waits for the slave as long as it takes.
- **Addresses** are forwarded unchanged, word aligned on every downstream port except AHB-Lite. The byte
  position of an AHB-Lite transfer travels in the byte lanes.
- **Reads are whole words.** `HSIZE` and `HADDR[1:0]` of an AHB-Lite read are ignored; the master picks
  its bytes from the word, as on any 32-bit AHB-Lite bus.
- **Byte lanes** are preserved: `WSTRB`, `PSTRB`, AHB `HSIZE` + `HADDR[1:0]`, Avalon `byteenable`,
  Wishbone `SEL` and OBI `be` are converted into each other.
- **Errors** are converted between `SLVERR`/`DECERR`, `PSLVERR`, the two-cycle AHB `ERROR` response,
  the Avalon `response` of a read, Wishbone `ERR` and OBI `err`. A bridge reports every error as a slave
  error. The read data of a failed read is zero. Avalon-MM has no write response: a write to an
  Avalon-MM slave cannot fail, and an Avalon-MM master is not told when its write failed.
- **Protection bits**: `AxPROT`/`PPROT` bit 0 (privileged) and bit 2 (instruction) map to `HPROT[1]` and
  `not HPROT[0]`; the non-secure bit travels between AXI4-Lite and APB. Avalon-MM, Wishbone and OBI 1.x
  have none: transfers from them carry `AxPROT = 000`.

## Timing

Every output of a bridge is a register, and there is exactly one register between the two ports in each
direction. Nothing passes through a bridge combinationally, so bridges can be put in series without
building a long path, and each bridge adds the same, fixed number of cycles. The one exception stays on
its own port: `DN_M2S.hready` of an AHB-Lite downstream port is a copy of `DN_S2M.hreadyout`, as the
bus-wide HREADY has to be.

| Upstream bus | Clock cycles per transfer, slave without wait states | Back to back, one transfer every |
|--------------|:----------------------------------------------------:|:--------------------------------:|
| AXI4-Lite | 4 | 3 cycles |
| APB | 4 | 4 cycles |
| AHB-Lite, read | 4 | 3 cycles |
| AHB-Lite, write | 5 (the data arrives one cycle after the address) | 4 cycles |
| Avalon-MM, Wishbone, OBI | 4 | 4 cycles |
| AXI4-Lite to Avalon-MM or classic Wishbone | 3 (the slave can answer in the first cycle) | 2 cycles |
| AXI4-Lite to pipelined Wishbone or OBI | 4 | 3 cycles |

The count is as the master sees it: from the cycle in which it presents the request to the cycle in
which it samples the response. Wait states of the slave add one cycle each. The numbers are for reads
and for writes of a whole word; a write that has to be split into two AHB-Lite transfers takes one more.
The back-to-back period is for a stream of reads or of writes: a read queued behind a write (or the
other way round) on an AXI4-Lite upstream port starts in the cycle the write completes, without the
extra cycle.

### A write, cycle by cycle

![axion_axi_lite_to_apb: write](waveforms/axi_to_apb_write.svg)

| Cycle | What happens |
|-------|--------------|
| 0 | The master presents `AW` and `W`. `AWREADY` and `WREADY` are already high, so both are taken at the next rising edge. |
| 1 | APB setup phase: `PSEL`, `PADDR`, `PWDATA`. This is the register stage on the way down. |
| 2 | APB access phase: `PENABLE`. The slave answers with `PREADY`. |
| 3 | `BVALID` with the response. This is the register stage on the way up. |

A read takes the same four cycles; the read data comes back with `RVALID`:

![axion_axi_lite_to_apb: read](waveforms/axi_to_apb_read.svg)

### Wait states and errors

The bridge holds the access phase while `PREADY` is low. Three wait states make the transfer three cycles
longer:

![axion_axi_lite_to_apb: slave with wait states](waveforms/axi_to_apb_wait.svg)

`PSLVERR` in the last cycle of the access phase becomes `SLVERR` on the B channel:

![axion_axi_lite_to_apb: error](waveforms/axi_to_apb_error.svg)

### Back-to-back transfers

No idle time is needed between transfers. An AXI4-Lite master that offers the next request without
waiting for the response gets one transfer every three cycles: the next address and data wait in the
holding registers (`AWREADY` and `WREADY` go low while they are full) and are issued as soon as the B
channel is free again:

![axion_axi_lite_to_apb: back to back](waveforms/axi_to_apb_back_to_back.svg)

### Bridges in series

Latencies add up. The six bridges between AXI4-Lite, APB and AHB-Lite in series
(AXI4-Lite → APB → AHB-Lite → AXI4-Lite → AHB-Lite → APB → AXI4-Lite) take 16 cycles for a write and 14
for a read:

![The six AXI4-Lite / APB / AHB-Lite bridges in series](waveforms/chain_write_read.svg)

## Upstream ports

### AXI4-Lite upstream

- `AW`, `W` and `AR` are accepted in any order and with any gap. A write starts when both its address
  and its data have arrived.
- A request that can run at once goes straight to the downstream port. Otherwise it waits in a one-entry
  holding register per channel, and the `READY` of that channel is low while the register is full.
- Reads and writes are executed one after the other. When both wait, they take turns, so neither
  direction can starve the other.
- `BVALID`/`RVALID` and their payload are held until `BREADY`/`RREADY`.

### APB upstream

![axion_apb_to_axi_lite](waveforms/apb_to_axi_write_read.svg)

- The transfer is taken straight from the setup phase: address, direction, data, byte lanes and
  protection bits are those of the setup phase. `PREADY` is low until the downstream transfer is done;
  `PRDATA` and `PSLVERR` are valid in the cycle `PREADY` is high.
- A master that drops `PSEL` before `PREADY` (which APB does not allow) gets no response for that
  transfer; the bridge finishes it downstream and then takes the next one. The bridge looks at `PSEL`
  only, not at `PENABLE`: whatever is on the bus with `PSEL` high once the previous transfer has ended
  is the next transfer.
- `PRDATA` is zero for writes and failed reads.
- `G_USE_PSTRB = false` is for APB3 masters, which have no `PSTRB`: every write covers the whole word.

### AHB-Lite upstream

![axion_ahb_lite_to_apb](waveforms/ahb_to_apb_write_read.svg)

- A read is issued straight from its address phase, a write in the first cycle of its data phase, when
  `HWDATA` is there.
- `HREADYOUT` is low while the downstream transfer runs. The address phase of the next transfer stays on
  the bus meanwhile, as the protocol requires of the master, and is taken when `HREADYOUT` rises:

![axion_ahb_lite_to_axi_lite: pipelined transfers](waveforms/ahb_to_axi_pipelined.svg)

- Every beat of a burst is handled as a single transfer; `IDLE` and `BUSY` are ignored, and so is a
  transfer with `HSEL` low. A master without `HSEL` and `HREADY` signals is connected as shown in
  [Getting Started](getting-started.md#the-bus-records).
- An error is the two-cycle `ERROR` response of the protocol: `HRESP` high with `HREADYOUT` low, then
  both high.

### Avalon-MM upstream

![axion_avalon_to_axi_lite](waveforms/avalon_to_axi_write_read.svg)

- `waitrequest` is high while the bridge is idle or busy and low for exactly one cycle, the cycle that
  completes the transfer; `readdata` and `response` belong to that cycle. A failed read answers
  `SLVERROR`; a failed write completes normally (no write response).
- Addresses are byte addresses: in Platform Designer set the agent's `addressUnits` to `SYMBOLS`.
- A host that withdraws `read`/`write` before `waitrequest` drops (which Avalon-MM does not allow) gets
  no response; the transfer still completes once downstream.

### Wishbone upstream

![axion_wishbone_to_axi_lite](waveforms/wb_to_axi_write_read.svg)

- Classic (`G_PIPELINED = false`): `CYC` and `STB` start a transfer; `ACK`, or `ERR` for a failed one,
  is high for one cycle. `STALL` is low.
- Pipelined (`G_PIPELINED = true`): `STALL` is low only while the bridge can take a request, so a
  master that issues requests back to back is throttled to one at a time.
- A cycle aborted by dropping `CYC` gets no acknowledge; the transfer still completes downstream.

### OBI upstream

![axion_obi_to_axi_lite](waveforms/obi_to_axi_write_read.svg)

- `gnt` is high while the bridge can take a request and does not depend on `req`. Every granted request,
  read or write, gets exactly one `rvalid`, with `err` for a failed one. Connects directly to the data
  port of an OBI core such as CV32E40P or Ibex.

## Downstream ports

### APB downstream

- APB4 with `PSTRB` and `PPROT`. One setup cycle, then the access phase until `PREADY`. Afterwards
  `PSEL` and `PENABLE` go low, unless the next request is already waiting: then its setup cycle follows
  at once and `PSEL` stays high.
- `G_REJECT_PARTIAL_WRITES = true` is for APB3 slaves, which ignore `PSTRB`: a write that does not cover
  the whole word is answered with an error by the bridge instead of silently writing all four bytes. The
  slave does not see it.

### AXI4-Lite downstream

- `AWVALID`, `WVALID` and `BREADY` are raised together; each `VALID` is released on its own handshake.
  `ARVALID` and `RREADY` likewise.
- The address is word aligned.

### AHB-Lite downstream

![axion_axi_lite_to_ahb_lite: write](waveforms/axi_to_ahb_write.svg)

- Single `NONSEQ` transfers. `DN_M2S.hsel` is `'1'` and `DN_M2S.hready` mirrors `DN_S2M.hreadyout`, so
  the port connects directly to one slave or to `axion_ahb_lite_mux`.
- AHB-Lite can only express aligned byte, halfword and word transfers. A write with any other byte-lane
  pattern is split into two transfers, lowest lane first; a write without any lane is skipped and
  answered OKAY. `WSTRB = 0111` becomes a halfword at offset 0 and a byte at offset 2:

![axion_axi_lite_to_ahb_lite: split write](waveforms/axi_to_ahb_split_write.svg)

- The two transfers of a split write are pipelined. An `ERROR` response to the first one cancels the
  second.
- An `ERROR` response is reported upstream once, after its second cycle:

![axion_apb_to_ahb_lite: error](waveforms/apb_to_ahb_error.svg)

### Avalon-MM downstream

![axion_axi_lite_to_avalon](waveforms/axi_to_avalon_write_read.svg)

- For agents that use `waitrequest` and no `readdatavalid`, such as the Avalon-MM register blocks of
  axion-hdl. `read` or `write` stays high until `waitrequest` is low; reads use `byteenable = 1111`.
- A read answered with `SLVERROR` or `DECODEERROR` fails.

### Wishbone downstream

![axion_axi_lite_to_wishbone](waveforms/axi_to_wb_write_read.svg)

- Classic: `CYC` and `STB` stay high until `ACK` or `ERR`. Pipelined: `STB` stays high while `STALL` is
  high, `CYC` until the acknowledge:

![axion_axi_lite_to_wishbone, pipelined](waveforms/axi_to_wb_pipelined.svg)

### OBI downstream

![axion_axi_lite_to_obi](waveforms/axi_to_obi_write_read.svg)

- `req` and the address phase are held until `gnt`; the response is taken with `rvalid`. One transfer
  is outstanding at a time.

## Choosing the generics

| Situation | Setting |
|-----------|---------|
| APB4 slave behind the bridge | `G_REJECT_PARTIAL_WRITES => false` (default) |
| APB3 slave behind the bridge (no `PSTRB`) | `G_REJECT_PARTIAL_WRITES => true` |
| APB4 master in front of the bridge | `G_USE_PSTRB => true` (default) |
| APB3 master in front of the bridge | `G_USE_PSTRB => false`; leave `pstrb` of the record unconnected |
| Wishbone B4 classic master or slave | `G_PIPELINED => false` (default) |
| Wishbone B4 pipelined master or slave (`STALL`) | `G_PIPELINED => true` |
