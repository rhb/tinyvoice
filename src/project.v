/*
 * Copyright (c) 2026 Ryan
 * SPDX-License-Identifier: Apache-2.0
 *
 * Real-time voice changer: PDM microphone in, 1-bit audio out.
 * clk = 10 MHz, mic clock = 2.5 MHz, internal sample rate = 39.06 kHz.
 */

`default_nettype none

module tt_um_rhb_voice_changer (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  // ---------------------------------------------------------------- switches
  wire       sw_robot  = ui_in[0];
  wire       sw_crush  = ui_in[1];
  wire       sw_wobble = ui_in[2];
  wire       sw_drunk  = ui_in[3];
  wire [1:0] sw_pitch  = ui_in[5:4];
  wire       sw_pure   = ui_in[6];
  wire       sw_edge   = ui_in[7];
  wire       secret    = &ui_in[3:0];
  wire       demo      = secret & sw_pure;    // plays by itself, no mic needed
  wire       ring_on   = sw_robot | sw_wobble | sw_drunk;

  // ---------------------------------------------------------------- timing
  reg [1:0] div;      // clk / 4 makes the mic clock
  reg [5:0] bitcnt;   // 64 mic bits make one sample
  wire bit_tick    = (div == 2'd0);
  wire sample_tick = bit_tick & (bitcnt == 6'd63);

  // The mic drives data for half of each clock period. Capture at the end of
  // that half: just before the rising edge (SEL low), or the falling edge.
  // In demo mode the chip listens to its own output instead, which moves the
  // mouth and exercises the whole input path without a mic.
  reg mic;
  reg audio;
  always @(posedge clk) begin
    if (!rst_n) begin
      div    <= 0;
      bitcnt <= 0;
      mic    <= 0;
    end else begin
      div <= div + 1'b1;
      if (div == (sw_edge ? 2'd3 : 2'd1)) mic <= demo ? audio : uio_in[1];
      if (bit_tick) bitcnt <= bitcnt + 1'b1;
    end
  end

  // ---------------------------------------------------------------- PDM to PCM
  // Second-order CIC decimator, R = 64. Modulo-2^13 wraparound is intended.
  reg [12:0] int1, int2, comb1, comb2;
  wire [12:0] int1_n = int1 + {12'd0, mic};
  wire [12:0] int2_n = int2 + int1_n;
  wire [12:0] d1     = int2_n - comb1;
  wire [12:0] pcm_u  = d1 - comb2;                          // 0 to 4096
  wire signed [13:0] pcm = $signed({1'b0, pcm_u}) - 14'sd2048;

  // Track and remove the mic's DC offset. Without this the ring modulator
  // turns the offset into a loud buzz.
  // A mic pin that stays high gives dc = +2048, so dc_acc must hold 2^19.
  reg signed [20:0] dc_acc;
  wire signed [13:0] dc = {dc_acc[20], dc_acc[20:8]};
  // A mic can need 10 ms from its first clock to good data. Stay silent for
  // 1024 samples (26 ms), then start the DC tracker at the level the mic has.
  // Otherwise the chip thumps (and sets off the secret mode) at power-up.
  reg [13:0] lfo;                      // sample counter, wraps at 2.4 Hz
  reg        warm;
  wire       warm_end = ~warm & (&lfo[9:0]);
  wire signed [13:0] ac = warm ? pcm - dc : 14'sd0;

  // Fixed gain of 8, with saturation to +/-255.
  wire signed [8:0] sat = (ac >  14'sd255) ?  9'sd255 :
                          (ac < -14'sd255) ? -9'sd255 : ac[8:0];

  // ---------------------------------------------------------------- random bits
  reg [15:0] lfsr;
  reg [4:0]  drunk;                    // new random pitch about 10 times a second
  wire [4:0] sweep = lfo[13] ? ~lfo[12:8] : lfo[12:8];

  // ---------------------------------------------------------------- robot voice
  // The carrier is the top bit of a phase accumulator, 4.77 Hz per step.
  reg [12:0] phase;
  wire [4:0] base = (sw_pitch == 2'd0) ? 5'd10 :    //  48 Hz
                    (sw_pitch == 2'd1) ? 5'd6  :    //  29 Hz
                    (sw_pitch == 2'd2) ? 5'd17 :    //  81 Hz
                                         5'd31;     // 148 Hz
  wire [6:0] voice_step = {2'b0, base} + (sw_wobble ? {2'b0, sweep} : 7'd0)
                                       + (sw_drunk  ? {2'b0, drunk} : 7'd0);
  wire [8:0] secret_step;
  wire [8:0] step = secret ? secret_step : {2'b0, voice_step};
  wire carrier = ring_on & phase[12];

  // Multiplying by +1 or -1 is a conditional negate.
  wire signed [8:0] ring = carrier ? -sat : sat;

  // ---------------------------------------------------------------- mouth level
  wire [7:0] mag = sat[8] ? (~sat[7:0] + 8'd1) : sat[7:0];
  reg  [3:0] env;
  wire       loud = env[3] | (&env[2:1]);

  // ---------------------------------------------------------------- secret mode
  // Four sounds. In secret mode the pitch switches pick one and a loud voice
  // sets it off. In demo mode they take turns at random intervals.
  localparam RASPBERRY = 2'd0, BURP = 2'd1, TROMBONE = 2'd2, WHISTLE = 2'd3;
  reg        active, armed;
  reg  [1:0] turn;
  reg  [6:0] left;                     // remaining length, 26 ms per step
  reg  [9:0] pcnt;                     // position in one flap of the lips
  wire [1:0] sound = demo ? turn : sw_pitch;
  wire       go    = demo ? (&lfo & lfsr[0]) : (armed & loud);

  // Raspberry and burp: a slow, uneven train of pulses.
  wire [9:0] period = (sound == BURP)
      ? 10'd440 - {3'd0, left[5:0], 1'b0} + {4'd0, drunk, 1'b0}
      : 10'd560 - {1'b0, left[4:0], 4'd0} + {4'd0, drunk, 1'b0};
  wire signed [8:0] raspberry =
      (pcnt < 10'd56)  ? (lfsr[0] ? 9'sd240 : 9'sd150) :
      (pcnt < 10'd150) ? (lfsr[1] ? -9'sd130 : -9'sd70) : 9'sd0;
  // Each burp pulse rings at about 600 Hz and dies away, like a throat.
  wire [7:0] throat = (pcnt[9:6] == 4'd0) ? 8'd240 :
                      (pcnt[9:6] == 4'd1) ? 8'd170 :
                      (pcnt[9:6] == 4'd2) ? 8'd110 :
                      (pcnt[9:6] == 4'd3) ? 8'd60  : 8'd0;
  wire signed [8:0] burp = pcnt[5] ? -$signed({1'b0, throat})
                                   :  $signed({1'b0, throat});

  // Sad trombone: three short falling notes, then a long one that fades.
  wire [2:0] note = left[6:4];
  wire [8:0] note_step = (note == 3'd5) ? 9'd49 :      // B flat 3
                         (note == 3'd4) ? 9'd46 :      // A 3
                         (note == 3'd3) ? 9'd44 :      // A flat 3
                         9'd41 + {8'd0, lfo[12]};      // G 3, with vibrato
  wire       gap    = (note >= 3'd3) & (left[3:0] == 4'd0);
  wire [2:0] mute   = left[3] ? ~left[2:0] : left[2:0];      // the "wah"
  wire [6:0] width  = 7'd24 + {1'b0, mute, 3'd0} + {2'b0, mute, 2'd0};
  wire [7:0] blow   = gap ? 8'd0 : (note == 3'd0) ? {1'b0, left[3:0], 3'd0}
                                                  : 8'd170;
  wire signed [8:0] trombone = (phase[11:5] >= width) ? 9'sd0 :
                               phase[12] ? -$signed({1'b0, blow})
                                         :  $signed({1'b0, blow});

  // Slide whistle: up from 520 Hz to 1740 Hz and back down.
  wire [8:0] slide = {left[5:0], ~lfo[9:7]};
  wire [8:0] whistle_step = 9'd110 + {1'b0, slide[7:0] ^ {8{slide[8]}}};
  wire signed [8:0] whistle = phase[12] ? -9'sd110 : 9'sd110;

  assign secret_step = (sound == WHISTLE) ? whistle_step : note_step;
  wire signed [8:0] secret_y = !active               ? 9'sd0 :
                               (sound == RASPBERRY)  ? raspberry :
                               (sound == BURP)       ? burp :
                               (sound == TROMBONE)   ? trombone : whistle;

  // ---------------------------------------------------------------- output sample
  reg signed [8:0] y;
  // Drive-thru mode keeps every eighth sample and the top four bits.
  wire signed [8:0] y_next = secret   ? secret_y :
                             sw_crush ? {ring[8:5], 5'b10000} : ring;
  wire take = secret | ~sw_crush | (lfo[2:0] == 3'd0);

  always @(posedge clk) begin
    if (!rst_n) begin
      int1 <= 0; int2 <= 0; comb1 <= 0; comb2 <= 0;
      dc_acc <= 0; warm <= 0;
      lfsr   <= 16'hACE1;
      lfo    <= 0;
      drunk  <= 0;
      phase  <= 0;
      env    <= 0;
      active <= 0; armed <= 0; turn <= 0; left <= 0; pcnt <= 0;
      y      <= 0;
    end else begin
      if (bit_tick) begin
        int1 <= int1_n;
        int2 <= int2_n;
      end
      if (sample_tick) begin
        if (warm_end) warm <= 1'b1;
        comb1  <= int2_n;
        comb2  <= d1;
        if (warm_end)     dc_acc <= {pcm[12:0], 8'd0};
        else              dc_acc <= dc_acc + {{7{ac[13]}}, ac};
        // Mixing in the mic bit makes the sequence depend on the room. Not in
        // demo mode: there the bit is constant in a pause, and the sequence
        // then has short loops that never start a sound.
        lfsr   <= {lfsr[14:0], lfsr[15] ^ lfsr[13] ^ lfsr[12] ^ lfsr[10]
                               ^ (mic & lfsr[7] & ~demo)};
        if (lfsr == 16'd0) lfsr <= 16'hACE1;
        lfo    <= lfo + 1'b1;
        phase  <= phase + {4'd0, step};
        if (&lfo[11:0]) drunk <= lfsr[4:0];

        // Envelope: jump up at once, fall one step every 6.6 ms.
        if (mag[7:4] > env)              env <= mag[7:4];
        else if (&lfo[7:0] && env != 0)  env <= env - 1'b1;

        if (!secret) begin
          active <= 1'b0;
          armed  <= 1'b0;
        end else if (!active) begin
          pcnt <= 0;
          if (env < 4'd4) armed <= 1'b1;
          if (go) begin
            active <= 1'b1;
            armed  <= 1'b0;
            case (sound)
              RASPBERRY: left <= {3'b001, lfsr[8:5]};   // 0.4 to 0.8 s
              BURP:      left <= {3'b010, lfsr[8:5]};   // 0.9 to 1.2 s
              TROMBONE:  left <= 7'd95;                 // 2.5 s
              WHISTLE:   left <= 7'd63;                 // 1.7 s
            endcase
          end
        end else begin
          pcnt <= (pcnt >= period) ? 10'd0 : pcnt + 1'b1;
          if (&lfo[9:0]) begin
            left <= left - 1'b1;
            if (left == 0) begin
              active <= 1'b0;
              turn   <= turn + 1'b1;
            end
          end
        end

        if (take) y <= y_next;
      end
    end
  end

  // ---------------------------------------------------------------- PCM to 1 bit
  // First-order sigma-delta at 2.5 MHz. The carry is the audio bit.
  reg [8:0] sd;
  wire [9:0] sd_n = {1'b0, sd} + {1'b0, ~y[8], y[7:0]};
  always @(posedge clk) begin
    if (!rst_n) begin
      sd    <= 0;
      audio <= 0;
    end else if (bit_tick) begin
      sd    <= sd_n[8:0];
      // Pure mode: the whole voice changer is this one XOR gate.
      audio <= (sw_pure & ~secret) ? (mic ^ carrier) : sd_n[9];
    end
  end

  // ---------------------------------------------------------------- pins
  // Seven-segment mouth: closed, small o, big O. The dot follows the carrier.
  wire open  = |env[3:1];
  reg [6:0] mouth;                     // g f e d c b a
  always @(*) begin
    if (loud)      mouth = 7'b0111111;
    else if (open) mouth = 7'b1011100;
    else           mouth = 7'b1000000;
  end
  assign uo_out  = {carrier, mouth};
  assign uio_out = {audio, 6'd0, div[1]};
  assign uio_oe  = 8'b1000_0001;

  wire _unused = &{ena, uio_in[7:2], uio_in[0], mag[3:0], 1'b0};

endmodule

`default_nettype wire
