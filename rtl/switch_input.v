`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// switch_input
//   Classifies presses of the single accessibility switch (protocol v2 §3).
//
//   sw is the debounced, active-high switch level. The hold time is counted
//   in ticks (10 ms) while the switch is down, saturating at 0xFFFF.
//
//   Events (ev_valid is a one-clock pulse, ev_code says which, ev_held is the
//   hold time in ticks at the moment of the event):
//     1 down         rising edge of sw (ev_held = 0)
//     2 short        release with accept <= held < long
//     3 long         release with long   <= held < very_long
//     4 very_long    fires WHILE HELD when held reaches very_long; the rest
//                    of that press (including its release) is ignored
//     5 rejected     release with held < accept
//     6 long_reached fires while held when held reaches long (UI feedback)
//
//   Thresholds (runtime registers):
//     accept_t : 10 ms units   (accept ticks  = accept_t)
//     long_t   : 100 ms units  (long ticks    = long_t  * 10)
//     vlong_t  : 100 ms units  (vlong ticks   = vlong_t * 10)
//
//   Reset: synchronous, active low.
//-----------------------------------------------------------------------------
module switch_input (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        tick,
    input  wire        sw,

    input  wire [5:0]  accept_t,
    input  wire [4:0]  long_t,
    input  wire [6:0]  vlong_t,

    output reg         ev_valid,
    output reg  [2:0]  ev_code,
    output reg  [15:0] ev_held
);

    localparam [2:0] EV_DOWN     = 3'd1,
                     EV_SHORT    = 3'd2,
                     EV_LONG     = 3'd3,
                     EV_VLONG    = 3'd4,
                     EV_REJECTED = 3'd5,
                     EV_LONG_REACHED = 3'd6;

    // x10 = x8 + x2
    wire [15:0] long_ticks  = {8'd0, long_t, 3'b000}  + {10'd0, long_t, 1'b0};
    wire [15:0] vlong_ticks = {6'd0, vlong_t, 3'b000} + {8'd0, vlong_t, 1'b0};
    wire [15:0] acc_ticks   = {10'd0, accept_t};

    reg        sw_d;      // previous level
    reg [15:0] held;      // ticks held so far
    reg        vfired;    // very long already fired for this press

    wire        rise   = sw & ~sw_d;
    wire        fall   = ~sw & sw_d;
    wire [15:0] held_n = (held == 16'hFFFF) ? held : held + 16'd1;

    always @(posedge clk) begin
        if (!rst_n) begin
            sw_d     <= 1'b0;
            held     <= 16'd0;
            vfired   <= 1'b0;
            ev_valid <= 1'b0;
            ev_code  <= 3'd0;
            ev_held  <= 16'd0;
        end else begin
            sw_d     <= sw;
            ev_valid <= 1'b0;

            if (rise) begin
                held     <= 16'd0;
                vfired   <= 1'b0;
                ev_valid <= 1'b1;
                ev_code  <= EV_DOWN;
                ev_held  <= 16'd0;
            end else if (fall) begin
                if (!vfired) begin
                    ev_valid <= 1'b1;
                    ev_held  <= held;
                    if (held < acc_ticks)
                        ev_code <= EV_REJECTED;
                    else if (held < long_ticks)
                        ev_code <= EV_SHORT;
                    else
                        ev_code <= EV_LONG;
                end
            end else if (sw && tick) begin
                held <= held_n;
                if (!vfired) begin
                    if (held_n >= vlong_ticks) begin
                        vfired   <= 1'b1;
                        ev_valid <= 1'b1;
                        ev_code  <= EV_VLONG;
                        ev_held  <= held_n;
                    end else if (held_n == long_ticks) begin
                        ev_valid <= 1'b1;
                        ev_code  <= EV_LONG_REACHED;
                        ev_held  <= held_n;
                    end
                end
            end
        end
    end

endmodule

`default_nettype wire
