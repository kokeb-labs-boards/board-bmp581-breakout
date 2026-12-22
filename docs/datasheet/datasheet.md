<!-- markdownlint-disable -->
<!-- Text of the concept datasheet. .ci/board_datasheet.py turns it into the PDF.
     "# Title | Short name | lede" starts a page. {{name}} puts in a table or figure made from docs/model/board.yml.
     [src:key] cites an entry of the Sources list at the end. TBD marks a value that is not known yet. -->
# Overview | Overview | A planned small board that carries one Bosch BMP581 pressure sensor and brings its signals to a pin header and two plug-in connectors.

!!! Nothing can be built yet
This is a concept. There is no schematic, no layout and no board. Every requirement is a draft and every decision is a proposal. This document says what the board is meant to be. Do not order parts or boards from it.

## Planned features
::: features
**Two buses**
I²C or four-wire SPI, chosen with solder jumpers [src:req,bus].

**Ready as delivered**
Set to I²C at address 0x47, with the interrupt output on the header [src:req].

**Plug in or solder**
Two JST SH connectors in the Qwiic order for chaining, and every signal on a 2.54 mm header [src:req,conn].

**Two supplies**
3.3 V directly, or 5 V through a regulator on the board [src:req,pow].

**Low-voltage hosts**
The logic supply can be separated and fed from its own pin [src:req,pow].

**Clear air path**
Nothing over the sensor, and heat sources kept away from it [src:req].
:::

## What the board must do
{{specs}}

**Intended use.** Evaluation and development kit for electronics and firmware engineers. It is a component supplied to people who build their own products. It is not a medical device and is not intended for diagnostic, therapeutic or patient-connected use.

# Planned block and power diagrams | Diagrams | What the board is planned to hold. The outline is dashed because nothing is designed yet.

{{figure:module 146}}

## Power distribution
Two solder jumpers choose where the supplies of the sensor come from. The regulator part is open.

{{figure:power 146}}

# Connectors and sensor | Connectors, sensor | The connectors are planned. The limits of the chip are from the maker's data sheet, not measured on a board.

## Connectors
| Connector | Type | Carries | Mates with |
| --- | --- | --- | --- |
| Pin header | One row of 8 pins, 2.54 mm | VDD, VDDIO, GND, SCK, SDI, SDO, CSB, INT. Order TBD | Breadboard or jumper wires |
| Two plug-in connectors, in parallel | 4-pin JST SH, 1.0 mm | GND, 3.3 V, SDA, SCL, in this order | Qwiic or STEMMA QT cable, at 3.3 V |

[src:req,conn] A pin for the 5 V input is missing from the header list. The decision on power needs one.

## Solder jumpers
| Jumper | As delivered | Other setting |
| --- | --- | --- |
| Supply | TBD | 3.3 V direct, or regulator from 5 V |
| Logic supply | Tied to the sensor supply | Fed from its own header pin |
| Bus | I²C | Chip select on the header, for SPI |
| Address | 0x47 | 0x46, or data out for SPI |
| Pull-ups | 4.7 kΩ on both I²C lines | Cut, for SPI |

[src:pow,bus]

## Supplies and interface of the chip
| Parameter | Min | Typical | Max | Unit | Source |
| --- | --- | --- | --- | --- | --- |
| Sensor supply VDD | 1.71 | | 3.6 | V | [src:bosch] |
| Logic supply VDDIO | 1.08 | | 3.6 | V | [src:bosch] |
| Absolute maximum, both supplies | -0.3 | | 4.3 | V | [src:bosch] |
| Current at one reading a second, low power, 25 °C | | 1.3 | | µA | [src:bosch] |
| I²C clock | | | 1 | MHz | [src:bosch] |
| SPI clock, VDDIO at least 1.62 V | | | 12 | MHz | [src:bosch] |

## Measurement range of the chip
| Parameter | Value | Source |
| --- | --- | --- |
| Pressure range | 30 to 125 kPa | [src:bosch] |
| Absolute accuracy, 30 to 110 kPa, -5 to 65 °C | ±30 Pa | [src:bosch] |
| Relative accuracy, 70 to 110 kPa, 15 to 55 °C | ±6 Pa | [src:bosch] |
| Operating temperature of the chip | -40 to 85 °C | [src:bosch] |
| Package | 2.0 × 2.0 mm, 10 contacts, 0.8 mm high at most | [src:bosch] |

!!! Not for 5 V
A 5 V supply or 5 V logic on the chip is above its absolute maximum. The planned board has a regulator for the supply but no level shifter for the logic.

# Status and sources | Status | The board leaves the concept stage when its needs are accepted and the main choices are recorded.

| Item | State |
| --- | --- |
| Needs | 8 drafts and 1 deferred, a processor on the board |
| Requirements | 18 drafts, none approved |
| Decisions | 6 proposed, none accepted |
| Risks | 5, all open |
| Schematic and layout | Not started |

## Open questions
| Question | Why it matters |
| --- | --- |
| Which pin takes 5 V in | The header list has none |
| Which regulator | It must stay below 3.6 V and must not warm the sensor |
| Header pin order | A wrong order can damage the sensor when plugged in backwards |
| Where the sensor port is | Bosch's data sheet text does not say. The package drawing has to be read |
| Whether 5 V logic is needed | It would add a level shifter |
| Hardware licence | No licence is granted for the design files yet |

[src:base,pow,conn]

## Changes to this document
| Edition | Date | Change |
| --- | --- | --- |
| A1 | 22 Dec 2026 | First edition, from the draft requirements |

## Sources
{{sources}}
