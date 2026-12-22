# BMP581 breakout design history

The record of why this board is what it is: options, decisions and reasons. Current facts are in the
[README](../../README.md).

## Start here

1. [Decisions](DECISIONS.md): every choice, its status and the record behind it.
2. [Timeline](TIMELINE.md): dated events.
3. [Engineering baseline](../engineering.md): how needs lead to requirements and decisions.

## Records

In this repository a design decision is recorded as an ADR in [`docs/adr/`](../adr).

| Record | Subject | Status |
| --- | --- | --- |
| [ADR-0001](../adr/0001-host-strategy.md) | The base board is standalone, with no MCU | Proposed |
| [ADR-0002](../adr/0002-connectors-and-size.md) | Connectors and board size | Proposed |
| [ADR-0003](../adr/0003-power-and-logic-levels.md) | Power and logic levels | Proposed |
| [ADR-0004](../adr/0004-bus-selection-and-pull-ups.md) | Bus selection, address and pull-ups | Proposed |
| [ADR-0005](../adr/0005-mechanical-and-enclosure.md) | Mounting, the pressure port and enclosures | Proposed |
| [ADR-0006](../adr/0006-mcu-for-later-variants.md) | Which MCU a later variant uses first | Proposed |

Needs, requirements, risks and verifications are in [`trace/`](../../trace/SCHEMA.md). They are not repeated here.

## How to add a record

1. Copy [`0000-template.md`](../adr/0000-template.md) to the next number in `docs/adr/`.
2. Write the context, the options, the decision, its consequences and the trace items it touches.
3. Add a line to [DECISIONS.md](DECISIONS.md) and [TIMELINE.md](TIMELINE.md), and a row to the table above.
4. Leave the status at `proposed`. A person who did not write the record accepts it.
