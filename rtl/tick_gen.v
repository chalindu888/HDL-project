`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// tick_gen
//   One-clock pulse every CLKS_PER_TICK clocks: the 10 ms time base of the
//   scan engine, switch classifier, heartbeat and host-mode timeout.
//
//   Default: 1,000,000 clocks = 10 ms at 100 MHz. Must be >= 2.
//   Reset  : synchronous, active low.
//-----------------------------------------------------------------------------
module tick_gen #(
    parameter integer CLKS_PER_TICK = 1_000_000
) (
    input  wire clk,
    input  wire rst_n,
    output reg  tick
);

    function integer clog2;
        input integer value;
        integer v;
        begin
            v = value - 1;
            for (clog2 = 0; v > 0; clog2 = clog2 + 1)
                v = v >> 1;
        end
    endfunction

    localparam integer CNT_W = clog2(CLKS_PER_TICK);

    reg [CNT_W-1:0] count;

    always @(posedge clk) begin
        if (!rst_n) begin
            count <= {CNT_W{1'b0}};
            tick  <= 1'b0;
        end else if (count == CLKS_PER_TICK - 1) begin
            count <= {CNT_W{1'b0}};
            tick  <= 1'b1;
        end else begin
            count <= count + 1'b1;
            tick  <= 1'b0;
        end
    end

endmodule

`default_nettype wire
