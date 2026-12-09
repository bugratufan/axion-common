# Axion Common - Functional Requirements

This document defines the functional requirements for the Axion Common VHDL library components.

Sections 1 and 2 describe the AXI4-Lite protocol rules and the AXI4-Lite broadcast bridge
in full prose; their tests are listed in the traceability matrix. Sections 3 to 12
(APB / AHB-Lite bus bridges, muxes, the smart bridge, filter and router, and the VHDL
and SystemVerilog packages) are tables: one requirement per row together with the tests that
verify it.

## Document Information

| Field | Value |
|-------|-------|
| Version | 1.4 |
| Date | 2026-12-08 |
| Author | Bugra Tufan |
| Status | Active |

---

## 1. AXI4-Lite Protocol Requirements

These requirements define the AXI4-Lite protocol rules on the ports of `axion_axi_lite_bridge`: its master port (`M_AXI`, where the bridge is the slave) and its slave ports (`S_AXI_ARR`, where the bridge is the master). The same rules are checked by the protocol monitors on every AXI4-Lite port of every other module of the library.

### AXI-LITE-001: Write Address Channel Handshake

**Description:** The write address channel of every port of the bridge shall follow the AXI4-Lite handshake rules.

**Acceptance Criteria:**
- A transfer occurs in the clock cycle in which AWVALID and AWREADY are both high
- Master port: an address is accepted whether AWVALID comes before, with or after WVALID, with any gap between them
- Slave ports: once the bridge has raised AWVALID it shall keep it high, with AWADDR and AWPROT unchanged, until AWREADY
- Slave ports: AWREADY may come before, with or any number of cycles after AWVALID

**Test Method:** Protocol monitors on every port check stability in every cycle of every test; the address and data delays of master and slaves are varied.

---

### AXI-LITE-002: Write Data Channel Handshake

**Description:** The write data channel of every port of the bridge shall follow the AXI4-Lite handshake rules.

**Acceptance Criteria:**
- A transfer occurs in the clock cycle in which WVALID and WREADY are both high
- Master port: data is accepted whether WVALID comes before, with or after AWVALID
- Slave ports: once the bridge has raised WVALID it shall keep it high, with WDATA and WSTRB unchanged, until WREADY
- Slave ports: WREADY may come before, with or any number of cycles after WVALID

**Test Method:** Protocol monitors on every port; the address and data delays of master and slaves are varied.

---

### AXI-LITE-003: Write Response Channel Handshake

**Description:** The write response channel of every port of the bridge shall follow the AXI4-Lite handshake rules.

**Acceptance Criteria:**
- Master port: once the bridge has raised BVALID it shall keep it high, with BRESP unchanged, until BREADY
- Master port: BVALID shall not be raised before both the address and the data of the write have been accepted
- Master port: BREADY may be high before BVALID or come any number of cycles later
- Slave ports: a response is taken in the cycle in which BVALID and BREADY are both high

**Test Method:** Protocol monitors on every port; the response delay of the master is varied.

---

### AXI-LITE-004: Read Address Channel Handshake

**Description:** The read address channel of every port of the bridge shall follow the AXI4-Lite handshake rules.

**Acceptance Criteria:**
- A transfer occurs in the clock cycle in which ARVALID and ARREADY are both high
- Slave ports: once the bridge has raised ARVALID it shall keep it high, with ARADDR and ARPROT unchanged, until ARREADY
- Slave ports: ARREADY may come before, with or any number of cycles after ARVALID

**Test Method:** Protocol monitors on every port; the address delays of master and slaves are varied.

---

### AXI-LITE-005: Read Data Channel Handshake

**Description:** The read data channel of every port of the bridge shall follow the AXI4-Lite handshake rules.

**Acceptance Criteria:**
- Master port: once the bridge has raised RVALID it shall keep it high, with RDATA and RRESP unchanged, until RREADY
- Master port: RVALID shall not be raised before the read address has been accepted
- Master port: RREADY may be high before RVALID or come any number of cycles later
- Slave ports: a response is taken in the cycle in which RVALID and RREADY are both high

**Test Method:** Protocol monitors on every port; the response delay of the master is varied.

---

### AXI-LITE-006: OKAY Response Code

**Description:** A request that a slave accepts shall be answered with OKAY (2'b00).

**Acceptance Criteria:**
- BRESP = 2'b00 for a write one slave answers OKAY; the write has its effect on that slave only
- RRESP = 2'b00 for a read one slave answers OKAY, with the read data of that slave
- A slave response of EXOKAY (2'b01) counts as OKAY and is returned as OKAY

**Test Method:** Write and read every slave through the bridge and compare responses and slave memories.

---

### AXI-LITE-007: SLVERR Response Code

**Description:** A request that no slave answers OKAY shall be answered with SLVERR (2'b10).

**Acceptance Criteria:**
- BRESP = 2'b10 / RRESP = 2'b10 when every slave answers with an error
- The bridge returns SLVERR whether the slaves answer SLVERR or DECERR
- RDATA of a failed read is zero
- An error has no effect on the transactions that follow it

**Test Method:** Access addresses no slave accepts, with slaves that answer SLVERR and with slaves that answer DECERR.

---

### AXI-LITE-008: Reset Behavior

**Description:** During and after reset all outputs shall be in a defined, idle state.

**Acceptance Criteria:**
- Reset is synchronous and active low (i_rst_n sampled on the rising clock edge)
- Master port: BVALID and RVALID low; AWREADY, WREADY and ARREADY high (the bridge is ready for a request); BRESP and RRESP OKAY, RDATA zero
- Slave ports: AWVALID, WVALID, ARVALID, BREADY and RREADY low
- No request and no response appears until the master presents a request

**Test Method:** Apply reset and check every output during reset and for 20 cycles after it.

---

## 2. AXI-Lite Bridge Requirements

These requirements define the specific behavior of the `axion_axi_lite_bridge` component, the broadcast bridge.

### AXION-COMMON-001: Request Broadcast

**Description:** The bridge shall forward every request to all slave ports simultaneously.

**Acceptance Criteria:**
- A write (address, data, strobes, protection bits) shall be put on all G_NUM_SLAVES ports
- A read (address, protection bits) shall be put on all G_NUM_SLAVES ports
- All slaves shall get the request in the same clock cycle
- The request shall be identical on all slave ports

**Test Method:** Sample all slave ports in the first cycle any of them carries the request.

---

### AXION-COMMON-002: First OKAY Response Selection

**Description:** The bridge shall return the first OKAY response to the master.

**Acceptance Criteria:**
- When several slaves respond, the first OKAY response shall be selected
- The read data of the slave that answered OKAY shall be returned
- The response shall not wait for the error responses of the other slaves
- The response shall be on the master port in the clock cycle after the slave responded

**Test Method:** Vary which slave answers OKAY and whether it answers before, with or after the error responses; check the latency exactly.

---

### AXION-COMMON-003: All Error Response Handling

**Description:** When no slave answers OKAY, the bridge shall return SLVERR.

**Acceptance Criteria:**
- If every slave answers with an error (SLVERR or DECERR), the bridge shall return SLVERR
- The response shall be on the master port in the clock cycle after the last slave responded, not earlier
- If a slave stays silent, the SLVERR is returned when the timeout expires (AXION-COMMON-004)

**Test Method:** Let every slave answer with an error, vary which one is slowest and check the latency exactly.

---

### AXION-COMMON-004: Timeout Mechanism

**Description:** The bridge shall time out if no slave answers OKAY within the configured time.

**Acceptance Criteria:**
- The timeout period shall be 2^G_TIMEOUT_WIDTH clock cycles, counted from the cycle the request is on the slave ports
- If no slave has answered OKAY within the timeout, SLVERR shall be returned
- The timeout shall apply whichever channel the slaves are silent on (AW, W, B, AR, R)
- The timeout shall be configurable with the G_TIMEOUT_WIDTH generic

**Test Method:** Keep all slaves silent on each channel in turn and measure the time to the SLVERR.

---

### AXION-COMMON-005: Generic Slave Count

**Description:** The bridge shall support a configurable number of slave ports.

**Acceptance Criteria:**
- The G_NUM_SLAVES generic shall define the number of slave ports
- The bridge shall function correctly with G_NUM_SLAVES = 1
- The bridge shall function correctly with G_NUM_SLAVES > 1
- Every slave port shall be functional on its own

**Test Method:** The whole suite runs with 1, 2 and 3 slave ports.

---

### AXION-COMMON-006: Write Transaction Sequence

**Description:** A write shall pass through its phases in order.

**Acceptance Criteria:**
- A write shall start on the slave ports only when the master has given both address and data, in either order
- BVALID shall be returned only after a slave has responded, or the timeout has expired
- The next transaction shall not start on the slave ports until the current one is complete on every port, or the remaining slaves have been given up (AXION-COMMON-015)

**Test Method:** Observe master and slave ports cycle by cycle for writes with every order of address and data.

---

### AXION-COMMON-007: Read Transaction Sequence

**Description:** A read shall pass through its phases in order.

**Acceptance Criteria:**
- A read shall start on the slave ports only when the master has given the address
- RVALID shall be returned only after a slave has responded, or the timeout has expired, with the data of that slave
- A request the master presents while another transaction is in progress shall be held (one per channel; the READY of that channel is low meanwhile) and shall start on the slave ports only after that transaction is complete on every port

**Test Method:** Observe master and slave ports cycle by cycle for reads with several slave delays.

---

### AXION-COMMON-008: Back-to-Back Transactions

**Description:** The bridge shall support consecutive transactions without gaps.

**Acceptance Criteria:**
- A new transaction can begin immediately after the previous one completes
- No idle time is required between transactions; reads and writes can be interleaved
- No transaction shall be lost, repeated or reordered

**Test Method:** Run long back-to-back and interleaved sequences against the scoreboard, and measure the period of saturated traffic.

---

### AXION-COMMON-009: Partial Slave Response

**Description:** The bridge shall handle slaves that do not respond.

**Acceptance Criteria:**
- If at least one slave returns OKAY, the bridge shall return OKAY at once, whether or not the others respond
- If the responding slaves all return an error and another slave stays silent, SLVERR shall be returned when the timeout expires, not earlier: the silent slave could still answer OKAY
- The order of the responses shall not affect the result

**Test Method:** Make each slave silent in turn, with the address owned by another slave and by the silent one; check the latency exactly.

---

### AXION-COMMON-010: Address Transparency

**Description:** The bridge shall pass addresses to all slaves unchanged.

**Acceptance Criteria:**
- All 32 address bits shall be forwarded, for reads and writes; the address is not aligned
- AWPROT and ARPROT shall be forwarded unchanged

**Test Method:** Walk a one and a zero through all address bits and compare the address every slave sees.

---

### AXION-COMMON-011: Data Integrity

**Description:** The bridge shall transport data unchanged.

**Acceptance Criteria:**
- Write data (WDATA) and write strobes (WSTRB) shall reach every slave unchanged
- Read data (RDATA) of the answering slave shall reach the master unchanged

**Test Method:** Every strobe pattern and a walking one and zero through all data bits, on every slave.

---

### AXION-COMMON-012: Reset Recovery

**Description:** Reset shall return the bridge to idle from any point of a transaction.

**Acceptance Criteria:**
- During reset all slave-port VALID, BREADY and RREADY outputs and the master-port BVALID and RVALID shall be low
- A transaction that was in progress is abandoned: no response for it appears after reset
- Slaves that had been given up are in service again after reset
- The bridge operates normally after reset

**Test Method:** Assert reset at every cycle of a write and of a read with slow slaves, then run new transactions.

---

### AXION-COMMON-013: Exactly-Once Delivery

**Description:** Every slave shall see each request exactly once.

**Acceptance Criteria:**
- AWVALID, WVALID and ARVALID of a slave port shall be deasserted in the cycle after that slave accepted them
- This shall hold for any difference between the slaves in accepting address and data
- The number of AW, W and AR handshakes on every slave port shall equal the number of transactions

**Test Method:** Use slaves with very different accept delays on every channel and count the handshakes on every port.

---

### AXION-COMMON-014: Drain of Late Responses

**Description:** After an early OKAY the bridge shall wait for the slaves that have not responded yet.

**Acceptance Criteria:**
- The request shall stay on the port of every slave that has not responded
- The next transaction shall start only after every remaining slave has responded
- Late responses shall be taken from the slaves and discarded; the master shall see exactly one response per request

**Test Method:** Let one slave respond late with an error after another answered OKAY and observe when the next transaction starts.

---

### AXION-COMMON-015: Giving Up Silent Slaves

**Description:** A slave that stays silent shall not block the bridge forever.

**Acceptance Criteria:**
- Slaves that are still silent one timeout period after the master was answered shall be given up
- The requests of those slaves shall be withdrawn: AWVALID, WVALID and ARVALID of their ports go low
- The next transaction shall start one clock cycle after that, so that a withdrawn request and the next request are separated by an idle cycle

**Test Method:** Keep a slave silent on each request channel in turn, measure how long its request stays on the port, and queue a request of the same and of the other direction behind it.

---

### AXION-COMMON-016: Timeout Boundary

**Description:** The timeout shall be exact.

**Acceptance Criteria:**
- An OKAY response in the last cycle of the timeout period shall be accepted
- One cycle later the master shall have SLVERR
- Every timeout shall take the same number of clock cycles

**Test Method:** Sweep the response delay of the slaves across the timeout and record response and latency.

---

### AXION-COMMON-017: Latency and Throughput

**Description:** The bridge shall have one register stage in each direction.

**Acceptance Criteria:**
- With slaves that answer at once a transaction shall take 4 clock cycles as the master sees it
- Back-to-back transactions of one direction shall follow each other every 3 clock cycles
- No output of the bridge shall depend combinationally on an input

**Test Method:** Measure the cycles of single and of saturated back-to-back transactions; disturb every input late in the cycle and check that no output follows.

---

### AXION-COMMON-018: Several OKAY Responses

**Description:** When several slaves answer OKAY the result shall be defined.

**Acceptance Criteria:**
- The read data of the slave that answers first shall be returned
- If several slaves answer OKAY in the same cycle, the slave with the lowest index shall be selected
- A write that several slaves accept shall be executed by all of them

**Test Method:** Let several slaves own an address, vary which of them is fastest and compare the read data.

---

### AXION-COMMON-019: Simultaneous Read and Write

**Description:** Reads and writes that wait together shall all be executed, in turns.

**Acceptance Criteria:**
- A read and a write presented in the same cycle shall both be executed, one after the other
- Every slave shall see exactly one write and one read
- When reads and writes wait together they shall be executed alternately, so that neither direction can starve the other

**Test Method:** Present a read and a write in the same cycle; saturate both directions and check the order on the slave ports.

---

### AXION-COMMON-020: Timeout per Transaction

**Description:** The timeout shall count from the start of each transaction.

**Acceptance Criteria:**
- Consecutive transactions that each use most of the timeout shall all succeed
- The drain shall have a full timeout period of its own, counted from the cycle the master was answered: a response that arrives within it is taken

**Test Method:** Run back-to-back transactions with response delays just below the timeout, and with late responses just below the end of the drain.

---

### AXION-COMMON-021: Slave Wait States

**Description:** Slave delays shorter than the timeout shall be tolerated on every channel.

**Acceptance Criteria:**
- AWREADY, WREADY and ARREADY may come any number of cycles after VALID, address before data or data before address
- BVALID and RVALID may come any number of cycles after the request
- This shall hold for OKAY and for error responses (SLVERR and DECERR)

**Test Method:** Sweep fixed delays on every channel for OKAY and error responses.

---

### AXION-COMMON-022: Randomised Traffic

**Description:** Any sequence of transactions shall be executed as the requirements above describe.

**Acceptance Criteria:**
- Under randomised addresses, data, strobes, protection bits, master and slave delays and error codes every slave shall see every request once, unmodified and in order
- Every slave memory shall equal its reference model
- No AXI4-Lite protocol rule shall be violated on any port

**Test Method:** Run 1500 random transactions against the scoreboard and the protocol monitors.

---

### AXION-COMMON-023: Functional Coverage (verification closure)

**Description:** The verification of the bridge shall reach every situation named in the coverage plan.

**Acceptance Criteria:**
- Bins: number of slaves that own the address, byte-lane patterns, order of OKAY and error responses, silent slaves, timeout channel, drain outcome, given-up slaves left out and back in service, wait states and response types of every slave port
- The suite shall fail if a bin was never hit, with one, two and three slave ports

**Test Method:** The last test of the suite checks the bins.

---

### AXION-COMMON-024: Response Owed by a Given-Up Slave

**Description:** A late response of a given-up slave shall never be attributed to a later transaction.

**Acceptance Criteria:**
- A slave that was given up after it had accepted the address or the data of a request still owes a response; the bridge shall keep BREADY (RREADY) of its port high and discard that response when it arrives
- Until then the slave shall get no further request of that direction; the bridge treats it as absent, so the other slaves are served at their normal latency and an address only that slave owns is answered with SLVERR
- Requests of the other direction shall still reach the slave
- After its response has arrived the slave shall take part in requests again
- A slave that had accepted nothing owes nothing and gets the next request; reset puts every slave back in service

**Test Method:** Give a slave up on every channel, check that it is left out and that other slaves and the other direction work, then let the late response arrive and check that it is discarded and the slave is back.

---

## 3. Bus Bridge Requirements

Common requirements of the twelve bus bridges (`axion_axi_lite_to_apb`, `axion_axi_lite_to_ahb_lite`, `axion_apb_to_axi_lite`, `axion_apb_to_ahb_lite`, `axion_ahb_lite_to_apb`, `axion_ahb_lite_to_axi_lite`, `axion_axi_lite_to_avalon`, `axion_avalon_to_axi_lite`, `axion_axi_lite_to_wishbone`, `axion_wishbone_to_axi_lite`, `axion_axi_lite_to_obi`, `axion_obi_to_axi_lite`). Every requirement is verified on every bridge, again on the APB3 configuration of the four bridges that have one, and on the Wishbone B4 pipelined configuration (`G_PIPELINED = true`) of the two Wishbone bridges (`tb/bus/tb_axion_bus_bridge_cocotb.py`).

| ID | Requirement | Verified by |
|----|-------------|-------------|
| BRIDGE-001 | During and after reset a bridge drives no request on its downstream port and no response on its upstream port. | `test_bridge_001_reset_state`, `test_bridge_002_outputs_idle_during_reset` |
| BRIDGE-002 | An upstream write produces the corresponding write on the downstream port and completes upstream once the slave has responded. | `test_bridge_003_single_write_read`, `test_bridge_005_clean_slave_outputs` |
| BRIDGE-003 | An upstream read returns the data delivered by the downstream slave. | `test_bridge_003_single_write_read`, `test_bridge_004_read_unwritten`, `test_bridge_005_clean_slave_outputs` |
| BRIDGE-004 | All 32 data bits are transported unchanged in both directions. | `test_bridge_010_data_patterns` |
| BRIDGE-005 | Address bits [31:2] are transported unchanged. | `test_bridge_011_address_bits` |
| BRIDGE-006 | Downstream APB, AXI4-Lite, Avalon-MM, Wishbone and OBI addresses are word aligned. The byte position of an AHB-Lite transfer travels in the byte lanes; address bits [1:0] of the other masters are dropped. | `test_bridge_012_word_alignment` |
| BRIDGE-007 | A write modifies exactly the byte lanes selected upstream (WSTRB, PSTRB, HSIZE with HADDR[1:0], byteenable, SEL or be), except in the APB3 configurations (APB-UP-007, APB-DN-004). | `test_bridge_013_byte_lanes`, `test_bridge_014_byte_lanes_with_waits` |
| BRIDGE-008 | The privileged and instruction/data protection bits are forwarded (AxPROT/PPROT to and from HPROT[1:0]); the non-secure bit is forwarded between AXI4-Lite and APB. HPROT[3:2] of an AHB-Lite master are ignored, and the non-secure bit of a transfer from AHB-Lite is 0. Avalon-MM, Wishbone and OBI have no protection bits: a transfer from them carries AxPROT = 000, and protection bits are dropped towards them. | `test_bridge_015_protection_bits` |
| BRIDGE-009 | A bridge waits for the slave for any number of wait states; there is no timeout. | `test_bridge_020_slave_wait_states`, `test_bridge_021_very_slow_slave` |
| BRIDGE-010 | An error response to a write is reported upstream (SLVERR, also when the slave answers DECERR; PSLVERR; ERROR; ERR on Wishbone; err on OBI). The bridge does not retry or repeat the write (for split writes see AHB-DN-003). Avalon-MM has no write response: an Avalon-MM slave cannot fail a write, and an Avalon-MM master is not told about a failed write (AVALON-UP-003). | `test_bridge_022_write_error`, `test_bridge_024_errors_with_waits` |
| BRIDGE-011 | An error response to a read is reported upstream (SLVERR, also when the slave answers DECERR; PSLVERR; ERROR; SLVERROR towards Avalon-MM; ERR; err) and the read data is zero. An Avalon-MM slave's SLVERROR and DECODEERROR both count as errors. | `test_bridge_023_read_error`, `test_bridge_024_errors_with_waits` |
| BRIDGE-012 | An error response has no effect on the transfers that follow it. | `test_bridge_025_error_does_not_stick` |
| BRIDGE-013 | Transfers are executed one at a time. Transfers of the same direction, and all transfers of an APB or AHB-Lite master, are executed in the order they were accepted; none is lost or repeated, with or without idle time between them. The order between a read and a write of an AXI4-Lite master is defined by AXI-UP-004. | `test_bridge_030_back_to_back`, `test_bridge_031_back_to_back_with_waits`, `test_bridge_032_write_then_read_same_address`, `test_bridge_033_idle_gaps` |
| BRIDGE-014 | A bridge produces exactly the downstream transfers its upstream transfers require and keeps the downstream port idle otherwise. | `test_bridge_034_no_spurious_downstream_activity` |
| BRIDGE-015 | With a zero wait-state slave every read of a bridge takes the same number of clock cycles, and every write of a whole word takes the same number of clock cycles. | `test_bridge_035_latency_is_deterministic` |
| BRIDGE-016 | Reset returns a bridge to its idle state from any point of a transfer; it operates normally afterwards. | `test_bridge_040_reset_during_transfer`, `test_bridge_041_repeated_reset` |
| BRIDGE-017 | Any sequence of transfers with arbitrary byte lanes, wait states, errors and idle gaps is executed as BRIDGE-002 to BRIDGE-014 require: the slave memory always equals the reference model and no protocol rule is violated on either port. | `test_bridge_900_random_stress_fast_slave`, `test_bridge_901_random_stress_slow_slave`, `test_bridge_902_random_stress_with_errors` |
| BRIDGE-018 | Verification closure: every functional coverage bin declared by the bridge suite is hit in each bridge configuration. | `test_bridge_999_functional_coverage` |
| BRIDGE-019 | A bridge has one register stage per direction. With a zero wait-state slave a read or a write of a whole word takes 4 clock cycles, counted from the cycle the master presents the request to the cycle it samples the response; a write from AHB-Lite takes 5, because its data arrives one cycle after its address; a transfer from AXI4-Lite to Avalon-MM or classic Wishbone takes 3, because such a slave can answer in the first cycle of the transfer. | `test_bridge_036_latency` |
| BRIDGE-020 | Back-to-back transfers need no idle cycle. A stream of reads or of whole-word writes runs at one transfer every 3 clock cycles from AXI4-Lite (every 2 towards Avalon-MM and classic Wishbone), every 4 from APB, Avalon-MM, Wishbone and OBI, every 3 (read) or 4 (write) from AHB-Lite. | `test_bridge_037_back_to_back_throughput` |

---

## 4. Bridge Upstream Port Requirements

Requirements of the port a master connects to, by protocol. They apply to the two bridges with that upstream protocol.

### AXI4-Lite upstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AXI-UP-001 | AW and W are accepted in any order and with any gap between them. | `test_up_axi_100_aw_w_ordering`, `test_up_axi_102_all_channel_delays` |
| AXI-UP-002 | BVALID/RVALID and their payload are held unchanged until BREADY/RREADY. | `test_up_axi_101_response_backpressure`, `test_up_axi_102_all_channel_delays` |
| AXI-UP-003 | A read and a write presented in the same cycle are both executed, one after the other. | `test_up_axi_103_simultaneous_read_write` |
| AXI-UP-004 | When a read and a write are pending together the direction that did not run last goes first; neither direction can starve the other. After reset a write goes first. | `test_up_axi_104_read_write_fairness`, `test_up_axi_105_fairness_with_slow_slave`, `test_up_axi_109_fairness_under_saturation`, `test_up_axi_110_tie_break` |
| AXI-UP-005 | The next request of a direction is accepted into its holding register but not executed while the response of that direction is still pending; the other direction is not blocked. | `test_up_axi_106_write_waits_for_pending_b`, `test_up_axi_108_read_waits_for_pending_r` |
| AXI-UP-006 | AWREADY/WREADY/ARREADY are high while the channel holding register is empty and low while it is full; a write does not start before both its address and its data have arrived. | `test_up_axi_107_ready_valid_idle_levels` |

### APB upstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| APB-UP-001 | Bus activity without PSEL starts nothing. | `test_up_apb_100_psel_low_is_ignored` |
| APB-UP-002 | PREADY is low until the transfer completes and high for exactly one cycle. | `test_up_apb_101_pready_timing` |
| APB-UP-003 | PRDATA is zero for writes and failed reads. | `test_up_apb_102_prdata_zero_for_writes` |
| APB-UP-004 | A master that drops PSEL before the response (a protocol violation) does not lock the bridge: the downstream transfer still completes once, its response is discarded (no PREADY, unless it was already on its way in the cycle PSEL fell), and a transfer the master starts meanwhile is executed exactly once, after it, with its own response. | `test_up_apb_103_aborted_transfer` |
| APB-UP-005 | Address, direction, data, byte lanes and protection bits of a transfer are those of its setup phase; changes during the access phase are ignored. | `test_up_apb_104_signals_change_after_setup_ignored` |
| APB-UP-006 | PSTRB of a read is ignored and reads never write. | `test_up_apb_105_read_ignores_pstrb` |
| APB-UP-007 | APB3 master (G_USE_PSTRB = false): PSTRB is ignored and every write covers the whole word. | `test_up_apb_106_pstrb_unused` |

### AHB-Lite upstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AHB-UP-001 | IDLE and BUSY transfers get OKAY and start nothing. | `test_up_ahb_100_idle_and_busy_ignored` |
| AHB-UP-002 | Transfers without HSEL are not executed. | `test_up_ahb_101_hsel_low_ignored` |
| AHB-UP-003 | An address phase is only taken when the bus-wide HREADY is high. | `test_up_ahb_102_hready_low_blocks_address_phase` |
| AHB-UP-004 | Pipelined transfers are executed in order for every pair of operations (write-write, write-read, read-write, read-read), also onto the same address. | `test_up_ahb_103_pipelined_combinations` |
| AHB-UP-005 | Every beat of a burst (NONSEQ/SEQ, BUSY in between) is one transfer. | `test_up_ahb_104_bursts` |
| AHB-UP-006 | ERROR is a two-cycle response (HREADYOUT low, then high) with zero HRDATA. | `test_up_ahb_105_error_response_shape` |
| AHB-UP-007 | After ERROR the master may withdraw or keep the next transfer; it runs exactly once. | `test_up_ahb_106_error_then_cancel_or_continue` |
| AHB-UP-008 | HSIZE above a word acts as a word; halfwords use the aligned lane pair. | `test_up_ahb_107_oversize_and_unaligned` |
| AHB-UP-009 | HBURST and HMASTLOCK do not change the transfer. | `test_up_ahb_108_control_signals_ignored` |
| AHB-UP-010 | Write data is taken from the data phase, not from the address phase. | `test_up_ahb_109_hwdata_sampled_in_first_data_cycle` |
| AHB-UP-011 | HREADYOUT is low from the first data-phase cycle until the response. | `test_up_ahb_110_hreadyout_low_during_transfer` |
| AHB-UP-012 | A read is always a whole-word read downstream, at the word-aligned address, whatever HSIZE and HADDR[1:0] of the AHB-Lite transfer; HRDATA carries the whole word. | `test_up_ahb_111_read_is_whole_word` |

### Avalon-MM upstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AVALON-UP-001 | Bus activity with read and write low starts nothing; waitrequest stays high and response OKAY. | `test_up_avalon_100_no_request_is_ignored` |
| AVALON-UP-002 | waitrequest is high while the bridge is idle or busy and low for exactly one cycle per transfer, the cycle that completes it; readdata and response belong to that cycle. | `test_up_avalon_101_waitrequest_timing` |
| AVALON-UP-003 | A failed read is answered with response SLVERROR and zero readdata. A failed write completes with response OKAY (Avalon-MM has no write response). | `test_up_avalon_102_read_error_codes` |
| AVALON-UP-004 | A host that withdraws read/write before waitrequest drops (a protocol violation) does not lock the bridge: the request completes once downstream, its response is discarded and the next transfer works. | `test_up_avalon_103_withdrawn_request` |

### Wishbone upstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| WB-UP-001 | STB without CYC, and CYC without STB, start nothing. | `test_up_wb_100_no_cycle_is_ignored` |
| WB-UP-002 | Every transfer ends with exactly one ACK, or one ERR for a failed request; ACK and ERR are never high together. RDAT is zero except in the acknowledge of a successful read (checked by the protocol monitor in every test). | `test_up_wb_101_termination` |
| WB-UP-003 | A cycle aborted by dropping CYC before the acknowledge gets no ACK or ERR and does not lock the bridge. | `test_up_wb_102_aborted_cycle` |
| WB-UP-004 | Pipelined (G_PIPELINED = true): STALL is low only while a request can be taken and high while one is executed. | `test_up_wb_103_stall` |
| WB-UP-005 | Classic (G_PIPELINED = false): STALL is low in every cycle. | `test_up_wb_104_classic_stall_low` |
| WB-UP-006 | Pipelined: a master that issues the next request while one is outstanding, as STALL allows, gets every request executed exactly once and acknowledged in order. | `test_up_wb_105_requests_follow_stall` |

### OBI upstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| OBI-UP-001 | Address-phase activity with req low starts nothing and gets no response. | `test_up_obi_100_no_req_is_ignored` |
| OBI-UP-002 | gnt is high while the bridge can take a request and low while one is executed; every granted request gets exactly one rvalid. | `test_up_obi_101_gnt_and_rvalid` |
| OBI-UP-003 | Writes get a response too; err marks a failed read or write; rdata is zero except with the rvalid of a successful read (checked by the protocol monitor in every test). | `test_up_obi_102_write_response` |
| OBI-UP-004 | A request presented while another one is outstanding waits for gnt and is executed exactly once, in order. | `test_up_obi_103_next_request_waits_for_gnt` |

---

## 5. Bridge Downstream Port Requirements

Requirements of the port a slave connects to, by protocol. They apply to the two bridges with that downstream protocol.

### AXI4-Lite downstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AXI-DN-001 | The slave may accept AW and W in any order and with any delay. | `test_dn_axi_200_channel_accept_order` |
| AXI-DN-002 | BVALID/RVALID may come any time after the request. | `test_dn_axi_201_response_delays` |
| AXI-DN-003 | DECERR is reported upstream exactly like SLVERR. | `test_dn_axi_202_decerr` |
| AXI-DN-004 | AWVALID, WVALID and ARVALID are each deasserted after their own handshake, independently of the others. | `test_dn_axi_203_valid_held_until_ready` |

### APB downstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| APB-DN-001 | One setup cycle (PENABLE low), then the access phase until PREADY; then PSEL low or, if the next request is already waiting, the setup cycle of the next transfer. | `test_dn_apb_200_setup_access_sequence` |
| APB-DN-002 | PSLVERR and PRDATA are used only in the cycle in which PREADY completes the transfer; PREADY is ignored outside the access phase. | `test_dn_apb_201_pslverr_ignored_before_pready` |
| APB-DN-003 | With an APB4 slave, a write without byte lanes from an AXI4-Lite or APB4 master is still a transfer, with PSTRB = 0000. | `test_dn_apb_202_zero_strobe_write` |
| APB-DN-004 | With an APB3 slave (G_REJECT_PARTIAL_WRITES = true) a write that does not cover all four byte lanes, including one without any lane, is answered with an error and never reaches the slave. | `test_dn_apb_210_partial_write_rejected` |

### AHB-Lite downstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AHB-DN-001 | Every transfer is NONSEQ/SINGLE; only the transfers of one split write are pipelined. | `test_dn_ahb_200_single_nonseq_transfers` |
| AHB-DN-002 | Every byte-lane pattern becomes the minimal aligned transfer sequence. | `test_dn_ahb_201_strobe_decomposition` |
| AHB-DN-003 | An ERROR response to one transfer of a split write ends the write with an error; the transfers before it stay written. | `test_dn_ahb_202_error_in_split_write` |
| AHB-DN-004 | NONSEQ is held until HREADY accepts the address phase. | `test_dn_ahb_203_bus_not_ready_in_address_phase` |
| AHB-DN-005 | The bridge starts no new transfer during the two-cycle ERROR response of the slave: HTRANS is IDLE in both cycles, except that the already pipelined address phase of a split write is still on the bus in the first cycle and is withdrawn in the second; a request waiting upstream starts after the response. | `test_dn_ahb_204_error_two_cycles_from_slave` |
| AHB-DN-006 | The address phase of the second transfer of a split write overlaps the data phase of the first. | `test_dn_ahb_205_split_write_is_pipelined` |
| AHB-DN-007 | An ERROR response cancels the address phase of a split write that is already on the bus. | `test_dn_ahb_206_error_cancels_pipelined_transfer` |
| AHB-DN-008 | A write without byte lanes completes OKAY without any AHB-Lite transfer. | `test_dn_ahb_207_write_without_byte_lanes` |

### Avalon-MM downstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AVALON-DN-001 | read or write, address, byteenable and writedata are held until the slave drops waitrequest; reads use byteenable 1111. | `test_dn_avalon_200_request_held` |
| AVALON-DN-002 | A read answered with SLVERROR or DECODEERROR fails; a write cannot fail. | `test_dn_avalon_201_read_error_codes` |

### Wishbone downstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| WB-DN-001 | One cycle per transfer. Classic: CYC and STB are held until ACK or ERR. Pipelined: STB is held while STALL is high, CYC until ACK or ERR. Reads use SEL 1111. | `test_dn_wb_200_cycle_shape` |
| WB-DN-002 | ERR fails the request; the requests after it are not affected. | `test_dn_wb_201_err` |
| WB-DN-003 | Pipelined: STB stays high for every cycle STALL is high and drops after the request was taken. | `test_dn_wb_202_stall` |

### OBI downstream port

| ID | Requirement | Verified by |
|----|-------------|-------------|
| OBI-DN-001 | req and the address phase are held until gnt; one transfer is outstanding at a time; reads use be 1111. | `test_dn_obi_200_req_held_until_gnt` |
| OBI-DN-002 | A late gnt and a late rvalid are both waited for. | `test_dn_obi_201_late_gnt` |
| OBI-DN-003 | err fails the request, for reads and writes. | `test_dn_obi_202_err` |
| OBI-DN-004 | An rvalid before the request was granted (a protocol violation) is ignored. | `test_dn_obi_203_rvalid_before_gnt_ignored` |

---

## 6. Mux Requirements

Requirements of `axion_apb_mux` and `axion_ahb_lite_mux` (`tb/bus/tb_axion_bus_mux_cocotb.py`). The `MUX` requirements are verified on both muxes, with and without `G_SUBTRACT_BASE`.

### Both muxes

| ID | Requirement | Verified by |
|----|-------------|-------------|
| MUX-001 | Without an upstream transfer no slave sees a selected transfer (APB: PSEL low on every slave port; AHB-Lite: no slave sees HSEL together with HTRANS = NONSEQ or SEQ). | `test_mux_001_idle_selects_nobody` |
| MUX-002 | A transfer reaches exactly the slave that owns its address. | `test_mux_002_routing`, `test_mux_006_address_sweep` |
| MUX-003 | Read data, wait states and error response are taken from the selected slave only. | `test_mux_003_read_data_comes_from_selected_slave` |
| MUX-004 | The first and the last byte address of every range are routed to its slave; the address directly below the first and directly above the last are not routed to that slave. | `test_mux_004_range_boundaries`, `test_mux_006_address_sweep` |
| MUX-005 | On overlapping ranges the lowest-index slave wins. | `test_mux_005_overlap_priority` |
| MUX-006 | The slave sees the full address, or the offset with G_SUBTRACT_BASE. | `test_mux_010_address_seen_by_slave` |
| MUX-007 | Data, byte lanes and protection reach the slave unchanged. | `test_mux_011_payload_transparency` |
| MUX-008 | Slaves that do not own the address never see a select. | `test_mux_012_unselected_slaves_see_no_transfer` |
| MUX-009 | A transfer to an unmapped address is answered with an error and read data zero, and reaches no slave. | `test_mux_020_unmapped_is_an_error` |
| MUX-010 | The default response follows the protocol (APB: zero wait PSLVERR, AHB: two-cycle ERROR). | `test_mux_021_unmapped_response_shape` |
| MUX-011 | Mapped transfers directly before and after an unmapped one are not disturbed. | `test_mux_022_recovery_after_unmapped` |
| MUX-012 | Wait states of the selected slave are passed upstream; those of other slaves are not. | `test_mux_030_wait_states_per_slave`, `test_mux_033_slow_slaves_with_errors` |
| MUX-013 | An error response of the selected slave is passed upstream. | `test_mux_031_slave_errors`, `test_mux_033_slow_slaves_with_errors` |
| MUX-014 | During a transfer the upstream response is that of the selected slave only; values driven by other slaves never reach the master. APB mux: without PSEL the upstream outputs are PREADY high, PSLVERR low and PRDATA zero. | `test_mux_032_isolation_from_idle_slaves` |
| MUX-015 | Back-to-back transfers may change the target on every transfer, including to and from unmapped addresses. | `test_mux_040_alternating_slaves`, `test_mux_041_every_transition` |
| MUX-016 | When a transfer to a slow slave is followed immediately by one to a fast slave, the responses reach the master in order. | `test_mux_042_slow_slave_then_fast_slave` |
| MUX-017 | Any sequence of transfers to mapped and unmapped addresses with arbitrary slave wait states and errors is routed and answered as MUX-002 to MUX-016 require; every slave memory equals its reference model. | `test_mux_900_random_stress` |
| MUX-018 | Verification closure: every functional coverage bin declared by the mux suite is hit, for both muxes with and without G_SUBTRACT_BASE. | `test_mux_999_functional_coverage` |

### APB mux

| ID | Requirement | Verified by |
|----|-------------|-------------|
| APB-MUX-001 | Without upstream PSEL no slave is selected, whatever the address. | `test_apb_mux_100_psel_gating` |
| APB-MUX-002 | The mux adds no cycle - setup and access phases reach the slave in the same cycle. | `test_apb_mux_101_combinational` |
| APB-MUX-003 | PSLVERR of the default response is only high in the access phase. | `test_apb_mux_102_unmapped_setup_phase` |

### AHB-Lite mux

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AHB-MUX-001 | Every slave receives the bus-wide HREADY. | `test_ahb_mux_100_hready_distribution` |
| AHB-MUX-002 | The address phase of a transfer to one slave may overlap the stretched data phase of another; the second slave does not start before the first has finished. | `test_ahb_mux_101_pipelined_across_slaves` |
| AHB-MUX-003 | IDLE and BUSY transfers are answered by the mux itself with OKAY and no wait state, at mapped and unmapped addresses; no slave gets a data phase for them. | `test_ahb_mux_102_idle_busy_to_unmapped`, `test_ahb_mux_110_idle_busy_to_mapped` |
| AHB-MUX-004 | With upstream HSEL low nothing is decoded and no error is produced. | `test_ahb_mux_103_hsel_low` |
| AHB-MUX-005 | An address phase presented while the bus HREADY is low is not taken. | `test_ahb_mux_104_hready_in_low` |
| AHB-MUX-006 | HSIZE, HBURST, HPROT, HTRANS (SEQ) and HMASTLOCK pass through unchanged. | `test_ahb_mux_105_control_transparency` |
| AHB-MUX-007 | After an ERROR response of the default slave the master may withdraw or keep the next transfer; a kept transfer runs exactly once. | `test_ahb_mux_106_error_cancel_and_continue` |
| AHB-MUX-008 | Reset during a stretched data phase or during the ERROR response of the default slave clears the data-phase selection and the default-slave state: after reset the upstream response is ready/OKAY whatever the slaves drive. | `test_ahb_mux_107_reset_during_transfer`, `test_ahb_mux_109_reset_during_default_error` |
| AHB-MUX-009 | A slave drives the upstream response only while it owns a transfer. | `test_ahb_mux_108_idle_slave_is_isolated` |

---

## 7. Bridge Chain Requirements

End-to-end requirements of the six AXI4-Lite / APB / AHB-Lite bridges connected in series between an AXI4-Lite master and an AXI4-Lite slave (`tb/bus/tb_axion_bus_chain_cocotb.py`).

| ID | Requirement | Verified by |
|----|-------------|-------------|
| CHAIN-001 | After reset nothing is requested downstream. | `test_chain_001_reset_idle` |
| CHAIN-002 | Data written through six bridges reads back unchanged. | `test_chain_002_write_read` |
| CHAIN-003 | Every address bit survives the chain; the low two bits are dropped. | `test_chain_003_address_bits` |
| CHAIN-004 | Every WSTRB pattern writes exactly the selected bytes at the far end. | `test_chain_004_byte_lanes` |
| CHAIN-005 | Privileged and instruction protection bits survive the chain. | `test_chain_005_protection` |
| CHAIN-006 | An error of the far-end slave, SLVERR or DECERR, arrives at the head of the chain as SLVERR. | `test_chain_006_errors` |
| CHAIN-007 | An error in one part of a split write ends the write with SLVERR, whichever part fails; a part after the failed one never reaches the far-end slave. | `test_chain_007_error_in_split_write` |
| CHAIN-008 | Slave wait states of any length are tolerated through the whole chain. | `test_chain_008_wait_states` |
| CHAIN-009 | AW and W in any order and response back-pressure at the head of the chain do not disturb the transfers. | `test_chain_009_master_channel_timing` |
| CHAIN-010 | Concurrent reads and writes at the head are serialised without loss. | `test_chain_010_simultaneous_read_write` |
| CHAIN-011 | Reset during a write or a read anywhere in the chain returns every bridge to idle: no VALID at either end after reset, and the chain works normally afterwards. | `test_chain_011_reset_during_transfer` |
| CHAIN-012 | Through all six bridges a write takes 16 clock cycles and a read 14, with a zero wait-state slave. | `test_chain_012_latency` |
| CHAIN-013 | Any sequence of transfers through all six bridges is executed correctly: the far-end memory always equals the reference model. | `test_chain_900_random_stress` |
| CHAIN-014 | Verification closure: every functional coverage bin declared by the bridge chain suite is hit. | `test_chain_999_functional_coverage` |

---

## 8. Bus System Requirements

Requirements of a complete bus system: bridges and muxes together with AXI4-Lite, APB and AHB-Lite register blocks generated by Axion-HDL (`tb/bus/tb_axion_bus_system_cocotb.py`).

| ID | Requirement | Verified by |
|----|-------------|-------------|
| SYS-001 | Every register block is reachable and shows its reset values. | `test_system_001_reset_values` |
| SYS-002 | Writes land in the right register block and drive its ports. | `test_system_002_register_write_read` |
| SYS-003 | Writes to read-only registers, reads of write-only registers and accesses to holes inside a register block return SLVERR. | `test_system_003_access_errors` |
| SYS-004 | Addresses outside every range are answered by the mux default responses. | `test_system_004_unmapped` |
| SYS-005 | The external AXI4-Lite slave is reachable through two bridges and the mux; its errors, SLVERR or DECERR, arrive as SLVERR. | `test_system_005_external_slave` |
| SYS-006 | WSTRB reaches the generated register blocks through AHB HSIZE and APB PSTRB. | `test_system_006_byte_writes_into_registers` |
| SYS-007 | One write strobe per successful write, with the new value on the port. | `test_system_007_write_strobes` |
| SYS-008 | One read strobe per successful read of the register. | `test_system_008_read_strobes` |
| SYS-009 | Values on the register input ports are read through the whole system. | `test_system_009_status_inputs` |
| SYS-010 | Back-to-back transfers may change between all targets of the system. | `test_system_010_interleaved_targets` |
| SYS-011 | Simultaneous AXI4-Lite reads and writes to different register blocks are both executed correctly. | `test_system_011_concurrent_read_write` |
| SYS-012 | Reset in the middle of traffic restores every register block. | `test_system_012_reset_restores_defaults` |
| SYS-013 | Any sequence of transfers over the whole address map is answered correctly: every response matches the reference model of the system. | `test_system_900_random_stress` |
| SYS-014 | Verification closure: every functional coverage bin declared by the bus system suite is hit. | `test_system_999_functional_coverage` |

### Mixed bus system (Avalon-MM, Wishbone, OBI)

An AXI4-Lite master reaches four register blocks generated by Axion-HDL, one per bus (Avalon-MM, Wishbone B4 classic, Wishbone B4 pipelined, OBI), through `axion_axi_lite_smart_bridge` and the bridges `axion_axi_lite_to_avalon`, `axion_axi_lite_to_wishbone` and `axion_axi_lite_to_obi` (`tb/bus/tb_axion_bus_system_mixed_cocotb.py`). A reference model checks every response, register port and strobe pulse.

| ID | Requirement | Verified by |
|----|-------------|-------------|
| SYSMIX-001 | Every register block is reachable through its bridge and shows its reset values and its input ports. | `test_sysmix_001_reset_values` |
| SYSMIX-002 | Writes land in the right register block and drive its ports. | `test_sysmix_002_write_read` |
| SYSMIX-003 | Every byte-lane pattern of the AXI4-Lite master writes exactly the selected bytes of a register, on every bus. | `test_sysmix_003_byte_lanes` |
| SYSMIX-004 | Writes to read-only registers and to unused offsets fail with SLVERR, except behind Avalon-MM, where they complete OKAY without effect (no write response); reads of write-only registers and of unused offsets fail on every bus; addresses outside every window fail at the smart bridge. | `test_sysmix_004_errors` |
| SYSMIX-005 | Write and read strobes of the register blocks pulse exactly once per successful access and never for failed ones. | `test_sysmix_005_strobes` |
| SYSMIX-006 | Random accesses across all four buses, with random AXI4-Lite channel delays, idle gaps and resets, match the reference model. | `test_sysmix_006_random_stress` |
| SYSMIX-007 | Verification closure: every functional coverage bin declared by the mixed system suite is hit. | `test_sysmix_999_functional_coverage` |
| SYSMIX-008 | A read and a write presented together to blocks on different buses both complete correctly. | `test_sysmix_007_read_during_write` |

---

## 9. AXI4-Lite Smart Bridge Requirements

Requirements of `axion_axi_lite_smart_bridge`, the address-routed 1-to-N AXI4-Lite bridge with slave timeout (`tb/bus/tb_axion_axi_lite_smart_bridge_cocotb.py`; four slave ports, one of them completely shadowed by another, `g_SLAVE_TIMEOUT = 64`).

| ID | Requirement | Verified by |
|----|-------------|-------------|
| SMART-001 | After reset no slave sees a request and the master sees no response. | `test_smart_001_reset_idle` |
| SMART-002 | A transaction reaches exactly the slave whose range contains the address. | `test_smart_002_routing` |
| SMART-003 | An unmapped address is answered with SLVERR and reaches no slave. | `test_smart_003_unmapped` |
| SMART-004 | Both ends of a range are inclusive, to the byte; the lowest-index slave wins on overlap. | `test_smart_004_range_boundaries_and_priority` |
| SMART-005 | Address, data, byte strobes and protection reach the slave unchanged. | `test_smart_005_payload_transparency` |
| SMART-006 | Slave delays shorter than the timeout are tolerated on every channel. | `test_smart_006_slave_wait_states` |
| SMART-007 | OKAY, SLVERR and DECERR of the selected slave are passed to the master, for every slave and every number of wait states. EXOKAY is passed on as OKAY. The read data of a failed read is zero. | `test_smart_007_slave_errors`, `test_smart_022_exokay_becomes_okay`, `test_smart_012_errors_with_wait_states` |
| SMART-008 | AW and W are accepted in any order and with any gap; responses are held until the master accepts them. | `test_smart_008_master_channel_timing` |
| SMART-009 | Back-to-back transactions may change the target slave on every transaction. | `test_smart_009_back_to_back` |
| SMART-010 | A slave that stops answering on any channel (AW, W, B, AR or R) gives SLVERR after the timeout; the other slaves are served again once the drain has ended (SMART-017, SMART-018). | `test_smart_010_timeout` |
| SMART-011 | Reset in the middle of a transaction, of the answer to an unmapped address, of a drain, or while a given-up slave owes a response returns the bridge to idle, with every slave in service. | `test_smart_011_reset_during_transaction` |
| SMART-012 | Any sequence of transactions over all slaves and unmapped addresses is routed and answered correctly: every slave memory equals its reference model. | `test_smart_900_random_stress` |
| SMART-013 | Verification closure: every functional coverage bin declared by the smart bridge suite is hit. | `test_smart_999_functional_coverage` |
| SMART-014 | A read and a write presented together are both executed, one after the other; when reads and writes wait together they alternate. | `test_smart_013_simultaneous_read_and_write`, `test_smart_021_read_write_alternate` |
| SMART-015 | The smart bridge has one register stage per direction: a transaction takes 4 clock cycles with a slave that answers at once, 3 when the address is unmapped, and no output depends combinationally on an input. | `test_smart_014_latency`, `test_smart_020_outputs_are_registered` |
| SMART-016 | The selected slave has exactly g_SLAVE_TIMEOUT clock cycles to respond: a response in the last of them is accepted, after that the master gets SLVERR. | `test_smart_015_timeout_boundary` |
| SMART-017 | After a timeout the request stays on the slave port until the late response arrives; that response is discarded and the next transaction starts only after it. | `test_smart_016_late_response_is_discarded` |
| SMART-018 | A slave that stays silent for a second timeout period is given up: the request is withdrawn from its port, and the next transaction starts one clock cycle later. | `test_smart_017_silent_slave_is_given_up` |
| SMART-019 | The timeout counts from the start of each transaction. | `test_smart_018_timeout_restarts_for_every_transaction` |
| SMART-020 | A slave given up after it had accepted the address or the data of a request still owes a response. Until that response has arrived, requests of that direction for this slave are answered with SLVERR at once, without activity on its port; the other slaves and the other direction are served as usual. The late response is discarded and the slave is back in service; a slave that had accepted nothing is tried again at once. | `test_smart_019_given_up_slave_owes_a_response` |

---

## 10. AXI4-Lite Filter and Router Requirements

Requirements of the two address window modules `axion_axi_lite_filter` and `axion_axi_lite_router`, verified with the slave port observed (`tb/bus/tb_axion_axi_lite_window_cocotb.py`, tests `test_win_*`, each module with a window in the middle and one at the top of the address space) and end to end with a register block generated by Axion-HDL behind the module (`tb/tb_axion_axi_lite_filter_cocotb.py`, `tb/tb_axion_axi_lite_router_cocotb.py`). The `FILTER` requirements apply to both modules.

### Filter and router

| ID | Requirement | Verified by |
|----|-------------|-------------|
| FILTER-001 | After reset the slave sees no request and the master sees no response. | `test_win_001_reset_idle`, `test_reset_behavior`, `test_reset_behavior` |
| FILTER-002 | A transaction inside the window reaches the slave with data, byte strobes and protection bits unchanged, and its response reaches the master. | `test_win_002_pass`, `test_inrange_write_okay`, `test_inrange_read_okay`, `test_write_read_version`, `test_write_read_val`, `test_partial_write_strobe_byte0_byte2`, `test_prot_forwarded_on_write`, `test_prot_forwarded_on_read`, `test_inrange_write_okay`, `test_inrange_read_okay`, `test_write_read_version`, `test_write_read_val`, `test_partial_write_strobe_bytes_0_2`, `test_partial_write_strobe_high_bytes`, `test_prot_forwarded_on_write`, `test_prot_forwarded_on_read` |
| FILTER-003 | A transaction outside the window is answered with SLVERR, read data zero, and never reaches the slave. | `test_win_003_block`, `test_outofrange_write_slverr`, `test_outofrange_read_slverr`, `test_boundary_zero_addr`, `test_stress_many_outofrange_register_intact`, `test_outofrange_write_slverr`, `test_outofrange_read_slverr`, `test_boundary_addr_zero`, `test_boundary_all_ones_addr`, `test_stress_outofrange_register_intact` |
| FILTER-004 | Both ends of the window are inclusive, down to the byte address. | `test_win_004_boundaries`, `test_boundary_begin_write`, `test_boundary_begin_read`, `test_boundary_end_write`, `test_boundary_just_below_begin`, `test_boundary_just_above_end`, `test_boundary_begin_write`, `test_boundary_begin_read`, `test_boundary_end_write`, `test_boundary_just_below_begin`, `test_boundary_just_above_end` |
| FILTER-005 | Wait states and the response code of the slave (OKAY, SLVERR, DECERR) are passed to the master. | `test_win_005_slave_waits_and_errors`, `test_tierb_write_slverr_from_reg`, `test_tierb_read_slverr_from_reg`, `test_tierb_write_slverr_from_reg`, `test_tierb_read_slverr_from_reg` |
| FILTER-006 | AW and W are accepted in any order and with any gap between them, inside and outside the window. | `test_win_006_master_channel_timing`, `test_wvalid_late_inrange`, `test_wvalid_late_outofrange`, `test_aw_before_w_inrange`, `test_aw_before_w_outofrange`, `test_w_before_aw_inrange`, `test_w_before_aw_outofrange` |
| FILTER-007 | A response is delivered whether BREADY/RREADY is high before it or comes any number of cycles later, and is held unchanged meanwhile. | `test_win_007_response_handshake`, `test_bvalid_stable_under_backpressure_outofrange`, `test_rvalid_stable_under_backpressure_outofrange`, `test_bvalid_stable_under_backpressure_inrange`, `test_rvalid_stable_under_backpressure_inrange`, `test_bready_delay_10_outofrange`, `test_rready_delay_10_outofrange`, `test_bready_delay_10_inrange`, `test_rready_delay_10_inrange`, `test_bvalid_stable_under_backpressure_outofrange`, `test_rvalid_stable_under_backpressure_outofrange`, `test_bvalid_stable_under_backpressure_inrange`, `test_rvalid_stable_under_backpressure_inrange`, `test_bready_delay_inrange`, `test_bready_delay_outofrange`, `test_rready_delay_inrange`, `test_rready_delay_outofrange` |
| FILTER-008 | A read presented during a write (and a write during a read) is checked against the window on its own; both are executed, one after the other. | `test_win_008_read_during_write` |
| FILTER-009 | A request presented before the response of the previous one waits upstream until it has been checked itself; none bypasses the window and none is lost, also with a slave that keeps its READY signals high. | `test_win_009_pipelined_requests`, `test_win_014_always_ready_slave` |
| FILTER-010 | A read and a write that wait together take turns; neither direction can starve the other. | `test_win_010_fairness` |
| FILTER-011 | No register stage is added to any channel; checking the address costs one clock cycle per transaction, and consecutive transactions need no idle time. | `test_win_011_latency` |
| FILTER-012 | Reset at any point of a transaction, inside or outside the window, returns the module to idle. | `test_win_012_reset_during_transaction`, `test_reset_mid_outofrange_write`, `test_reset_mid_inrange_write`, `test_reset_mid_outofrange_write`, `test_reset_mid_inrange_write`, `test_reset_mid_outofrange_read` |
| FILTER-013 | Filter only: the address is forwarded unchanged. | `test_win_013_address_mapping` |
| FILTER-014 | Any sequence of transactions inside and outside the window is passed or answered correctly: the slave memory always equals the reference model. | `test_win_900_random_stress`, `test_stress_random_addresses_100_iters`, `test_stress_write_read_val_50_times`, `test_stress_mixed_with_bready_delay`, `test_stress_random_100_iterations`, `test_stress_write_read_val_50_times`, `test_stress_mixed_with_backpressure`, `test_stress_translation_sweep_all_mapped_addresses` |
| FILTER-015 | Verification closure: every functional coverage bin declared by the filter and router suite is hit, for both modules and both windows. | `test_win_999_functional_coverage` |
| FILTER-016 | With a register block generated by Axion-HDL as the slave, register accesses through the module work end to end, and a transaction outside the window leaves every register unchanged. | `test_outofrange_does_not_corrupt_registers`, `test_separate_registers_independent`, `test_reset_restores_register_values`, `test_outofrange_does_not_corrupt_registers`, `test_registers_independent`, `test_reset_restores_register_values` |
| FILTER-017 | A request is accepted exactly once: AWREADY, WREADY and ARREADY each complete one handshake per transaction, inside and outside the window. | `test_win_015_requests_accepted_once`, `test_wready_single_pulse_outofrange`, `test_wready_single_pulse_inrange`, `test_awready_single_pulse_outofrange`, `test_arready_single_pulse_outofrange`, `test_wready_single_pulse_outofrange`, `test_awready_single_pulse_outofrange`, `test_arready_single_pulse_outofrange` |
| FILTER-018 | Consecutive transactions, inside and outside the window in any order, need no idle time and do not affect each other. | `test_win_011_latency`, `test_back_to_back_inrange_writes`, `test_back_to_back_outofrange_writes`, `test_mixed_inrange_then_outofrange`, `test_mixed_outofrange_then_inrange`, `test_alternating_in_out_sequence`, `test_read_after_multiple_writes`, `test_back_to_back_inrange_writes`, `test_back_to_back_outofrange_writes`, `test_mixed_in_then_out_then_read`, `test_mixed_out_then_in_then_read`, `test_alternating_6_step_sequence`, `test_read_after_multiple_writes`, `test_read_read_sequence` |
| FILTER-019 | The module waits for the slave and for the master as long as it takes; there is no timeout. | `test_win_016_no_timeout` |

### Router only

| ID | Requirement | Verified by |
|----|-------------|-------------|
| ROUTER-001 | The router subtracts G_BASE_ADDR from the address of a transaction inside the window, so the slave sees addresses from 0. | `test_win_013_address_mapping`, `test_translation_version_register`, `test_translation_val_register`, `test_untranslated_address_would_fail`, `test_translation_boundary_base_addr`, `test_translation_consecutive_addresses` |

---

## 11. VHDL Package Requirements

Requirements of `src/axion_common_pkg.vhd`, verified by the self-checking VHDL testbench `tb/axion_common_pkg_tb.vhd` (one test case per requirement). The bus modules use most items of the package, so their suites exercise those as well; for the others this testbench is the only check.

| ID | Requirement | Verified by |
|----|-------------|-------------|
| PKG-001 | Address and data of AXI4-Lite, APB and AHB-Lite are 32 bits wide; the byte strobes 4. | `tb/axion_common_pkg_tb.vhd` |
| PKG-002 | C_AXI_RESP_OKAY, EXOKAY, SLVERR and DECERR have the encodings 00, 01, 10 and 11. | `tb/axion_common_pkg_tb.vhd` |
| PKG-003 | HTRANS, HSIZE, HBURST, HRESP and the default HPROT have the encodings of the AMBA specification. | `tb/axion_common_pkg_tb.vhd` |
| PKG-004 | C_AXI_LITE_M2S_INIT is an idle master (no VALID, no READY, zero payload); C_AXI_LITE_S2M_INIT an idle slave (no READY, no VALID, OKAY responses). | `tb/axion_common_pkg_tb.vhd` |
| PKG-005 | C_APB_M2S_INIT is an idle master (PSEL and PENABLE low, zero address, data, strobes and protection bits); C_APB_S2M_INIT a slave that is ready without error. | `tb/axion_common_pkg_tb.vhd` |
| PKG-006 | C_AHB_LITE_M2S_INIT is an unselected IDLE word transfer with HREADY high, the default HPROT and zero address and data; C_AHB_LITE_S2M_INIT a slave that is ready with OKAY. | `tb/axion_common_pkg_tb.vhd` |
| PKG-007 | C_AXION_REQ_INIT carries no request (zero payload); C_AXION_RSP_INIT is not ready and reports no completion (zero read data). | `tb/axion_common_pkg_tb.vhd` |
| PKG-008 | f_axi_resp_is_ok is true for OKAY and EXOKAY only; f_axi_resp_is_error is true for SLVERR and DECERR only. | `tb/axion_common_pkg_tb.vhd` |
| PKG-009 | f_ahb_size_to_strb returns the byte lanes of a transfer for every HSIZE and address offset: one lane for a byte, the aligned lane pair for a halfword, all four for a word or larger. | `tb/axion_common_pkg_tb.vhd` |
| PKG-010 | f_prot_to_hprot maps the privileged bit to HPROT[1] and the instruction bit to not HPROT[0], for every input. | `tb/axion_common_pkg_tb.vhd` |
| PKG-011 | f_hprot_to_prot maps HPROT[1] to the privileged bit and not HPROT[0] to the instruction bit for every input, with the non-secure bit zero; f_hprot_to_prot(f_prot_to_hprot(p)) keeps bits 0 and 2 of p. | `tb/axion_common_pkg_tb.vhd` |
| PKG-012 | f_addr_in_range is true exactly for base <= addr <= base + size_m1, including a range of one byte, a range that ends at 0xFFFF_FFFF and the whole address space; it does not wrap when base + size_m1 exceeds 0xFFFF_FFFF. | `tb/axion_common_pkg_tb.vhd` |
| PKG-013 | C_AVALON_M2S_INIT, C_WB_M2S_INIT and C_OBI_M2S_INIT are idle masters (no request, zero payload); C_AVALON_S2M_INIT is an agent that holds waitrequest with OKAY; C_WB_S2M_INIT and C_OBI_S2M_INIT give no termination, no grant and no response; the Avalon-MM response codes are SLVERR 10 and DECODEERR 11. | `tb/axion_common_pkg_tb.vhd` |

---

## 12. SystemVerilog Package Requirements

Requirements of `src/axion_common_pkg.sv`, verified with Verilator (`tb/tb_axion_common_pkg_cocotb.py`).

| ID | Requirement | Verified by |
|----|-------------|-------------|
| AXION-SV-PKG-001 | C_AXI_DATA_WIDTH == 32. | `test_data_width` |
| AXION-SV-PKG-002 | C_AXI_ADDR_WIDTH == 32. | `test_addr_width` |
| AXION-SV-PKG-003 | C_AXI_STRB_WIDTH == 4. | `test_strb_width` |
| AXION-SV-PKG-004 | C_AXI_RESP_OKAY == 2'b00. | `test_resp_okay` |
| AXION-SV-PKG-005 | C_AXI_RESP_EXOKAY == 2'b01. | `test_resp_exokay` |
| AXION-SV-PKG-006 | C_AXI_RESP_SLVERR == 2'b10. | `test_resp_slverr` |
| AXION-SV-PKG-007 | C_AXI_RESP_DECERR == 2'b11. | `test_resp_decerr` |
| AXION-SV-PKG-008 | f_axi_resp_is_ok(OKAY) == 1. | `test_resp_is_ok_okay` |
| AXION-SV-PKG-009 | f_axi_resp_is_ok(EXOKAY) == 1. | `test_resp_is_ok_exokay` |
| AXION-SV-PKG-010 | f_axi_resp_is_ok(SLVERR) == 0. | `test_resp_is_ok_slverr` |
| AXION-SV-PKG-011 | f_axi_resp_is_ok(DECERR) == 0. | `test_resp_is_ok_decerr` |
| AXION-SV-PKG-012 | f_axi_resp_is_error(OKAY) == 0. | `test_resp_is_error_okay` |
| AXION-SV-PKG-013 | f_axi_resp_is_error(EXOKAY) == 0. | `test_resp_is_error_exokay` |
| AXION-SV-PKG-014 | f_axi_resp_is_error(SLVERR) == 1. | `test_resp_is_error_slverr` |
| AXION-SV-PKG-015 | f_axi_resp_is_error(DECERR) == 1. | `test_resp_is_error_decerr` |
| AXION-SV-PKG-016 | $bits(t_axi_lite_m2s) == 111. | `test_m2s_struct_width` |
| AXION-SV-PKG-017 | $bits(t_axi_lite_s2m) == 41. | `test_s2m_struct_width` |
| AXION-SV-PKG-018 | Every field of C_AXI_LITE_M2S_INIT is zero. | `test_m2s_init_all_zero` |
| AXION-SV-PKG-019 | C_AXI_LITE_S2M_INIT has AWREADY, WREADY, ARREADY, BVALID and RVALID low, both responses OKAY and RDATA zero. | `test_s2m_init_default` |
| AXION-SV-PKG-020 | APB data/address/strobe widths are 32/32/4. | `test_apb_constants` |
| AXION-SV-PKG-021 | HTRANS, HSIZE, HBURST, HRESP and the default HPROT have the encodings of the AMBA specification; C_AHB_DATA_WIDTH and C_AHB_ADDR_WIDTH are 32. | `test_ahb_encodings` |
| AXION-SV-PKG-022 | C_APB_M2S_INIT is idle, C_APB_S2M_INIT is ready without error. | `test_apb_init` |
| AXION-SV-PKG-023 | C_AHB_LITE_M2S_INIT is an IDLE word transfer (no write, SINGLE burst, no lock, zero address and data, HREADY high, default HPROT); C_AHB_LITE_S2M_INIT is ready with OKAY and zero HRDATA. | `test_ahb_init` |
| AXION-SV-PKG-024 | $bits of t_apb_m2s, t_apb_s2m, t_ahb_lite_m2s, t_ahb_lite_s2m, t_axion_req and t_axion_rsp is 74, 34, 80, 34, 73 and 36; C_AXION_REQ_INIT and C_AXION_RSP_INIT are all zero. | `test_bus_struct_widths` |
| AXION-SV-PKG-025 | f_ahb_size_to_strb returns the byte lanes of every HSIZE and address offset. | `test_ahb_size_to_strb` |
| AXION-SV-PKG-026 | f_prot_to_hprot and f_hprot_to_prot convert every input as the VHDL functions do. | `test_prot_conversion` |
| AXION-SV-PKG-027 | f_addr_in_range is inclusive at both ends, safe at the top of the address space, and does not wrap when base + size_m1 exceeds 0xFFFF_FFFF. | `test_addr_in_range` |
| AXION-SV-PKG-028 | $bits of t_avalon_m2s, t_avalon_s2m, t_wb_m2s, t_wb_s2m, t_obi_m2s and t_obi_s2m is 70, 35, 71, 35, 70 and 35; the Avalon-MM response codes are OKAY 00, SLVERR 10, DECODEERR 11. | `test_avalon_wb_obi_struct_widths` |
| AXION-SV-PKG-029 | C_AVALON_M2S_INIT and the Wishbone and OBI init constants are all zero; C_AVALON_S2M_INIT has waitrequest high, response OKAY and zero readdata. | `test_avalon_wb_obi_init` |

---

## 13. Traceability Matrix

Sections 3 to 12 carry their own traceability in the *Verified by* column. The matrix
below covers sections 1 and 2, the AXI4-Lite protocol rules and the broadcast bridge
`axion_axi_lite_bridge`. The cocotb suite (`tb/tb_axion_axi_lite_bridge_cocotb.py`, run
with one, two and three slave ports) is the verification of these requirements. The test
cases of the VHDL testbench (`tb/axion_axi_lite_bridge_tb.vhd`, `make test`) are a
simulator-only smoke test of the same requirements: they exercise each behaviour once
without cocotb, with weaker checks.
`scripts/check_requirements.py` checks that all tables and the tests agree, and
`docs/source/verification/traceability.md` lists every requirement with the result of
its tests.

The self-checking VHDL testbench `tb/bus/axion_bus_bridges_tb.vhd` (`make test`)
additionally exercises BRIDGE-001, 002, 004, 007, 010, 013, 016, MUX-002,
MUX-009 and CHAIN-002 without cocotb.

| Requirement ID | VHDL test case (smoke test) | cocotb tests |
|----------------|-----------------------------|--------------|
| AXI-LITE-001 | TC_AXI_WRITE_ADDR_HANDSHAKE | `test_bcast_002_write_channels` |
| AXI-LITE-002 | TC_AXI_WRITE_DATA_HANDSHAKE | `test_bcast_002_write_channels` |
| AXI-LITE-003 | TC_AXI_WRITE_RESP_HANDSHAKE | `test_bcast_002_write_channels` |
| AXI-LITE-004 | TC_AXI_READ_ADDR_HANDSHAKE | `test_bcast_003_read_channels` |
| AXI-LITE-005 | TC_AXI_READ_DATA_HANDSHAKE | `test_bcast_003_read_channels` |
| AXI-LITE-006 | TC_AXI_OKAY_RESPONSE | `test_bcast_004_okay_response`, `test_bcast_006_exokay_counts_as_okay` |
| AXI-LITE-007 | TC_AXI_SLVERR_RESPONSE | `test_bcast_005_slverr_response` |
| AXI-LITE-008 | TC_AXI_RESET_BEHAVIOR | `test_bcast_001_reset_idle` |
| AXION-COMMON-001 | TC_BRIDGE_REQUEST_BROADCAST | `test_bcast_010_broadcast` |
| AXION-COMMON-002 | TC_BRIDGE_FIRST_OKAY | `test_bcast_011_first_okay` |
| AXION-COMMON-003 | TC_BRIDGE_ALL_ERROR | `test_bcast_013_all_error` |
| AXION-COMMON-004 | TC_BRIDGE_TIMEOUT | `test_bcast_014_timeout` |
| AXION-COMMON-005 | TC_BRIDGE_SLAVE_COUNT | `test_bcast_015_slave_count` |
| AXION-COMMON-006 | TC_BRIDGE_WRITE_SEQUENCE | `test_bcast_016_write_sequence` |
| AXION-COMMON-007 | TC_BRIDGE_READ_SEQUENCE | `test_bcast_017_read_sequence` |
| AXION-COMMON-008 | TC_BRIDGE_BACK_TO_BACK | `test_bcast_018_back_to_back`, `test_bcast_034_latency` |
| AXION-COMMON-009 | TC_BRIDGE_PARTIAL_RESPONSE | `test_bcast_019_partial_response` |
| AXION-COMMON-010 | TC_BRIDGE_ADDR_TRANSPARENCY | `test_bcast_020_address_transparency` |
| AXION-COMMON-011 | TC_BRIDGE_DATA_INTEGRITY | `test_bcast_021_data_integrity` |
| AXION-COMMON-012 | TC_BRIDGE_RESET_RECOVERY | `test_bcast_022_reset_recovery` |
| AXION-COMMON-013 | - | `test_bcast_030_request_seen_once` |
| AXION-COMMON-014 | - | `test_bcast_031_drain` |
| AXION-COMMON-015 | - | `test_bcast_032_silent_slave_given_up` |
| AXION-COMMON-016 | - | `test_bcast_033_timeout_boundary` |
| AXION-COMMON-017 | - | `test_bcast_034_latency`, `test_bcast_039_outputs_are_registered` |
| AXION-COMMON-018 | - | `test_bcast_012_several_okay` |
| AXION-COMMON-019 | - | `test_bcast_035_simultaneous_read_and_write`, `test_bcast_040_read_write_alternate` |
| AXION-COMMON-020 | - | `test_bcast_036_timeout_restarts` |
| AXION-COMMON-021 | - | `test_bcast_037_slave_wait_states` |
| AXION-COMMON-022 | - | `test_bcast_900_random_stress` |
| AXION-COMMON-023 | - | `test_bcast_999_functional_coverage` |
| AXION-COMMON-024 | - | `test_bcast_038_given_up_slave_owes_a_response` |

---

## 14. Revision History

| Version | Date | Author | Description |
|---------|------|--------|-------------|
| 1.0 | 2024-12-08 | Bugra Tufan | Initial release |
| 1.1 | 2026-12-08 | Bugra Tufan | APB and AHB-Lite types, bus bridges, muxes, bridge chain, bus system and SystemVerilog package requirements (sections 3 to 9) |
| 1.2 | 2026-12-08 | Bugra Tufan | Bridges reduced to one register stage per direction (BRIDGE-019, BRIDGE-020, AHB-DN-006, AHB-DN-007); smart bridge requirements (SMART-001 to SMART-019) |
| 1.3 | 2026-12-08 | Bugra Tufan | Broadcast bridge: exactly-once delivery, drain, exact timeout, latency (AXION-COMMON-013 to AXION-COMMON-023), acceptance criteria of AXION-COMMON-002, 004, 006, 008 and 009 brought in line; filter and router requirements (FILTER-001 to FILTER-018, ROUTER-001); VHDL package requirements (PKG-001 to PKG-012); requirement texts of sections 4 to 8 reworded as requirements |
| 1.4 | 2026-12-08 | Bugra Tufan | Requirement audit: texts of every section checked against the RTL and reworded where they were wrong, ambiguous or described a test; given-up slaves that owe a response (AXION-COMMON-024, SMART-020); APB-UP-007, AHB-UP-012, AHB-DN-008, FILTER-019 |
