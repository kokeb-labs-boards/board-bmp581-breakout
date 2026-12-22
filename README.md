<!-- kokeb-board-readme: 2 | stage: concept | history: docs/history/index.md -->

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/module.dark.svg">
    <img src="docs/diagrams/module.svg" width="620"
      alt="Planned block diagram of the BMP581 breakout: a pressure sensor with solder jumpers, two plug-in connectors
      and a pin header">
  </picture>
</p>

<h1 align="center">BMP581 breakout</h1>

<p align="center">
  <b>Breakout board for the Bosch BMP581 pressure sensor · I²C and SPI · Kokeb Labs open hardware</b><br>
  Revision A0 · Concept · No layout yet
</p>

<p align="center">
  <a href="docs/datasheet/BMP581-Breakout-Datasheet.pdf?raw=true"><img
    src="docs/diagrams/datasheet-button.svg" alt="Download the concept datasheet of the BMP581 breakout as a PDF"
    width="330"></a>
</p>

<p align="center">
  <a href="#connectors-and-interfaces"><b>Connectors</b></a> ·
  <a href="#quick-start"><b>Quick start</b></a> ·
  <a href="#documents"><b>Documents</b></a> ·
  <a href="docs/history/index.md"><b>Design history</b></a> ·
  <a href="https://github.com/kokeb-labs-drivers/driver-bmp581"><b>Driver</b></a>
</p>

[![CI](https://github.com/kokeb-labs-boards/board-bmp581-breakout/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/kokeb-labs-boards/board-bmp581-breakout/actions/workflows/ci.yml)
[![README](https://github.com/kokeb-labs-boards/board-bmp581-breakout/actions/workflows/readme.yml/badge.svg?branch=main)](https://github.com/kokeb-labs-boards/board-bmp581-breakout/actions/workflows/readme.yml)

> [!IMPORTANT]
> There is nothing to build yet. The KiCad project is an empty sheet, every requirement is a draft and every decision
> is a proposal. Everything on this page says what the board is meant to be.

## What it is

The BMP581 breakout is a planned small board that carries one Bosch BMP581 pressure sensor and brings its signals to a
2.54 mm pin header and two plug-in I²C connectors. It has no microcontroller. You connect it to a board you already
have and read the sensor with the Kokeb Labs [BMP581 driver](https://github.com/kokeb-labs-drivers/driver-bmp581).

**Intended use.** Evaluation and development kit for electronics and firmware engineers. It is a component supplied to
people who build their own products. It is not a medical device and is not intended for diagnostic, therapeutic or
patient-connected use.

## Why it exists

An engineer who wants to try the BMP581 needs the real chip on a bench without designing a board first. The driver
needs a known hardware target for its own tests. One small, documented board serves both, and its design files and
reasons can be reused in another product.

- **It will suit you when** you want to evaluate the sensor over I²C or SPI from a host you already own.
- **It will suit you when** you want a reference circuit with the reason for each choice.
- **Look elsewhere when** you need a board today. This one has no schematic yet.
- **Look elsewhere when** you need a microcontroller on the board or 5 V logic levels. The base board plans neither.

## Key features

Planned, from the draft requirements:

- **Two buses:** I²C or four-wire SPI, chosen with solder jumpers.
- **Ready as delivered:** set to I²C at address 0x47, with the interrupt output on the header.
- **Plug-in or pin header:** two connectors in the Qwiic and STEMMA QT pin order for chaining, and every sensor signal
  on a breadboard-friendly header.
- **Two supplies:** 3.3 V directly, or 5 V through a regulator on the board.
- **Low-voltage hosts:** the logic supply can be separated and fed from its own pin.
- **Clear air path:** nothing over the sensor's port, and heat sources kept away from the sensor.
- **Open evidence:** each release states what has been verified and what has not.

## Specifications

Required values from the draft requirements. None is achieved, measured or approved.

<!-- board:specs -->
| Parameter | Value | Source |
| --- | --- | --- |
| Sensor | Bosch BMP581 | [R-001](trace/requirements.yml) |
| Sensor supply (VDD) | Kept within 1.71 to 3.6 V | [R-003](trace/requirements.yml) |
| Logic supply (VDDIO) | Kept within 1.08 to 3.6 V. Tied to VDD unless a jumper is changed | [R-003 and R-009](trace/requirements.yml) |
| Input supply | 3.3 V, or 5 V through a regulator on the board | [R-008](trace/requirements.yml) |
| Logic level | At most VDDIO. No level shifter for 5 V logic | [ADR-0003](docs/adr/0003-power-and-logic-levels.md) |
| Bus | I²C or four-wire SPI | [R-001 and R-002](trace/requirements.yml) |
| I²C address | 0x47 as delivered, 0x46 by jumper | [R-016](trace/requirements.yml) |
| I²C pull-ups | 4.7 kΩ to VDDIO, removable. The value is not verified | [ADR-0004](docs/adr/0004-bus-selection-and-pull-ups.md) |
| Board size | At most 25.4 × 20.3 mm, to be confirmed by the first layout | [R-013](trace/requirements.yml) |
| Mounting | Two non-plated holes for M2.5 screws | [R-012](trace/requirements.yml) |
| Layout under the sensor | No vias, traces or solder mask. At least 200 µm between pads | [R-018](trace/requirements.yml) |
| Operating temperature | Not specified yet for the board | [Requirements](trace/requirements.yml) |
<!-- /board:specs -->

The chip limits come from the [BMP581 data sheet][ds], revision 1.13. Each requirement names the section and page.

## Block diagram

What the board is planned to hold. The outline is dashed because nothing is designed yet. The number or letter of a
supply is repeated on every part and connector it feeds.

<!-- markdownlint-disable MD013 -->
<!-- board:module -->
<p align="center">
<picture>
  <source media="(max-width: 640px)" srcset="docs/diagrams/module-phone.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/module.dark.svg">
  <img src="docs/diagrams/module.svg" alt="Planned block diagram of the BMP581 breakout, with a dashed outline because nothing is designed yet. A power band runs across the top: 3.3 V, a separate logic supply and a 5 V input without a pin yet, then the two solder jumpers that choose the sensor supply and the logic supply. Below, the pressure sensor is in the middle, with solder jumpers for the bus and the address and two plug-in connectors on its left and the pull-ups on its right. An eight-pin header runs down the right side." width="100%">
</picture>
</p>
<!-- /board:module -->
<!-- markdownlint-enable MD013 -->

## Power distribution

Planned. Solder jumpers choose where the two supplies of the sensor come from. Letters and numbers are those of the
block diagram.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/power.dark.svg">
  <img src="docs/diagrams/power.svg" width="720"
    alt="Planned power distribution of the BMP581 breakout: 3.3 V directly or 5 V through a regulator feed the sensor
    supply, and the logic supply follows it or has its own header pin">
</picture>
</p>

- **3.3 V goes straight in**, from the header or from a plug-in cable.
- **5 V goes through a regulator.** Its part is not chosen, and the header has no pin for 5 V yet.
- **A host below 3.3 V** can feed the logic supply from its own header pin, after one jumper is changed.
- **A 5 V logic host** needs an external level shifter. The board has none.

## Connectors and interfaces

Planned. The reference designators and the header pin order are set at the schematic review.

| Connector | Type | Carries | Mates with | Source |
| --- | --- | --- | --- | --- |
| Pin header | One row of 8 pins, 2.54 mm pitch | VDD, VDDIO, GND, SCK, SDI, SDO, CSB, INT | Breadboard or jumper wires | [R-001, R-006](trace/requirements.yml) |
| Two I²C connectors, in parallel | 4-pin JST SH, 1.0 mm pitch | GND, 3.3 V, SDA, SCL, in this order | Qwiic or STEMMA QT cable, at 3.3 V | [R-007](trace/requirements.yml) |

The pin for a 5 V input is open: the decision on power needs one, and the list of header signals does not have it.

## Board views

There is no layout, so there is no picture of the board. The rectangle in the KiCad board file only gives the design
rule check an outline; it is not the board size. Renders of the top and the bottom will be added here with the first
layout.

## Quick start

There is no board to use yet. You can already do this:

1. **Read what is planned.** The [concept datasheet](docs/datasheet/BMP581-Breakout-Datasheet.pdf) has it in five pages.
2. **Try the software.** The [BMP581 driver](https://github.com/kokeb-labs-drivers/driver-bmp581) runs in a simulation
   on a PC, without a sensor.
3. **Say what you need.** The [open questions](docs/engineering.md#open-questions) ask for answers from users.

## Working with the design

**Open it.** Install KiCad 10 and open
[`hardware/bmp581-breakout/bmp581-breakout.kicad_pro`](hardware/bmp581-breakout/bmp581-breakout.kicad_pro). It is an
empty project with its library tables. The tables expect the folder of the Kokeb Labs part library in `KOKEB_LIBS`.

**Read it without KiCad.** The [engineering baseline](docs/engineering.md) follows each need to its requirements and
decisions. There is no schematic to read yet.

**Check it.** With Python 3.12 and PyYAML:

```sh
python3 tools/kb_check.py --report build    # trace check and coverage report
python3 -m unittest discover -s tests       # tests of the trace check
python3 .ci/readme_check.py                 # this page against the board README standard
python3 .ci/board_figures.py --check        # diagrams and tables against docs/model/board.yml
```

**Update the figures and the datasheet.** Edit [`docs/model/board.yml`](docs/model/board.yml) or
[`docs/datasheet/datasheet.md`](docs/datasheet/datasheet.md), then run:

```sh
pip install -r .ci/figures-requirements.txt
python3 .ci/board_figures.py                # diagrams and the tables of this page
python3 .ci/board_datasheet.py              # the PDF
```

**Change it.** Read the [trace rules](trace/SCHEMA.md) first. A new choice needs a decision record in
[`docs/adr/`](docs/adr), copied from the [template](docs/adr/0000-template.md). Sign off each commit with `git commit
-s` and open a pull request.

**Ask or report.** Use [Discussions](https://github.com/orgs/kokeb-labs-boards/discussions) for questions and ideas.
Report a vulnerability privately, as the [security
policy](https://github.com/kokeb-labs-boards/.github/blob/main/SECURITY.md) describes.

## Status and revisions

| Revision | Stage | State | Files |
| --- | --- | --- | --- |
| A0 | Concept | Requirements drafted, decisions proposed, no schematic, no layout, not built | [hardware/bmp581-breakout](hardware/bmp581-breakout) |

| Gate or check | Result |
| --- | --- |
| Needs | 8 drafts and 1 deferred (a microcontroller on the board) |
| Requirements | 18 drafts, none approved |
| Decisions | 6 proposed, none accepted |
| Risks | 5, all open |
| Verifications | 10 planned, none run |
| Schematic and layout | Not started |

The board leaves the concept stage when the needs are accepted and the chip and host choices are recorded. The
[engineering baseline](docs/engineering.md#open-questions) lists the open questions, and the [documentation
index](docs/index.md#lifecycle) describes every stage and its gate.

## Documents

| Document | What it is for | File |
| --- | --- | --- |
| Concept datasheet | What is planned and what is open, in five pages | [PDF](docs/datasheet/BMP581-Breakout-Datasheet.pdf) |
| Schematic | Not drawn yet | None |
| Requirements | What the board must do. All drafts | [Requirements](trace/requirements.yml) |
| Engineering baseline | From each need to its requirements, decisions and risks | [Page](docs/engineering.md) |
| Risks | What could go wrong and what controls it | [Risks](trace/risks.yml) |
| Verifications | How each requirement will be shown | [Verifications](trace/verification.yml) |
| Evidence pack | What a release will give an integrator | [Page](docs/evidence-pack.md) |
| Release package | How a release is prepared | [Manufacturing](manufacturing/README.md) |
| Contributing guide | How to take part | [Guide](https://github.com/kokeb-labs-boards/.github/blob/main/CONTRIBUTING.md) |
| Board record | Status, driver version and licences | [board.yml](board.yml) |

## Design history and review

Start at the [index](docs/history/index.md). [Decisions](docs/history/DECISIONS.md) lists every choice with its reason
and status, and links its full record. The [timeline](docs/history/TIMELINE.md) has the dates.

To review a change, read the decision record it cites, check that each changed item in [`trace/`](trace/SCHEMA.md) has
a new version, then read the trace check's result. The person who approves a requirement or a design is not the person
who wrote it.

## Repository map

```text
board.yml                    Status, revision, intended use, driver, licences
trace/                       Needs, requirements, risks and verifications
docs/adr/                    Decision records
docs/history/                Index, decisions and timeline
docs/datasheet/              Concept datasheet
docs/model/board.yml         Planned facts behind the diagrams and the datasheet
docs/diagrams/               Block and power diagrams
hardware/bmp581-breakout/    KiCad project, empty so far
hardware/reviews/            Schematic and layout reviews
mechanical/, firmware/       Rules for the enclosure and the examples
manufacturing/               Release package and checklist
verification/                Test procedures and results
tools/, tests/, .ci/         Checks
```

## Related projects

- [driver-bmp581](https://github.com/kokeb-labs-drivers/driver-bmp581), the sensor driver this board is built around.
- [board-template](https://github.com/kokeb-labs/board-template), the template for open boards.

## License

Copyright © 2026 The Kokeb Labs Authors. Software and documentation: MIT, see [LICENSE](LICENSE). No licence is
granted for the hardware design files yet; `licences` in [board.yml](board.yml) will name it.

[ds]: https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bmp581-ds004.pdf
