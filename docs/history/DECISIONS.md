# Decisions

One line per decision. A decision is superseded by a new line, never rewritten. The linked ADR has the options and the
consequences.

| ID | Date | Decision | Reason | Status | Record |
| --- | --- | --- | --- | --- | --- |
| D-01 | 2026-11-11 | Revision A is a standalone breakout with no MCU | It works with any host, and people who evaluate a sensor already have one | Proposed | [ADR-0001](../adr/0001-host-strategy.md) |
| D-02 | 2026-11-11 | One 8-pin 2.54 mm header and two Qwiic and STEMMA QT connectors in parallel | It covers the plug-in case and every signal | Proposed | [ADR-0002](../adr/0002-connectors-and-size.md) |
| D-03 | 2026-11-11 | 3.3 V directly or 5 V through a regulator, chosen by jumper. VDDIO can be separated. No level shifter | Either rail of a development board is safe for the chip | Proposed | [ADR-0003](../adr/0003-power-and-logic-levels.md) |
| D-04 | 2026-11-11 | Solder jumpers for the bus, address and pull-ups. Default I2C at 0x47 | Small and reliable, with no loose parts | Proposed | [ADR-0004](../adr/0004-bus-selection-and-pull-ups.md) |
| D-05 | 2026-11-11 | Bare board with two M2.5 holes. No sealed enclosure | Nothing blocks the pressure port, and no need for a case is recorded | Proposed | [ADR-0005](../adr/0005-mechanical-and-enclosure.md) |
| D-06 | 2026-11-11 | Defer the MCU variant. If the need is accepted, use the ESP32-S3 module first | It is the one platform with a driver example built in CI | Proposed | [ADR-0006](../adr/0006-mcu-for-later-variants.md) |

Not decided yet: the hardware licence (`licences` in [`board.yml`](../../board.yml)) and the [open
questions](../engineering.md#open-questions).
