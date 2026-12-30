// Runs the chip against a recorded voice.
// stdin:  16-bit mono samples at 39062.5 Hz (64 mic bits each)
// stdout: one byte per mic clock: bit 0 = audio pin, bits 7:1 = mouth segments
// args:   switches  mic-DC-offset (fraction of full scale)
#include "Vtt_um_rhb_voice_changer.h"
#include "verilated.h"
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <vector>

int main(int argc, char **argv) {
  int sw = strtol(argv[1], nullptr, 0);
  double offset = atof(argv[2]);
  std::vector<int16_t> in;
  int16_t s;
  while (fread(&s, 2, 1, stdin) == 1) in.push_back(s);

  Vtt_um_rhb_voice_changer d;
  auto step = [&] { d.clk = 0; d.eval(); d.clk = 1; d.eval(); };
  d.ena = 1; d.ui_in = sw; d.uio_in = 0; d.rst_n = 0;
  for (int i = 0; i < 10; i++) step();
  d.rst_n = 1;

  double i1 = 0, i2 = 0;  // second-order modulator, like the one in the mic
  int bit = 0, last_clk = d.uio_out & 1;
  size_t total = in.size() * 64, n = 0;
  while (n < total) {
    step();
    int c = d.uio_out & 1;
    if (last_clk && !c) {  // the mic presents a new bit after the falling edge
      size_t k = n / 64;
      double f = (n % 64) / 64.0;
      double a = in[k], b = k + 1 < in.size() ? in[k + 1] : a;
      double x = (a + (b - a) * f) / 32768.0 + offset;
      double q = bit ? 1 : -1;
      i1 += x - q;
      i2 += i1 - 2 * q;
      bit = i2 > 0;
      d.uio_in = bit << 1;
      putchar((d.uio_out >> 7 & 1) | (d.uo_out & 0x7f) << 1);
      n++;
    }
    last_clk = c;
  }
}
