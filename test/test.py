# SPDX-FileCopyrightText: © 2026 Ryan
# SPDX-License-Identifier: Apache-2.0

import math
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

ROBOT, DRIVE_THRU, WOBBLE, DRUNK = 0x01, 0x02, 0x04, 0x08
PURE, MIC_EDGE = 0x40, 0x80
SECRET = 0x0F
MIC_FS = 2_500_000
SAMPLE_FS = MIC_FS / 64
MOUTH_CLOSED = 0b1000000
WARM_UP = 1024              # samples of silence after reset, for the mic to wake


_clock = None


async def start(dut, switches, wake=True):
    """Reset the chip. Starts the clock only if this test has none.

    With wake, run to just before the end of the warm-up, with the mic pin
    low. The test then has a few samples to give the mic filter good data.
    """
    global _clock
    if _clock is None or _clock.done():
        _clock = cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())  # 10 MHz
    dut.ena.value = 1
    dut.ui_in.value = switches
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    if wake:
        await ClockCycles(dut.clk, 256 * (WARM_UP - 4))


async def mic(dut, nbits, amplitude=0.0, freq=1000.0, offset=0.0, right=False):
    """Act as a PDM mic. Returns (bits sent, audio bits, output pin values).

    A real mic only drives data for half of each clock period, so this one
    sends the inverted bit in the other half to catch a wrong sample point.
    """
    i1 = i2 = 0.0
    bit = 0
    sent, audio, pins = [], [], []
    for n in range(nbits):
        x = offset + amplitude * math.sin(2 * math.pi * freq * n / MIC_FS)
        q = 1 if bit else -1
        i1 += x - q
        i2 += i1 - 2 * q
        bit = int(i2 > 0)
        for half in range(2):  # half 0 is mic clock low, half 1 is high
            valid = half == (1 if right else 0)
            dut.uio_in.value = (bit if valid else 1 - bit) << 1
            await ClockCycles(dut.clk, 2)
            await FallingEdge(dut.clk)
            assert (int(dut.uio_out.value) & 1) == 1 - half, "mic clock phase"
        sent.append(bit)
        audio.append(int(dut.uio_out.value) >> 7)
        pins.append(int(dut.uo_out.value))
    return sent, audio, pins


async def align(dut):
    """Wait for the start of a mic clock low phase."""
    while int(dut.uio_out.value) & 1 == 0:
        await FallingEdge(dut.clk)
    while int(dut.uio_out.value) & 1 == 1:
        await FallingEdge(dut.clk)


async def watch(dut, nsamples):
    """Run with the mic pin left as it is. Returns the output pins once per sample."""
    pins = []
    for _ in range(nsamples):
        await ClockCycles(dut.clk, 256)
        pins.append(int(dut.uo_out.value))
    return pins


def carrier_hz(pins):
    """Lowest and highest carrier frequency seen on the decimal point."""
    c = [p >> 7 for p in pins]
    edges = [n for n in range(1, len(c)) if c[n] != c[n - 1]]
    halves = [b - a for a, b in zip(edges, edges[1:])]
    assert halves, "carrier did not run"
    return SAMPLE_FS / (2 * max(halves)), SAMPLE_FS / (2 * min(halves))


def tone(bits, freq):
    """Amplitude of one frequency in a 1-bit stream, where 1.0 is full scale."""
    re = im = 0.0
    for n, b in enumerate(bits):
        a = 2 * math.pi * freq * n / MIC_FS
        re += (2 * b - 1) * math.cos(a)
        im += (2 * b - 1) * math.sin(a)
    return 2 * math.hypot(re, im) / len(bits)


@cocotb.test()
async def test_pin_directions(dut):
    await start(dut, 0, wake=False)
    await ClockCycles(dut.clk, 5)
    assert int(dut.uio_oe.value) == 0b1000_0001
    assert int(dut.uo_out.value) & 0x7F == 0b1000000, "mouth starts closed"


@cocotb.test()
async def test_pure_mode_is_xor(dut):
    """Pure mode outputs mic XOR carrier. The carrier is on the decimal point."""
    for edge in (0, MIC_EDGE):
        await start(dut, PURE | ROBOT | 0x30 | edge)
        await align(dut)
        sent, audio, pins = await mic(dut, 20000, 0.3, right=bool(edge))
        carrier = [p >> 7 for p in pins]
        assert 0 < sum(carrier) < len(carrier), "carrier never toggled"
        # Find the fixed pipeline delay, then require a near-perfect match.
        best = max(
            sum(audio[n] == sent[n - d] ^ carrier[n] for n in range(4, len(sent)))
            for d in range(3))
        assert best >= len(sent) - 4 - 10, f"{best} of {len(sent) - 4} match"


@cocotb.test()
async def test_normal_voice_has_gain(dut):
    """A quiet 1 kHz tone comes out about 8 times louder, without DC buzz."""
    await start(dut, 0)
    await align(dut)
    _, audio, _ = await mic(dut, 50000, 0.05)
    level = tone(audio[25000:], 1000)
    dut._log.info(f"output level {level:.3f}")
    assert 0.34 < level < 0.46


@cocotb.test()
async def test_mouth_opens(dut):
    await start(dut, 0)
    await align(dut)
    _, _, pins = await mic(dut, 10000, 0.1)
    assert pins[-1] & 0x7F == 0b0111111, "mouth is wide open for a loud voice"


@cocotb.test()
async def test_drive_thru_is_coarse(dut):
    """Drive-thru mode holds each value for 8 samples (512 mic bits)."""
    await start(dut, DRIVE_THRU)
    await align(dut)
    _, audio, _ = await mic(dut, 20000, 0.1)
    # Within a held value the 1-bit density is constant to within one count.
    dens = [sum(audio[n:n + 64]) for n in range(5000, 19900, 64)]
    jumps = sum(abs(a - b) > 1 for a, b in zip(dens, dens[1:]))
    assert 5 < jumps < len(dens) / 2.5, f"{jumps} jumps in {len(dens)}"
    # Four bits give 16 levels, each 4 counts apart and 2 counts off a multiple
    # of 4. Full resolution puts a quarter of the windows on a multiple of 4.
    on_four = sum(d % 4 == 0 for d in dens)
    assert on_four < len(dens) / 10, f"{on_four} of {len(dens)} between levels"


@cocotb.test()
async def test_secret(dut):
    """The secret mode waits for quiet, then answers a loud voice."""
    await start(dut, SECRET)
    await align(dut)
    _, quiet, _ = await mic(dut, 5000)
    await align(dut)
    _, reply, _ = await mic(dut, 40000, 0.1)

    def swing(bits):
        d = [sum(bits[n:n + 500]) / 500 for n in range(1000, len(bits) - 500, 500)]
        return max(d) - min(d)

    assert swing(quiet) < 0.02
    assert swing(reply) > 0.4


@cocotb.test()
async def test_secret_sounds_differ(dut):
    """The pitch switches pick the sound. Check two with a known pitch."""
    for pitch, freq in ((0x20, 233.7), (0x30, 540.0)):  # trombone, whistle
        await start(dut, SECRET | pitch)
        await align(dut)
        await mic(dut, 2000)
        await align(dut)
        _, reply, _ = await mic(dut, 50000, 0.1)
        level = tone(reply[7000:], freq)
        dut._log.info(f"{freq} Hz level {level:.3f}")
        assert level > 0.2


@cocotb.test()
async def test_demo_ignores_mic(dut):
    """Demo mode listens to itself, so a loud mic must not open the mouth."""
    await start(dut, SECRET | PURE)
    await align(dut)
    _, _, pins = await mic(dut, 10000, 0.3)
    assert pins[-1] & 0x7F == 0b1000000


@cocotb.test()
async def test_mic_pin_stuck_high_goes_quiet(dut):
    """A mic pin that goes high and stays high is only DC. The mouth must close."""
    await start(dut, 0)
    await watch(dut, 100)
    dut.uio_in.value = 0b10
    pins = await watch(dut, 5300)
    still_open = sum(p & 0x7F != MOUTH_CLOSED for p in pins[4800:])
    assert still_open == 0, f"mouth open in {still_open} of 500 samples"


def moved(audio):
    """Largest distance of the output from its middle, in counts of 32."""
    return max(abs(sum(audio[n:n + 64]) - 32) for n in range(0, len(audio) - 63, 64))


@cocotb.test()
async def test_power_up_with_mic_offset_is_silent(dut):
    """A mic with a 10% DC offset must not thump or move the mouth after reset."""
    await start(dut, 0, wake=False)
    await align(dut)
    _, audio, pins = await mic(dut, 80000, offset=0.1)
    assert moved(audio) <= 6, f"output moved {moved(audio)} counts of 32"
    assert all(p & 0x7F == MOUTH_CLOSED for p in pins)


@cocotb.test()
async def test_mic_that_wakes_late_is_silent(dut):
    """A mic can need 10 ms from the first clock to good data. Its pin is low
    until then. The chip must not thump when the data starts."""
    await start(dut, 0, wake=False)
    await watch(dut, 390)
    await align(dut)
    _, audio, pins = await mic(dut, 60000, offset=0.1)
    assert moved(audio) <= 6, f"output moved {moved(audio)} counts of 32"
    assert all(p & 0x7F == MOUTH_CLOSED for p in pins)


@cocotb.test()
async def test_power_up_offset_does_not_start_secret(dut):
    """In secret mode, the offset of a quiet mic must not set off a sound."""
    await start(dut, SECRET, wake=False)
    await align(dut)
    _, audio, _ = await mic(dut, 80000, offset=0.1)
    d = [sum(audio[n:n + 500]) / 500 for n in range(0, 79500, 500)]
    assert max(d) - min(d) < 0.02


@cocotb.test()
async def test_late_mic_does_not_start_secret(dut):
    """In secret mode, a mic that wakes after 10 ms must not set off a sound."""
    await start(dut, SECRET, wake=False)
    await watch(dut, 390)
    await align(dut)
    _, audio, _ = await mic(dut, 60000, offset=0.1)
    d = [sum(audio[n:n + 500]) / 500 for n in range(0, 59500, 500)]
    assert max(d) - min(d) < 0.02


@cocotb.test(skip=os.environ.get("GATES") == "yes")
async def test_demo_random_generator_ignores_mic(dut):
    """In demo mode the mic bit is the chip's own output, which is constant in
    a pause. Mixed into the random generator, it makes states that never start
    a sound, such as AAAA and 5555 in turn. The generator must run alone.

    This test sets internal registers, so it runs on the RTL only.
    """
    def alone(x):
        return ((x << 1) | ((x >> 15 ^ x >> 13 ^ x >> 12 ^ x >> 10) & 1)) & 0xFFFF

    await start(dut, SECRET | PURE, wake=False)
    chip = dut.user_project
    for phase in range(2):             # the constant bit is 1 in one of the two
        await FallingEdge(dut.clk)
        if phase:
            chip.sd.value = int(chip.sd.value) ^ 256
        chip.lfsr.value = 0xAAAA
        await ClockCycles(dut.clk, 2 * 256)
        await FallingEdge(dut.clk)
        got = int(chip.lfsr.value)
        assert got == alone(alone(0xAAAA)), f"phase {phase}: {got:04x}"


@cocotb.test()
async def test_dc_offset_is_removed(dut):
    """A 10% mic offset changes neither the gain nor the output's middle."""
    await start(dut, 0)
    await align(dut)
    _, audio, _ = await mic(dut, 50000, 0.05, offset=0.1)
    level = tone(audio[25000:], 1000)
    middle = sum(audio[25000:]) / 25000
    dut._log.info(f"output level {level:.3f}, middle {middle:.3f}")
    assert 0.34 < level < 0.46
    assert abs(middle - 0.5) < 0.02


@cocotb.test()
async def test_loud_voice_clips(dut):
    """A voice too loud for the gain of 8 becomes a square wave. It must not wrap."""
    await start(dut, 0)
    await align(dut)
    _, audio, _ = await mic(dut, 20000, 0.9)
    level = tone(audio[7500:], 1000)   # 5 cycles
    dut._log.info(f"output level {level:.3f}")
    assert level > 1.15                # a full-scale square wave gives 1.27


@cocotb.test()
async def test_robot_moves_the_tone(dut):
    """The robot voice replaces a 1 kHz tone with tones 148 Hz above and below."""
    await start(dut, ROBOT | 0x30)
    await align(dut)
    _, audio, _ = await mic(dut, 100000, 0.05)
    step = 31 * SAMPLE_FS / 8192
    mid, low, high = (tone(audio[15000:], f) for f in (1000, 1000 - step, 1000 + step))
    dut._log.info(f"1 kHz {mid:.3f}, below {low:.3f}, above {high:.3f}")
    assert mid < 0.05
    assert low > 0.18 and high > 0.18      # 0.4 * 2 / pi = 0.25


@cocotb.test()
async def test_pitch_switches(dut):
    """Each pitch setting gives its documented carrier, also when changed live."""
    await start(dut, ROBOT, wake=False)
    for pitch, hz in ((0x00, 47.7), (0x10, 28.6), (0x20, 81.1), (0x30, 147.8)):
        dut.ui_in.value = ROBOT | pitch
        pins = await watch(dut, int(1.6 * SAMPLE_FS / hz))
        c = [p >> 7 for p in pins]
        first = next(n for n in range(1, len(c)) if c[n] != c[n - 1])
        low, high = carrier_hz(pins[first:])   # the first half cycle is mixed
        dut._log.info(f"pitch {pitch >> 4}: {low:.1f} to {high:.1f} Hz")
        assert hz * 0.97 < low and high < hz * 1.03


@cocotb.test()
async def test_wobble_sweeps_pitch(dut):
    await start(dut, WOBBLE, wake=False)
    low, high = carrier_hz(await watch(dut, 3500))
    dut._log.info(f"{low:.1f} to {high:.1f} Hz")
    assert high > 1.5 * low


@cocotb.test()
async def test_drunk_changes_pitch(dut):
    """Drunk mode holds 48 Hz until its first random step, after 4096 samples."""
    await start(dut, DRUNK, wake=False)
    before = carrier_hz(await watch(dut, 4000))
    after = carrier_hz((await watch(dut, 1300))[400:])
    dut._log.info(f"before {before}, after {after}")
    assert 46 < before[0] and before[1] < 49.5
    assert after[0] > 52


@cocotb.test()
async def test_quiet_voice_small_mouth_then_closes(dut):
    """A quiet voice gives the small o. The mouth closes when the voice stops."""
    await start(dut, 0)
    await align(dut)
    _, _, pins = await mic(dut, 10000, 0.03)
    assert pins[-1] & 0x7F == 0b1011100, "small o for a quiet voice"
    await align(dut)
    _, _, pins = await mic(dut, 60000)
    assert pins[-1] & 0x7F == MOUTH_CLOSED


@cocotb.test()
async def test_reset_during_a_voice(dut):
    """Reset with the mouth open closes it and stops the carrier. The chip then works."""
    await start(dut, ROBOT | 0x30)
    await align(dut)
    _, _, pins = await mic(dut, 20000, 0.1)
    assert pins[-1] & 0x7F == 0b0111111
    assert any(p >> 7 for p in pins), "carrier ran"
    await start(dut, 0, wake=False)
    await ClockCycles(dut.clk, 2)
    assert int(dut.uo_out.value) == MOUTH_CLOSED
    await ClockCycles(dut.clk, 256 * (WARM_UP - 4))
    await align(dut)
    _, audio, _ = await mic(dut, 50000, 0.05)
    assert 0.34 < tone(audio[25000:], 1000) < 0.46


@cocotb.test()
async def test_secret_sound_ends_and_rearms(dut):
    """A secret sound stops by itself. After quiet, a loud voice starts the next.

    With no sound the audio pin alternates, so one reading per sample is
    constant. This test is long: a raspberry lasts 0.4 to 0.8 seconds.
    """
    async def shout(samples):          # a full-scale square wave at about 1 kHz
        for k in range(samples // 20):
            dut.uio_in.value = (k & 1) << 1
            await ClockCycles(dut.clk, 256 * 20)
        dut.uio_in.value = 0

    async def listen(limit, quiet=1500):
        """Returns (samples with a change, samples until `quiet` samples of silence)."""
        changes, still, last = 0, 0, int(dut.uio_out.value) >> 7
        for n in range(limit):
            await ClockCycles(dut.clk, 256)
            bit = int(dut.uio_out.value) >> 7
            changes += bit != last
            still = 0 if bit != last else still + 1
            last = bit
            if still == quiet:
                return changes, n + 1
        return changes, None

    await start(dut, SECRET)
    changes, _ = await listen(200, quiet=200)
    assert changes <= 1, "silent before the first loud voice"   # 1 at start-up
    await shout(400)
    changes, length = await listen(36000)
    assert length is not None, "the sound did not stop"
    dut._log.info(f"sound lasted {(length - 1500) / SAMPLE_FS:.2f} s")
    assert changes > 500 and length - 1500 > 0.35 * SAMPLE_FS
    await shout(400)
    changes, _ = await listen(3000)
    assert changes > 100, "no second sound"
