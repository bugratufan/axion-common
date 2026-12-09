--------------------------------------------------------------------------------
-- Axion Common Library
-- 
-- Shared VHDL modules and utilities for Axion FPGA projects.
-- 
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;

library work;
use work.axion_common_pkg.all;

package axion_common is
    -- Intentionally empty. The types, constants and functions of the library
    -- are in axion_common_pkg; the modules are instantiated as entities
    -- (entity axion_common.<name>), so there are no component declarations.
end package axion_common;
