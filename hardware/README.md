# Demo circuit

![Demo circuit](demo-circuit.svg)

## Parts

| Part | Notes |
|---|---|
| Tiny Tapeout dev kit | Holds the chip, switches and seven-segment display |
| [TT Audio Pmod](https://store.tinytapeout.com/products/Audio-Pmod-p716541601) | Buffers and filters the 1-bit audio |
| [Adafruit 3492 PDM mic](https://www.adafruit.com/product/3492) | Any 3.3 V PDM mic that accepts a 2.5 MHz clock works |
| Powered speaker | Use a 3.5 mm cable. Headphones also work |
| 5 jumper wires | Male to female, for the mic |

## Wiring

Plug the audio Pmod into the demo board's bidirectional port. It passes the other pins to its own female header, and the mic plugs in there.

| Mic pin | Audio Pmod header | Chip pin |
|---|---|---|
| 3V | Pin 6 | 3.3 V supply |
| GND | Pin 5 | Ground |
| CLK | Pin 1 | uio[0] |
| DAT | Pin 2 | uio[1] |
| SEL | Pin 11 | Ground |

Set the audio Pmod's J4 jumper to the headphone position. Start with the volume trimmer turned down.

## Things to watch

- **Howling:** The mic hears the speaker. Point them apart, or use headphones.
- **Long mic wires:** Keep them under about 15 cm, because the clock is 2.5 MHz.
- **uio pins:** The demo board's microcontroller must leave uio[0], uio[1] and uio[7] as inputs.
- **Pure mode is quiet:** It has no gain. Any DC offset in the mic also adds a buzz at the robot pitch.
