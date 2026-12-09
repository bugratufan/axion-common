# Axion-Common Documentation

**Axion-Common** is the shared VHDL library for [Axion-HDL](https://github.com/bugratufan/axion-hdl): bus types, bridges and interconnect for AXI4-Lite, APB and AHB-Lite.

The documentation has three parts.

## User Guide

How to use the modules: what each one does, its generics and ports, timing with waveforms from simulation, and complete examples.

| Page | Content |
|------|---------|
| [Getting Started](getting-started.md) | What is in the library, how to compile it, the bus records, how to read the waveforms |
| [Bus Bridges](bus-bridges.md) | Twelve bridges between AXI4-Lite and APB, AHB-Lite, Avalon-MM, Wishbone and OBI, with timing |
| [APB and AHB-Lite Muxes](muxes.md) | Address decoders for APB and AHB-Lite |
| [AXI4-Lite Interconnect](axi-lite-interconnect.md) | Smart bridge, broadcast bridge, filter and router |
| [Protocol Adapters](adapters.md) | The building blocks of the bridges, and how to use them for your own logic |
| [Examples](examples.md) | Five complete designs |

## Requirements

What the library promises, as numbered requirements.

| Page | Content |
|------|---------|
| [Requirements overview](requirements/index.md) | The requirement areas, how requirements are written, how to add one |
| [Requirement document](requirements.md) | Every requirement, by module |

## Verification

How the requirements are verified and what the measurements say.

| Page | Content |
|------|---------|
| [Verification overview](verification/index.md) | Commands, test bench, what is measured |
| [Requirement traceability matrix](verification/traceability.md) | Every requirement with its tests and the result of the last run |
| [Coverage report](verification/coverage.md) | Code coverage, functional coverage, mutation test |

```{toctree}
:maxdepth: 2
:caption: User Guide

readme_link
getting-started
bus-bridges
muxes
axi-lite-interconnect
adapters
examples
```

```{toctree}
:maxdepth: 2
:caption: Requirements

requirements/index
requirements
```

```{toctree}
:maxdepth: 2
:caption: Verification

verification/index
verification/traceability
```

## Indices and tables

* {ref}`genindex`
* {ref}`search`
