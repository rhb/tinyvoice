# SPDX-FileCopyrightText: © 2026 Ryan
# SPDX-License-Identifier: Apache-2.0

import math

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

ROBOT, DRIVE_THRU, PURE, MIC_EDGE = 0x01, 0x02, 0x40, 0x80
SECRET = 0x0F
MIC_FS = 2_500_000


async def start(dut, switches):
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())  # 10 MHz
    dut.ena.value = 1
    dut.ui_in.value = switches
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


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
    await start(dut, 0)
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
