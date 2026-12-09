# Protocol Adapters

Every bus bridge is two adapters back to back: a *slave adapter* that speaks the upstream protocol and
a *master adapter* that speaks the downstream protocol. Between them is a small protocol-neutral
request/response bus.

```
              axion_apb_to_axi_lite
   ┌──────────────────────────────────────────────┐
   │  axion_apb_slave_if      axion_axi_lite_master_if
APB│  ┌──────────────┐  REQ   ┌──────────────┐    │AXI4-Lite
──────▶│              │───────▶│              │────────▶
◀──────│              │◀───────│              │◀────────
   │  └──────────────┘  RSP   └──────────────┘    │
   └──────────────────────────────────────────────┘
```

| Adapter | Bus port | Bus port names | Generic |
|---------|----------|----------------|---------|
| `axion_axi_lite_slave_if` | AXI4-Lite slave | `AXI_M2S` (in), `AXI_S2M` (out) | - |
| `axion_apb_slave_if` | APB slave | `APB_M2S` (in), `APB_S2M` (out) | `G_USE_PSTRB` (default `true`) |
| `axion_ahb_lite_slave_if` | AHB-Lite slave | `AHB_M2S` (in), `AHB_S2M` (out) | - |
| `axion_axi_lite_master_if` | AXI4-Lite master | `AXI_M2S` (out), `AXI_S2M` (in) | - |
| `axion_apb_master_if` | APB master | `APB_M2S` (out), `APB_S2M` (in) | `G_REJECT_PARTIAL_WRITES` (default `false`) |
| `axion_ahb_lite_master_if` | AHB-Lite master | `AHB_M2S` (out), `AHB_S2M` (in) | - |
| `axion_avalon_slave_if` | Avalon-MM agent | `AVS_M2S` (in), `AVS_S2M` (out) | - |
| `axion_avalon_master_if` | Avalon-MM host | `AVM_M2S` (out), `AVM_S2M` (in) | - |
| `axion_wb_slave_if` | Wishbone B4 slave | `WB_M2S` (in), `WB_S2M` (out) | `G_PIPELINED` (default `false`) |
| `axion_wb_master_if` | Wishbone B4 master | `WB_M2S` (out), `WB_S2M` (in) | `G_PIPELINED` (default `false`) |
| `axion_obi_slave_if` | OBI 1.x subordinate | `OBI_M2S` (in), `OBI_S2M` (out) | - |
| `axion_obi_master_if` | OBI 1.x manager | `OBI_M2S` (out), `OBI_S2M` (in) | - |

Every adapter also has `i_clk`, `i_rst_n` (synchronous, active low), `REQ` and `RSP`: a slave adapter
drives `REQ` and receives `RSP`, a master adapter receives `REQ` and drives `RSP`. `C_AXION_REQ_INIT` (no
request) and `C_AXION_RSP_INIT` (not ready, nothing done) are the idle values of the two records.

The adapters are ordinary modules. Use a slave adapter to put your own logic on a bus without writing
the protocol state machine, or a master adapter to let your own logic access a bus.

## The request/response bus

```vhdl
type t_axion_req is record          -- slave adapter -> logic
    valid : std_logic;
    write : std_logic;
    addr  : std_logic_vector(31 downto 0);
    wdata : std_logic_vector(31 downto 0);
    strb  : std_logic_vector(3 downto 0);
    prot  : std_logic_vector(2 downto 0);
end record;

type t_axion_rsp is record          -- logic -> slave adapter
    ready : std_logic;
    done  : std_logic;
    err   : std_logic;
    decerr: std_logic;
    rdata : std_logic_vector(31 downto 0);
end record;
```

| Signal | Rule |
|--------|------|
| `valid`, `ready` | A request is transferred in the cycle in which both are high. |
| `write`, `addr`, `wdata`, `strb`, `prot` | Valid with `valid`. They are combinational and may change after the transfer, so register what you need in that cycle. |
| `addr` | Byte address. The two low bits may be set; a word-oriented slave ignores them. |
| `strb` | Byte lanes a write modifies. Ignored for reads. |
| `prot` | AXI/APB encoding: bit 0 privileged, bit 1 non-secure, bit 2 instruction. |
| `done` | High for one cycle, at least one cycle after the request was transferred. |
| `err`, `rdata` | Valid with `done`. |
| `decerr` | With `err`: report the error as AXI4-Lite `DECERR` instead of `SLVERR`. Leave it `'0'` otherwise. |
| One request at a time | `ready` has to be low while a request is in progress. It may be high again in the `done` cycle, so that the next request follows without an idle cycle. |

Both directions of this bus are combinational; the registers are on the bus ports of the adapters. That
is why a bridge has exactly one register stage per direction.

![Request/response bus inside a bridge](waveforms/adapter_req_rsp.svg)

The waveform shows `axion_apb_to_axi_lite` from the inside, for a write and a read. `req_valid` rises
with the APB setup phase; the request is transferred at the next rising edge because `rsp_ready` is
high. The master adapter then runs the AXI4-Lite transaction and raises `rsp_done` in the cycle the
response arrives, with `rsp_rdata` for the read. The slave adapter turns `done` into `PREADY` one cycle
later.

## A slave built with an adapter

`examples/custom_apb_slave.vhd` is four registers on APB. The whole bus protocol is the adapter
instance; the logic sees requests:

```vhdl
u_apb : entity axion_common.axion_apb_slave_if
    port map (
        i_clk   => i_clk,
        i_rst_n => i_rst_n,
        APB_M2S => APB_M2S,
        APB_S2M => APB_S2M,
        REQ     => req,
        RSP     => rsp
    );

-- Always ready: every request is answered in the next cycle
rsp.ready  <= '1';
rsp.done   <= done_r;
rsp.err    <= err_r;
rsp.decerr <= '0';
rsp.rdata  <= data_r;
```

```vhdl
done_r <= req.valid;
if req.valid = '1' then
    v_index := to_integer(unsigned(req.addr(3 downto 2)));
    if unsigned(req.addr(31 downto 4)) /= 0 then
        err_r <= '1';
    else
        err_r  <= '0';
        data_r <= regs(v_index);
        if req.write = '1' then
            for lane in 0 to 3 loop
                if req.strb(lane) = '1' then
                    regs(v_index)(8 * lane + 7 downto 8 * lane) <= req.wdata(8 * lane + 7 downto 8 * lane);
                end if;
            end loop;
        end if;
    end if;
end if;
```

Replacing `axion_apb_slave_if` with `axion_axi_lite_slave_if` or `axion_ahb_lite_slave_if` puts the same
logic on another bus; only the names of the two bus ports change. Logic that needs several cycles keeps `ready` low from the
transfer until the cycle it raises `done`.

## Using a master adapter

A master adapter is the mirror image: your logic drives `REQ` and receives `RSP`.

```vhdl
u_axi : entity axion_common.axion_axi_lite_master_if
    port map (
        i_clk   => clk,
        i_rst_n => rst_n,
        REQ     => req,                     -- from your logic
        RSP     => rsp,
        AXI_M2S => m_axi_m2s,
        AXI_S2M => m_axi_s2m
    );

-- read the word at 0x0000_1000
req.valid <= start;                         -- keep it high until the cycle rsp.ready is high
req.write <= '0';
req.addr  <= x"00001000";
-- ... rsp.done = '1': rsp.rdata is the data, rsp.err tells whether the read failed
```

Hold `valid` and the request fields until the cycle `ready` is high. The response arrives with `done`;
the master adapters do not time out, they wait for the slave.
