`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// debouncer
//   2-FF synchronizer followed by a stability counter. clean_btn changes only
//   after the synchronized input has differed from it for DEBOUNCE_CYCLES
//   consecutive clock cycles.
//
//   Default: 1,000,000 cycles = 10 ms at 100 MHz.
//   Reset  : synchronous, active low.
//-----------------------------------------------------------------------------
module debouncer #(
    parameter integer DEBOUNCE_CYCLES = 1_000_000   // must be >= 2
) (
    input  wire clk,
    input  wire rst_n,      // synchronous, active low
    input  wire noisy_btn,  // raw, asynchronous button signal
    output reg  clean_btn   // synchronized, debounced level
);

    // Counter width (constant function: Verilog-2001 has no $clog2)
    function integer clog2;
        input integer value;
        integer v;
        begin
            v = value - 1;
            for (clog2 = 0; v > 0; clog2 = clog2 + 1)
                v = v >> 1;
        end
    endfunction

    localparam integer CNT_W = clog2(DEBOUNCE_CYCLES);

    // ASYNC_REG keeps the two synchronizer flip-flops placed together.
    // (A standard attribute; other tools ignore it.)
    (* ASYNC_REG = "TRUE" *) reg sync_0;
    (* ASYNC_REG = "TRUE" *) reg sync_1;

    reg [CNT_W-1:0] count;

    always @(posedge clk) begin
        if (!rst_n) begin
            sync_0 <= 1'b0;
            sync_1 <= 1'b0;
        end else begin
            sync_0 <= noisy_btn;
            sync_1 <= sync_0;
        end
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            count     <= {CNT_W{1'b0}};
            clean_btn <= 1'b0;
        end else if (sync_1 == clean_btn) begin
            count <= {CNT_W{1'b0}};          // input agrees: nothing pending
        end else if (count == DEBOUNCE_CYCLES - 1) begin
            count     <= {CNT_W{1'b0}};
            clean_btn <= sync_1;             // stable long enough: accept it
        end else begin
            count <= count + 1'b1;
        end
    end

endmodule

`default_nettype wire
