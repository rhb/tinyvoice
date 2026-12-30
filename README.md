# Voice changer chip

A tiny chip that makes fun of your voice in real time. Plug in a microphone and a speaker, flip a switch, and talk like a robot, a broken drive-thru, or a robot that has had a few.

It is a [Tiny Tapeout](https://tinytapeout.com) project for the IHP 27a shuttle (130 nm CMOS5L), which closes on March 8, 2027.

## Listen first

[docs/demo-reel.mp3](docs/demo-reel.mp3) plays one sentence through a simulation of the chip, in this order: normal, robot, drive-thru, wobble, drunk, broken robot, one-gate robot, raspberry, burp, sad trombone, slide whistle, then 15 seconds of the chip entertaining itself.

To hear your own voice, record a WAV file and run:

```sh
brew install verilator            # or: sudo apt install verilator
pip install numpy scipy
python3 sim/listen.py me.wav
```

The results go in `sim/out`. Use a mono or stereo WAV of a few seconds.

## Repo layout

| Path | Contents |
|---|---|
| `src/project.v` | The whole chip |
| `docs/info.md` | Datasheet: switches, pins, how to test |
| `hardware/` | Demo circuit, parts and wiring |
| `sim/` | Runs a recording through the chip |
| `test/` | Automated tests, run on every push |

## Run the tests

```sh
brew install icarus-verilog       # or: sudo apt install iverilog
pip install -r test/requirements.txt
cd test && make
```

## Status

- [x] Design written and simulated
- [x] Tests pass on the source and on a trial synthesis with the IHP cells
- [ ] GitHub `gds` action passes, which does the real layout
- [ ] Tested on an FPGA with a real mic (run the `fpga` action by hand to build it)
- [ ] Submitted to Tiny Tapeout

The logic takes about 24,300 square microns before layout. That is about 39% of the two tiles (`1x2`) the project uses.

## Before you submit

Check `author` and `top_module` in `info.yaml`. The module name includes the GitHub username `rhb`. If you change it, change it in `src/project.v`, `test/tb.v` and `sim/` too.
