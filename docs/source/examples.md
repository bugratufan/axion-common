# Examples

Complete, compilable designs in `examples/`. `make examples` compiles all of them and runs
`examples/examples_tb.vhd`, which writes and reads registers through the first example with three
instances of the last one as peripherals.

| Example | Shows |
|---------|-------|
| [`examples/axi_to_apb_peripherals.vhd`](#apb-peripherals-behind-an-axi4-lite-master) | APB peripherals behind an AXI4-Lite master |
| [`examples/ahb_backbone.vhd`](#ahb-lite-backbone-with-an-apb-subsystem-and-an-axi4-lite-ip) | AHB-Lite backbone with an APB subsystem and an AXI4-Lite IP |
| [`examples/axi_interconnect.vhd`](#axi4-lite-interconnect-smart-bridge-router-and-filter) | AXI4-Lite interconnect: smart bridge, router and filter |
| [`examples/axi_register_blocks.vhd`](#register-blocks-without-an-address-map) | Register blocks without an address map |
| [`examples/custom_apb_slave.vhd`](#your-own-slave-with-a-protocol-adapter) | Your own slave with a protocol adapter |

## APB peripherals behind an AXI4-Lite master

The most common case: a CPU or a JTAG-to-AXI master on AXI4-Lite, simple peripherals on APB.

```
AXI4-Lite master ──▶ axion_axi_lite_to_apb ──▶ axion_apb_mux ──┬──▶ timer   0x4000_0000 .. 0x4000_0FFF
                                                               ├──▶ uart    0x4000_1000 .. 0x4000_1FFF
                                                               └──▶ gpio    0x4000_2000 .. 0x4000_20FF
```

- The bridge turns every AXI4-Lite transaction into one APB transfer (4 clock cycles with a peripheral
  that has no wait states).
- The mux selects the peripheral. With `G_SUBTRACT_BASE => true` each peripheral decodes from address 0.
- An address outside the three ranges, for example `0x4000_3000`, never reaches a peripheral: the mux
  answers with `PSLVERR` and the master gets `SLVERR`.
- For APB3 peripherals (no `PSTRB`) set `G_REJECT_PARTIAL_WRITES => true` on the bridge.

`examples/axi_to_apb_peripherals.vhd`:

```vhdl
library ieee;
use ieee.std_logic_1164.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axi_to_apb_peripherals is
    port (
        i_clk     : in  std_logic;
        i_rst_n   : in  std_logic;

        -- from the AXI4-Lite master (CPU, JTAG-to-AXI, ...)
        S_AXI_M2S : in  t_axi_lite_m2s;
        S_AXI_S2M : out t_axi_lite_s2m;

        -- to the APB peripherals: 0 = timer, 1 = uart, 2 = gpio
        M_APB_M2S : out t_apb_m2s_array(0 to 2);
        M_APB_S2M : in  t_apb_s2m_array(0 to 2)
    );
end entity axi_to_apb_peripherals;

architecture rtl of axi_to_apb_peripherals is

    signal apb_m2s : t_apb_m2s;
    signal apb_s2m : t_apb_s2m;

begin

    u_bridge : entity axion_common.axion_axi_lite_to_apb
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => S_AXI_M2S,
            UP_S2M  => S_AXI_S2M,
            DN_M2S  => apb_m2s,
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
            DN_ARR_M2S => M_APB_M2S,
            DN_ARR_S2M => M_APB_S2M
        );

end architecture rtl;
```

## AHB-Lite backbone with an APB subsystem and an AXI4-Lite IP

A system with all three buses: the master speaks AXI4-Lite, the backbone is AHB-Lite, and behind the
backbone are an AHB-Lite slave, an APB slave and an AXI4-Lite slave.

```
AXI4-Lite master
     │
axion_axi_lite_to_ahb_lite
     │
axion_ahb_lite_mux
     ├── 0x0000_0000 .. 0x0000_FFFF  AHB-Lite slave
     ├── 0x0001_0000 .. 0x0001_FFFF  axion_ahb_lite_to_apb       ──▶ APB slave
     └── 0x8000_0000 .. 0x8000_FFFF  axion_ahb_lite_to_axi_lite  ──▶ AXI4-Lite slave
```

- The AHB-Lite slave connects to the mux directly: the mux drives `hsel` and the bus-wide `hready` in the
  `m2s` record of every slave port.
- A transfer to the APB or the AXI4-Lite slave passes two bridges. Each bridge adds its two register
  stages; nothing passes through combinationally.
- An unmapped address gets the two-cycle AHB `ERROR` response from the mux, which the first bridge
  reports as `SLVERR`.

`examples/ahb_backbone.vhd`:

```vhdl
library ieee;
use ieee.std_logic_1164.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity ahb_backbone is
    port (
        i_clk     : in  std_logic;
        i_rst_n   : in  std_logic;

        S_AXI_M2S : in  t_axi_lite_m2s;
        S_AXI_S2M : out t_axi_lite_s2m;

        M_AHB_M2S : out t_ahb_lite_m2s;
        M_AHB_S2M : in  t_ahb_lite_s2m;

        M_APB_M2S : out t_apb_m2s;
        M_APB_S2M : in  t_apb_s2m;

        M_AXI_M2S : out t_axi_lite_m2s;
        M_AXI_S2M : in  t_axi_lite_s2m
    );
end entity ahb_backbone;

architecture rtl of ahb_backbone is

    signal ahb_m2s     : t_ahb_lite_m2s;
    signal ahb_s2m     : t_ahb_lite_s2m;
    signal ahb_arr_m2s : t_ahb_lite_m2s_array(0 to 2);
    signal ahb_arr_s2m : t_ahb_lite_s2m_array(0 to 2);

begin

    u_axi_to_ahb : entity axion_common.axion_axi_lite_to_ahb_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => S_AXI_M2S,
            UP_S2M  => S_AXI_S2M,
            DN_M2S  => ahb_m2s,
            DN_S2M  => ahb_s2m
        );

    u_ahb_mux : entity axion_common.axion_ahb_lite_mux
        generic map (
            G_BASE_ADDRS  => (0 => x"00000000", 1 => x"00010000", 2 => x"80000000"),
            G_ADDR_RANGES => (0 => x"0000FFFF", 1 => x"0000FFFF", 2 => x"0000FFFF")
        )
        port map (
            i_clk      => i_clk,
            i_rst_n    => i_rst_n,
            UP_M2S     => ahb_m2s,
            UP_S2M     => ahb_s2m,
            DN_ARR_M2S => ahb_arr_m2s,
            DN_ARR_S2M => ahb_arr_s2m
        );

    -- slave 0: an AHB-Lite slave, connected directly
    M_AHB_M2S      <= ahb_arr_m2s(0);
    ahb_arr_s2m(0) <= M_AHB_S2M;

    -- slave 1: APB
    u_ahb_to_apb : entity axion_common.axion_ahb_lite_to_apb
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => ahb_arr_m2s(1),
            UP_S2M  => ahb_arr_s2m(1),
            DN_M2S  => M_APB_M2S,
            DN_S2M  => M_APB_S2M
        );

    -- slave 2: AXI4-Lite
    u_ahb_to_axi : entity axion_common.axion_ahb_lite_to_axi_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => ahb_arr_m2s(2),
            UP_S2M  => ahb_arr_s2m(2),
            DN_M2S  => M_AXI_M2S,
            DN_S2M  => M_AXI_S2M
        );

end architecture rtl;
```

## AXI4-Lite interconnect: smart bridge, router and filter

Three AXI4-Lite slaves behind one master, each connected differently.

```
AXI4-Lite master ──▶ axion_axi_lite_smart_bridge
     ├── 0x0000_0000 .. 0x0000_0FFF  slave 0 (sees the full address)
     ├── 0x0000_1000 .. 0x0000_1FFF  axion_axi_lite_router ──▶ slave 1 (sees 0x000 .. 0xFFF)
     └── 0x0001_0000 .. 0x0001_FFFF  axion_axi_lite_filter ──▶ slave 2 (only its first 256 bytes)
```

- The smart bridge routes by address and protects the bus: a slave that does not answer within 1024
  cycles gets a `SLVERR` on its behalf.
- Slave 1 was written to decode from address 0. The router removes the base address.
- Slave 2 owns 64 KiB in the address map, but only `0x0001_0000` to `0x0001_00FF` may be accessed. The
  filter answers the rest with `SLVERR`; the slave never sees those requests.

`examples/axi_interconnect.vhd`:

```vhdl
library ieee;
use ieee.std_logic_1164.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axi_interconnect is
    port (
        i_clk     : in  std_logic;
        i_rst_n   : in  std_logic;

        S_AXI_M2S : in  t_axi_lite_m2s;
        S_AXI_S2M : out t_axi_lite_s2m;

        M_AXI_M2S : out t_axi_lite_m2s_array(0 to 2);
        M_AXI_S2M : in  t_axi_lite_s2m_array(0 to 2)
    );
end entity axi_interconnect;

architecture rtl of axi_interconnect is

    signal arr_m2s : t_axi_lite_m2s_array(0 to 2);
    signal arr_s2m : t_axi_lite_s2m_array(0 to 2);

begin

    u_bridge : entity axion_common.axion_axi_lite_smart_bridge
        generic map (
            G_BASE_ADDRS    => (0 => x"00000000", 1 => x"00001000", 2 => x"00010000"),
            G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"00000FFF", 2 => x"0000FFFF"),
            g_SLAVE_TIMEOUT => 1024
        )
        port map (
            i_clk         => i_clk,
            i_rst_n       => i_rst_n,
            M_AXI_M2S     => S_AXI_M2S,
            M_AXI_S2M     => S_AXI_S2M,
            S_AXI_ARR_M2S => arr_m2s,
            S_AXI_ARR_S2M => arr_s2m
        );

    -- slave 0: connected directly
    M_AXI_M2S(0) <= arr_m2s(0);
    arr_s2m(0)   <= M_AXI_S2M(0);

    -- slave 1: the base address is removed
    u_router : entity axion_common.axion_axi_lite_router
        generic map (
            G_BASE_ADDR  => x"00001000",
            G_ADDR_RANGE => x"00000FFF"
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => arr_m2s(1),
            UP_S2M  => arr_s2m(1),
            DN_M2S  => M_AXI_M2S(1),
            DN_S2M  => M_AXI_S2M(1)
        );

    -- slave 2: only the first 256 bytes may be accessed
    u_filter : entity axion_common.axion_axi_lite_filter
        generic map (
            G_ADDR_BEGIN => x"00010000",
            G_ADDR_END   => x"000100FF"
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => arr_m2s(2),
            UP_S2M  => arr_s2m(2),
            DN_M2S  => M_AXI_M2S(2),
            DN_S2M  => M_AXI_S2M(2)
        );

end architecture rtl;
```

## Register blocks without an address map

Several register blocks generated by Axion-HDL on one AXI4-Lite port. Each block already knows its own
addresses and answers `SLVERR` to all others, so the interconnect does not need an address map at all:

```
AXI4-Lite master ──▶ axion_axi_lite_bridge ──┬──▶ register block A
                                             ├──▶ register block B
                                             └──▶ register block C
```

- Every request goes to all blocks; the one that owns the address answers `OKAY` and the bridge returns
  that response.
- Adding a block means changing `G_NUM_SLAVES`. The addresses live in one place, the register
  definitions.
- A request for an address no block owns gets `SLVERR` once all blocks have answered.
- The price: a write reaches every block, so every block has to ignore foreign addresses. Blocks that
  do not check their address need `axion_axi_lite_smart_bridge` instead.

`examples/axi_register_blocks.vhd`:

```vhdl
library ieee;
use ieee.std_logic_1164.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axi_register_blocks is
    port (
        i_clk     : in  std_logic;
        i_rst_n   : in  std_logic;

        S_AXI_M2S : in  t_axi_lite_m2s;
        S_AXI_S2M : out t_axi_lite_s2m;

        -- to the register blocks
        M_AXI_M2S : out t_axi_lite_m2s_array(0 to 2);
        M_AXI_S2M : in  t_axi_lite_s2m_array(0 to 2)
    );
end entity axi_register_blocks;

architecture rtl of axi_register_blocks is
begin

    u_bridge : entity axion_common.axion_axi_lite_bridge
        generic map (
            G_NUM_SLAVES    => 3,
            G_TIMEOUT_WIDTH => 8
        )
        port map (
            i_clk         => i_clk,
            i_rst_n       => i_rst_n,
            M_AXI_M2S     => S_AXI_M2S,
            M_AXI_S2M     => S_AXI_S2M,
            S_AXI_ARR_M2S => M_AXI_M2S,
            S_AXI_ARR_S2M => M_AXI_S2M
        );

end architecture rtl;
```

## Your own slave with a protocol adapter

Four registers on APB, written with `axion_apb_slave_if` instead of an APB state machine. The adapter
turns the bus protocol into requests ([Protocol Adapters](adapters.md)): the logic sees `req.valid` with
address, data and byte lanes, and answers with `rsp.done`.

- The logic is always ready and answers every request in the next cycle.
- An address above `0xF` (anything outside the four words) is answered with an error, which the adapter
  puts on `PSLVERR`.
- Swap the adapter for `axion_axi_lite_slave_if` or `axion_ahb_lite_slave_if` and the same logic is an
  AXI4-Lite or AHB-Lite slave.

`examples/custom_apb_slave.vhd`:

```vhdl
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity custom_apb_slave is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        APB_M2S : in  t_apb_m2s;
        APB_S2M : out t_apb_s2m
    );
end entity custom_apb_slave;

architecture rtl of custom_apb_slave is

    type t_regs is array (0 to 3) of std_logic_vector(31 downto 0);

    signal req    : t_axion_req;
    signal rsp    : t_axion_rsp;
    signal regs   : t_regs;
    signal done_r : std_logic;
    signal err_r  : std_logic;
    signal data_r : std_logic_vector(31 downto 0);

begin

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

    p_regs : process(i_clk)
        variable v_index : integer range 0 to 3;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                regs   <= (others => (others => '0'));
                done_r <= '0';
                err_r  <= '0';
                data_r <= (others => '0');
            else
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
            end if;
        end if;
    end process p_regs;

end architecture rtl;
```
