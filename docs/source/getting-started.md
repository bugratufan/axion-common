# Getting Started

Axion-Common is a VHDL library of bus building blocks for AXI4-Lite, APB, AHB-Lite, Avalon-MM,
Wishbone B4 and OBI 1.x: record types for these buses, bridges between them, address decoders for APB
and AHB-Lite and a few AXI4-Lite interconnect modules. It is the companion of
[Axion-HDL](https://github.com/bugratufan/axion-hdl), which generates register blocks for the same
buses, but it does not depend on it.

Every bus is 32-bit address / 32-bit data. Reset is synchronous and active low (`i_rst_n`).

## What is in the library

| You have | You need | Use |
|----------|----------|-----|
| An AXI4-Lite master | APB slaves | [`axion_axi_lite_to_apb`](bus-bridges.md), then [`axion_apb_mux`](muxes.md) |
| An AXI4-Lite master | AHB-Lite slaves | [`axion_axi_lite_to_ahb_lite`](bus-bridges.md), then [`axion_ahb_lite_mux`](muxes.md) |
| An APB master | an AXI4-Lite or AHB-Lite slave | [`axion_apb_to_axi_lite`, `axion_apb_to_ahb_lite`](bus-bridges.md) |
| An AHB-Lite master | an APB or AXI4-Lite slave | [`axion_ahb_lite_to_apb`, `axion_ahb_lite_to_axi_lite`](bus-bridges.md) |
| An AXI4-Lite master | Avalon-MM, Wishbone or OBI slaves | [`axion_axi_lite_to_avalon`, `axion_axi_lite_to_wishbone`, `axion_axi_lite_to_obi`](bus-bridges.md) |
| An Avalon-MM, Wishbone or OBI master (e.g. a RISC-V core) | AXI4-Lite slaves | [`axion_avalon_to_axi_lite`, `axion_wishbone_to_axi_lite`, `axion_obi_to_axi_lite`](bus-bridges.md) |
| One APB or AHB-Lite master | several slaves, selected by address | [`axion_apb_mux`, `axion_ahb_lite_mux`](muxes.md) |
| One AXI4-Lite master | several slaves, selected by address | [`axion_axi_lite_smart_bridge`](axi-lite-interconnect.md) |
| One AXI4-Lite master | several register blocks, no address map in the interconnect | [`axion_axi_lite_bridge`](axi-lite-interconnect.md) |
| An AXI4-Lite slave | to be reachable only in an address window | [`axion_axi_lite_filter`](axi-lite-interconnect.md) |
| An AXI4-Lite slave that decodes from address 0 | to sit at a base address | [`axion_axi_lite_router`](axi-lite-interconnect.md) |
| Your own logic | on any of the six buses | [the protocol adapters](adapters.md) |

## Adding the library to a project

```bash
git submodule add https://github.com/bugratufan/axion-common.git axion-common
```

Compile the files of `src/` into a library named `axion_common`. The order matters:

1. `axion_common_pkg.vhd` (types and functions)
2. the adapters: `axion_*_slave_if.vhd`, `axion_*_master_if.vhd`
3. everything else

The `SRCS` list of the `Makefile` is in compile order. With GHDL:

```bash
make analyze          # compiles src/ into build/work as library axion_common
```

## The bus records

A bus is two records: `m2s` carries what the master drives, `s2m` what the slave drives. A module port
is therefore two signals per bus, whatever the protocol:

```vhdl
library axion_common;
use axion_common.axion_common_pkg.all;

signal axi_m2s : t_axi_lite_m2s;     -- awaddr, awvalid, awprot, wdata, wstrb, wvalid, bready,
signal axi_s2m : t_axi_lite_s2m;     -- araddr, arvalid, arprot, rready / awready, wready, bresp, ...

signal apb_m2s : t_apb_m2s;          -- paddr, psel, penable, pwrite, pwdata, pstrb, pprot
signal apb_s2m : t_apb_s2m;          -- prdata, pready, pslverr

signal ahb_m2s : t_ahb_lite_m2s;     -- hsel, haddr, htrans, hwrite, hsize, hburst, hprot,
signal ahb_s2m : t_ahb_lite_s2m;     -- hmastlock, hwdata, hready / hrdata, hreadyout, hresp

signal avs_m2s : t_avalon_m2s;       -- address, read, write, writedata, byteenable
signal avs_s2m : t_avalon_s2m;       -- readdata, waitrequest, response

signal wb_m2s  : t_wb_m2s;           -- cyc, stb, we, adr, wdat, sel
signal wb_s2m  : t_wb_s2m;           -- rdat, ack, err, stall

signal obi_m2s : t_obi_m2s;          -- req, addr, we, be, wdata
signal obi_s2m : t_obi_s2m;          -- gnt, rvalid, rdata, err
```

| Item | Purpose |
|------|---------|
| `t_<bus>_m2s`, `t_<bus>_s2m` | The two records of a bus (`axi_lite`, `apb`, `ahb_lite`, `avalon`, `wb`, `obi`) |
| `t_<bus>_m2s_array`, `t_<bus>_s2m_array` | Unconstrained arrays of them, for modules with several ports |
| `C_<BUS>_M2S_INIT`, `C_<BUS>_S2M_INIT` | An idle master / an idle slave; use them for unused ports |
| `t_addr_array` | Array of 32-bit addresses, for the address map generics |
| `C_AXI_RESP_*`, `C_AHB_HTRANS_*`, `C_AHB_HSIZE_*`, `C_AHB_HBURST_*`, `C_AHB_HRESP_*`, `C_AVALON_RESP_*` | Protocol encodings |
| `f_axi_resp_is_ok`, `f_axi_resp_is_error` | Classify an AXI response code |
| `f_ahb_size_to_strb`, `f_prot_to_hprot`, `f_hprot_to_prot` | Conversions used by the bridges |
| `f_addr_in_range(addr, base, size_m1)` | `base <= addr <= base + size_m1`, safe at the top of the address space |

The AHB-Lite `m2s` record is the bus *as a slave sees it*: `hsel` is the decoded select and `hready`
the bus-wide HREADY. A master port of this library (a bridge or a mux) drives both, so a slave connects
with nothing in between.

An AHB-Lite **master** of your own that has no `HSEL` output and expects `HREADY` as an input connects
to an upstream port of the library (`axion_ahb_lite_mux`, `axion_ahb_lite_to_apb`,
`axion_ahb_lite_to_axi_lite`) like this:

```vhdl
ahb_m2s.hsel   <= '1';                  -- the only slave on this bus segment is always selected
ahb_m2s.hready <= ahb_s2m.hreadyout;    -- its HREADYOUT is the HREADY of the bus
my_master_hready <= ahb_s2m.hreadyout;
```

Without `hsel` the port ignores every transfer (`C_AHB_LITE_M2S_INIT` has `hsel => '0'`).

`src/axion_common_pkg.sv` has the same record types, constants and functions for SystemVerilog (all
but `t_addr_array`). The modules themselves exist in VHDL only.

## A first design

An AXI4-Lite master that reaches three APB peripherals needs two instances, a bridge and a mux:

```vhdl
u_bridge : entity axion_common.axion_axi_lite_to_apb
    port map (
        i_clk   => i_clk,
        i_rst_n => i_rst_n,
        UP_M2S  => S_AXI_M2S,          -- upstream: the master connects here
        UP_S2M  => S_AXI_S2M,
        DN_M2S  => apb_m2s,            -- downstream: the slave side
        DN_S2M  => apb_s2m
    );

u_mux : entity axion_common.axion_apb_mux
    generic map (
        G_BASE_ADDRS    => (0 => x"40000000", 1 => x"40001000", 2 => x"40002000"),
        G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"00000FFF", 2 => x"000000FF"),
        G_SUBTRACT_BASE => true
    )
    port map (
        UP_M2S     => apb_m2s,
        UP_S2M     => apb_s2m,
        DN_ARR_M2S => M_APB_M2S,       -- t_apb_m2s_array(0 to 2)
        DN_ARR_S2M => M_APB_S2M
    );
```

This is `examples/axi_to_apb_peripherals.vhd`; [Examples](examples.md) has the whole file and four more.
Every port named `UP_*` or `M_AXI_*` faces the master, every port named `DN_*` or `S_AXI_ARR_*` faces
the slaves.

## Reading the waveforms in this documentation

The waveforms are not drawings. `scripts/gen_waveforms.py` simulates short scenes
(`tb/bus/doc_waveforms.py`) with GHDL and draws the VCD dump of the module ports, so they show what the
RTL in `src/` does. `make waveforms` regenerates them.

![axion_axi_lite_to_apb: write](waveforms/axi_to_apb_write.svg)

- The numbers at the top count clock cycles; the vertical lines are rising clock edges.
- The test bench drives its signals on the **falling** edge, so its changes are in the middle of a
  cycle (`up_awvalid` above). The module under test changes its outputs just after the **rising** edge
  (`dn_psel`).
- A bus is hatched while it carries no information: an address while its `VALID` is low, `PRDATA`
  outside the last cycle of a transfer. Values are hexadecimal, except response codes, `HTRANS` and `HSIZE`
  (names) and byte strobes (binary).
- A slave model answers one nanosecond after the falling edge, like a slave with combinational outputs.

In the waveform above the master offers address and data in cycle 0. The bridge takes them at the next
rising edge and starts the APB setup phase (cycle 1), the access phase follows (cycle 2), and `BVALID`
is on the bus in cycle 3: four rising edges from the request to the response.
