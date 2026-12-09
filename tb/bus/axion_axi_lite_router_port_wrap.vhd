--------------------------------------------------------------------------------
-- axion_axi_lite_router cocotb wrapper (downstream port exposed)
--
-- Exposes both record ports of axion_axi_lite_router as flat signals (up_*, dn_*).
-- Window: 0x0004_0000 .. 0x0004_FFFF, or 0xFFFF_0000 .. 0xFFFF_FFFF with G_TOP
-- (the last addresses of the address space).
--
-- GENERATED FILE - do not edit. Source: tb/bus/gen_wrappers.py
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axion_axi_lite_router_port_wrap is
    generic (
        G_TOP : boolean := false
    );
    port (
        i_clk      : in  std_logic;
        i_rst_n    : in  std_logic;
        up_awaddr  : in  std_logic_vector(31 downto 0);
        up_awvalid : in  std_logic;
        up_awprot  : in  std_logic_vector(2 downto 0);
        up_wdata   : in  std_logic_vector(31 downto 0);
        up_wstrb   : in  std_logic_vector(3 downto 0);
        up_wvalid  : in  std_logic;
        up_bready  : in  std_logic;
        up_araddr  : in  std_logic_vector(31 downto 0);
        up_arvalid : in  std_logic;
        up_arprot  : in  std_logic_vector(2 downto 0);
        up_rready  : in  std_logic;
        up_awready : out std_logic;
        up_wready  : out std_logic;
        up_bresp   : out std_logic_vector(1 downto 0);
        up_bvalid  : out std_logic;
        up_arready : out std_logic;
        up_rdata   : out std_logic_vector(31 downto 0);
        up_rresp   : out std_logic_vector(1 downto 0);
        up_rvalid  : out std_logic;
        dn_awaddr  : out std_logic_vector(31 downto 0);
        dn_awvalid : out std_logic;
        dn_awprot  : out std_logic_vector(2 downto 0);
        dn_wdata   : out std_logic_vector(31 downto 0);
        dn_wstrb   : out std_logic_vector(3 downto 0);
        dn_wvalid  : out std_logic;
        dn_bready  : out std_logic;
        dn_araddr  : out std_logic_vector(31 downto 0);
        dn_arvalid : out std_logic;
        dn_arprot  : out std_logic_vector(2 downto 0);
        dn_rready  : out std_logic;
        dn_awready : in  std_logic;
        dn_wready  : in  std_logic;
        dn_bresp   : in  std_logic_vector(1 downto 0);
        dn_bvalid  : in  std_logic;
        dn_arready : in  std_logic;
        dn_rdata   : in  std_logic_vector(31 downto 0);
        dn_rresp   : in  std_logic_vector(1 downto 0);
        dn_rvalid  : in  std_logic
    );
end entity axion_axi_lite_router_port_wrap;

architecture rtl of axion_axi_lite_router_port_wrap is

    function f_begin return std_logic_vector is
    begin
        if G_TOP then
            return x"FFFF0000";
        end if;
        return x"00040000";
    end function;

    function f_end return std_logic_vector is
    begin
        if G_TOP then
            return x"FFFFFFFF";
        end if;
        return x"0004FFFF";
    end function;

    signal up_m2s : t_axi_lite_m2s;
    signal up_s2m : t_axi_lite_s2m;
    signal dn_m2s : t_axi_lite_m2s;
    signal dn_s2m : t_axi_lite_s2m;

begin

    up_m2s.awaddr <= up_awaddr;
    up_m2s.awvalid <= up_awvalid;
    up_m2s.awprot <= up_awprot;
    up_m2s.wdata <= up_wdata;
    up_m2s.wstrb <= up_wstrb;
    up_m2s.wvalid <= up_wvalid;
    up_m2s.bready <= up_bready;
    up_m2s.araddr <= up_araddr;
    up_m2s.arvalid <= up_arvalid;
    up_m2s.arprot <= up_arprot;
    up_m2s.rready <= up_rready;
    up_awready <= up_s2m.awready;
    up_wready <= up_s2m.wready;
    up_bresp <= up_s2m.bresp;
    up_bvalid <= up_s2m.bvalid;
    up_arready <= up_s2m.arready;
    up_rdata <= up_s2m.rdata;
    up_rresp <= up_s2m.rresp;
    up_rvalid <= up_s2m.rvalid;

    dn_awaddr <= dn_m2s.awaddr;
    dn_awvalid <= dn_m2s.awvalid;
    dn_awprot <= dn_m2s.awprot;
    dn_wdata <= dn_m2s.wdata;
    dn_wstrb <= dn_m2s.wstrb;
    dn_wvalid <= dn_m2s.wvalid;
    dn_bready <= dn_m2s.bready;
    dn_araddr <= dn_m2s.araddr;
    dn_arvalid <= dn_m2s.arvalid;
    dn_arprot <= dn_m2s.arprot;
    dn_rready <= dn_m2s.rready;
    dn_s2m.awready <= dn_awready;
    dn_s2m.wready <= dn_wready;
    dn_s2m.bresp <= dn_bresp;
    dn_s2m.bvalid <= dn_bvalid;
    dn_s2m.arready <= dn_arready;
    dn_s2m.rdata <= dn_rdata;
    dn_s2m.rresp <= dn_rresp;
    dn_s2m.rvalid <= dn_rvalid;

    u_dut : entity axion_common.axion_axi_lite_router
        generic map (
            G_BASE_ADDR  => f_begin,
            G_ADDR_RANGE => x"0000FFFF"
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => up_m2s,
            UP_S2M  => up_s2m,
            DN_M2S  => dn_m2s,
            DN_S2M  => dn_s2m
        );

end architecture rtl;
