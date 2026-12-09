# AXI4-Lite Interconnect

Four modules connect an AXI4-Lite master to AXI4-Lite slaves without changing the protocol.

| Module | Slaves | Who decides where a request goes | Address the slave sees |
|--------|:------:|----------------------------------|------------------------|
| [`axion_axi_lite_smart_bridge`](#axion_axi_lite_smart_bridge) | N | The bridge, from an address map in its generics | unchanged |
| [`axion_axi_lite_bridge`](#axion_axi_lite_bridge) | N | The slaves: every request goes to all of them | unchanged |
| [`axion_axi_lite_filter`](#axion_axi_lite_filter) | 1 | The filter: one address window | unchanged |
| [`axion_axi_lite_router`](#axion_axi_lite_router) | 1 | The router: one address window | minus the base address |

Which one to use:

- Several slaves with **fixed address ranges**: the smart bridge. Only the addressed slave sees a
  transaction, unmapped addresses are answered at once, and a slave that hangs cannot block the others
  for longer than two timeout periods.
- Several **register blocks that already check their own address** (the blocks Axion-HDL generates
  answer `SLVERR` to anything outside their map): the broadcast bridge. There is no address map to keep
  in step with the register blocks.
- A slave that must **only be reachable in part** of its range, or that would misbehave on addresses it
  does not own: put a filter in front of it.
- A slave that **decodes from address 0** but sits at a base address in the system: put a router in
  front of it.

The modules combine: a smart bridge with a router or a filter on some of its ports is
`examples/axi_interconnect.vhd` ([Examples](examples.md)).

## axion_axi_lite_smart_bridge

Routes each transaction to the one slave whose address range contains its address.

```vhdl
u_bridge : entity axion_common.axion_axi_lite_smart_bridge
    generic map (
        G_BASE_ADDRS    => (0 => x"00001000", 1 => x"00002000", 2 => x"80000000"),
        G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"000000FF", 2 => x"7FFFFFFF"),
        g_SLAVE_TIMEOUT => 256
    )
    port map (
        i_clk         => clk,
        i_rst_n       => rst_n,
        M_AXI_M2S     => cpu_m2s,          -- the master connects here
        M_AXI_S2M     => cpu_s2m,
        S_AXI_ARR_M2S => slave_m2s,        -- t_axi_lite_m2s_array(0 to 2)
        S_AXI_ARR_S2M => slave_s2m
    );
```

| Generic | Meaning |
|---------|---------|
| `G_BASE_ADDRS` | First address of every slave. The length of the array is the number of slaves. No default. |
| `G_ADDR_RANGES` | Size of every range minus one: slave *i* owns `base(i)` to `base(i) + range(i)`, both inclusive. No default. |
| `g_SLAVE_TIMEOUT` | Clock cycles the selected slave has to respond. Default 256. |

The two arrays must have the same length; elaboration stops with a failure otherwise. The port arrays
have the index range of `G_BASE_ADDRS`.

### Routing

![axion_axi_lite_smart_bridge: routing](waveforms/smart_routing.svg)

- The request appears on the port of the selected slave only; the other ports stay idle. If ranges
  overlap, the lowest index wins.
- Address, data, byte strobes and protection bits are forwarded unchanged. The address is neither
  aligned nor reduced by the base address.
- The response code of the slave (`OKAY`, `SLVERR`, `DECERR`) is passed to the master.
- Like the bus bridges, the smart bridge has one register stage in each direction: 4 clock cycles per
  transaction with a slave that answers at once, and no combinational path from one port to another.
- `AW`, `W` and `AR` are accepted in any order; a read and a write that wait together take turns.

### Unmapped addresses

![axion_axi_lite_smart_bridge: unmapped address](waveforms/smart_unmapped.svg)

An address outside every range is answered with `SLVERR` (read data zero) after 3 cycles. No slave sees
anything.

### Timeout

![axion_axi_lite_smart_bridge: timeout](waveforms/smart_timeout.svg)

The waveform is recorded with `g_SLAVE_TIMEOUT = 8`.

- The selected slave has exactly `g_SLAVE_TIMEOUT` clock cycles, counted from the cycle the request is
  on its port (cycles 1 to 8 above). A response in the last of them is still accepted.
- After that the master gets `SLVERR` (cycle 9).
- AXI does not allow a request to be withdrawn, so it **stays on the port** of the slow slave. The next
  transaction waits. When the late response arrives (cycle 13) it is taken and thrown away, and the next
  transaction starts in the cycle after.
- The timeout counts from the start of each transaction.
- A read that the slave answers with an error returns zero as read data.

### A slave that never answers

![axion_axi_lite_smart_bridge: given up](waveforms/smart_given_up.svg)

- A slave that is still silent after a second timeout period is **given up**: the request is withdrawn
  from its port, and the next transaction starts one cycle later. Withdrawing a request is the one
  thing AXI does not allow; the bridge does it in order not to hang with the slave.
- If the slave had accepted the address (or, for a write, address or data), it still owes a response.
  The bridge keeps `RREADY`/`BREADY` of that port high and waits for it in the background. Until it
  has arrived, requests of that direction for this slave are answered with `SLVERR` at once, as for an
  unmapped address (the read of `0x2014` above, answered in cycle 21 without any activity on the
  port). The other slaves, and the other direction of the same slave, are served as usual.
- When the response finally arrives (cycle 27) it is thrown away, and the slave is back in service (the
  read of `0x2018`). A late response can therefore never be mistaken for the answer to a later request.
- A slave that never delivers the response stays out of service until reset. A slave that had
  accepted nothing owes nothing: the next request for it is tried again.

Choose `g_SLAVE_TIMEOUT` above the longest response time of a healthy slave. A slave that needs longer
than the timeout once in a while costs the master a `SLVERR` and at most two timeout periods of bus
time.

## axion_axi_lite_bridge

The broadcast bridge. It has no address map: every request is put on all slave ports and the slaves
decide by themselves.

```vhdl
u_bridge : entity axion_common.axion_axi_lite_bridge
    generic map (
        G_NUM_SLAVES    => 3,
        G_TIMEOUT_WIDTH => 8                -- timeout = 2**8 = 256 clock cycles
    )
    port map (
        i_clk         => clk,
        i_rst_n       => rst_n,
        M_AXI_M2S     => cpu_m2s,
        M_AXI_S2M     => cpu_s2m,
        S_AXI_ARR_M2S => block_m2s,         -- t_axi_lite_m2s_array(0 to 2)
        S_AXI_ARR_S2M => block_s2m
    );
```

| Generic | Meaning |
|---------|---------|
| `G_NUM_SLAVES` | Number of slave ports. Default 2. |
| `G_TIMEOUT_WIDTH` | The timeout is `2**G_TIMEOUT_WIDTH` clock cycles. Default 4 (16 cycles). |

> **Warning:** a write reaches **every** slave. Use this bridge only with slaves that ignore requests
> for addresses they do not own and answer them with an error, such as the register blocks Axion-HDL
> generates. A slave that mirrors its registers over the whole address space would be written by every
> write.

### The first OKAY wins

![axion_axi_lite_bridge: first OKAY](waveforms/bridge_first_okay.svg)

- The request is put on all slave ports in the same cycle, with identical address, data, strobes and
  protection bits.
- The first `OKAY` response is returned to the master at once, for a read together with the data of that
  slave. If several slaves answer `OKAY` in the same cycle, the lowest index wins.
- Every slave sees each request exactly once: the `VALID` of a channel is released in the cycle after
  that slave accepted it, however long the other slaves take.
- One register stage in each direction, as in the bus bridges: 4 clock cycles per transaction when the
  slaves answer at once.

### Nobody owns the address

![axion_axi_lite_bridge: all slaves answer with an error](waveforms/bridge_all_error.svg)

If no slave answers `OKAY`, the bridge has to wait for all of them: the master gets `SLVERR` in the
cycle after the last error response. The read data is zero. The bridge always reports `SLVERR`, also
when the slaves answer `DECERR`.

### Slow slaves: the drain

![axion_axi_lite_bridge: drain](waveforms/bridge_drain.svg)

The master has its `OKAY` in cycle 3, but slave 2 has not answered yet. Its request cannot be withdrawn,
so the bridge keeps waiting for it: the next read (offered in cycle 4) is held back, `ARREADY` goes low,
and it starts in cycle 10, after slave 2 has delivered its late response. Late responses are discarded.

### Timeout

![axion_axi_lite_bridge: timeout](waveforms/bridge_timeout.svg)

The waveform is recorded with `G_TIMEOUT_WIDTH = 3`.

- If no slave has answered `OKAY` after `2**G_TIMEOUT_WIDTH` clock cycles, the master gets `SLVERR`
  (cycle 9 above; the request was on the ports from cycle 1 to cycle 8). An `OKAY` in the last of those
  cycles is still accepted.
- The drain has a timeout period of its own. Slaves that are still silent at its end are **given up**:
  their requests are withdrawn (cycle 17), and the next transaction starts one cycle later.
- A slave that answers with an error does not end the wait for a silent one: some other slave could
  still answer `OKAY`.

### A slave that never answers

![axion_axi_lite_bridge: given up](waveforms/bridge_given_up.svg)

A slave that was given up after it had accepted the request still owes a response. The bridge keeps
`RREADY`/`BREADY` of its port high and waits for it in the background (slave 2 above, from cycle 1).
Until the response has arrived the slave gets no further request of that direction: the read in cycle
13 goes to slaves 0 and 1 only and is answered without waiting for slave 2. The late response (cycle
18) is thrown away, and the next read reaches all three slaves again. A late response can therefore
never be mistaken for the answer to a later request. A slave that never delivers its response stays
left out until reset; a slave that had accepted nothing owes nothing and gets the next request.

## axion_axi_lite_filter

Lets transactions pass only inside one address window and answers everything else itself.

```vhdl
u_filter : entity axion_common.axion_axi_lite_filter
    generic map (
        G_ADDR_BEGIN => x"00010000",        -- first address that passes (default 0x0000_0000)
        G_ADDR_END   => x"000100FF"         -- last address that passes  (default 0xFFFF_FFFF)
    )
    port map (
        i_clk   => clk,
        i_rst_n => rst_n,
        UP_M2S  => up_m2s,                  -- the master side
        UP_S2M  => up_s2m,
        DN_M2S  => dn_m2s,                  -- the slave
        DN_S2M  => dn_s2m
    );
```

![axion_axi_lite_filter: pass and block](waveforms/filter_pass_block.svg)

- **Inside the window** (first write above): after one cycle for checking the address, the channels of
  the transaction are connected through until its response handshake. The connection is combinational,
  so no register stage is added: `dn_awvalid` follows `up_awvalid`, and `up_bvalid` follows `dn_bvalid`,
  in the same cycle. The address is unchanged.
- **Outside the window** (second write): the filter takes the request itself and answers `SLVERR`, read
  data zero. The slave sees nothing. The response is held until the master takes it.
- Both ends of the window are inclusive, to the byte.

### One transaction at a time

The filter connects only the channels of the transaction it has checked, and each request channel only
until its handshake. A request the master presents early has to wait upstream until its own address has
been checked:

![axion_axi_lite_filter: read during write](waveforms/filter_read_during_write.svg)

Here a read *outside* the window arrives while a write *inside* it is in progress. The read waits
(`up_arready` stays low), the write completes, then the read is checked and answered with `SLVERR`.
`dn_arvalid` never rises. A read and a write that wait together take turns.

> **Note:** the filter and the router have no timeout: they wait for the slave, and for the master, as
> long as it takes. Put them behind a smart bridge if a slave may hang.
>
> The pass-through is combinational. A filter does not shorten timing paths between the master
> and the slave; put it next to a module with registered ports (any bridge of this library) if that
> matters.

## axion_axi_lite_router

A filter that also subtracts the base address, for slaves that decode from address 0.

```vhdl
u_router : entity axion_common.axion_axi_lite_router
    generic map (
        G_BASE_ADDR  => x"00040000",        -- first address that passes (default 0x0000_0000)
        G_ADDR_RANGE => x"0000FFFF"         -- window size minus one: last address = base + range
    )                                       -- (default 0xFFFF_FFFF)
    port map (
        i_clk   => clk,
        i_rst_n => rst_n,
        UP_M2S  => up_m2s,
        UP_S2M  => up_s2m,
        DN_M2S  => dn_m2s,
        DN_S2M  => dn_s2m
    );
```

![axion_axi_lite_router: address offset](waveforms/router_offset.svg)

The master writes and reads `0x0004_0124`; the slave sees `0x0000_0124`. Everything else is as in the
filter: one transaction at a time, combinational pass-through, `SLVERR` outside the window. The window
may end at `0xFFFF_FFFF`.
