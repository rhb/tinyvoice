## How it works

A PDM microphone sends 1 bit at a time, where 1 means +1 and 0 means -1. The chip clocks the mic at 2.5 MHz, turns the bits into samples at 39 kHz, removes the mic's DC offset, and applies a gain of 8. It then changes the voice and converts the result back to a 1-bit audio output. After reset, the voice path stays silent for 26 ms while the mic wakes up.

The robot voice multiplies your voice by a low-frequency square wave. This is ring modulation, the effect behind many classic TV robots.

In pure mode, the chip skips the filter and gain. The robot voice is then a single XOR gate between the mic and the output.

| Switch | Name | What it does |
|---|---|---|
| ui[0] | Robot | Ring modulation at a fixed pitch |
| ui[1] | Drive-thru | Keeps every eighth sample and 4 bits |
| ui[2] | Wobble | Sweeps the robot pitch up and down |
| ui[3] | Drunk | Picks a random robot pitch about 10 times a second |
| ui[5:4] | Pitch | 00 is 48 Hz, 01 is 29 Hz, 10 is 81 Hz, 11 is 148 Hz |
| ui[6] | Pure | One-gate signal path, no gain |
| ui[7] | Mic edge | Reads the mic on the other clock edge |

Robot, drive-thru, wobble and drunk can be combined. Turning on all four starts the secret mode.

### Secret mode

Turn on ui[0] to ui[3] together. Your voice goes silent, and each time you speak up, the chip answers with a sound. The pitch switches pick which one.

| ui[5:4] | Sound |
|---|---|
| 00 | Raspberry |
| 01 | Burp |
| 10 | Sad trombone |
| 11 | Slide whistle |

### Demo mode

Turn on ui[6] as well as ui[0] to ui[3]. The chip plays the four sounds in turn, at random intervals, with no mic. It also listens to its own output, so the mouth moves along.

The seven-segment display is a mouth that opens when you talk. The decimal point shows the robot carrier.

## How to test

1. Set the project clock to 10 MHz.
2. Connect the microphone and the audio Pmod as described in the next section.
3. Turn all switches off, talk, and check that you hear your voice and the mouth moves.
4. Turn on ui[0] and talk again.

If you hear only noise, turn on ui[7].

If you hear nothing, try demo mode. It needs only the audio Pmod. If demo mode makes sounds and the mouth moves, the chip works and the problem is the mic or its wiring.

## External hardware

- [TT Audio Pmod](https://github.com/MichaelBell/tt-audio-pmod) on the bidirectional port
- PDM microphone breakout, such as Adafruit 3492: CLK to uio[0], DAT to uio[1], SEL to GND, 3V to 3.3 V
- Powered speaker or headphones
