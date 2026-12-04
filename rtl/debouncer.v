`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// debouncer
//   2-FF synchronizer followed by a stability counter. The output changes only
//   after the synchronized input has differed from the output for
//   DEBOUNCE_CYCLES consecutive clock cycles.
//
//   Default: 1,000,000 cycles = 10 ms at 100 MHz.
//-----------------------------------------------------------------------------
module debouncer #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000   // must be >= 2
) (
    input  wire clk,
    input  wire rst_n,      // active-low asynchronous reset
    input  wire noisy_in,   // raw, asynchronous button signal
    output reg  clean_out   // synchronized, debounced level
);

    localparam integer CNT_W = $clog2(DEBOUNCE_CYCLES);

    // ASYNC_REG keeps the two synchronizer flip-flops placed together.
    (* ASYNC_REG = "TRUE" *) reg sync_0;
    (* ASYNC_REG = "TRUE" *) reg sync_1;

    reg [CNT_W-1:0] count;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sync_0 <= 1'b0;
            sync_1 <= 1'b0;
        end else begin
            sync_0 <= noisy_in;
            sync_1 <= sync_0;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            count     <= {CNT_W{1'b0}};
            clean_out <= 1'b0;
        end else if (sync_1 == clean_out) begin
            count <= {CNT_W{1'b0}};          // input agrees: nothing pending
        end else if (count == DEBOUNCE_CYCLES - 1) begin
            count     <= {CNT_W{1'b0}};
            clean_out <= sync_1;             // stable long enough: accept it
        end else begin
            count <= count + 1'b1;
        end
    end

endmodule

`default_nettype wire
