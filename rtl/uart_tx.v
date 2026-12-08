`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// uart_tx : 8N1 transmitter, LSB first.
//   tx_ready is high when idle. A byte is accepted on a clock where
//   tx_start && tx_ready. Line idles high.
//   CLKS_PER_BIT = 868 gives 115200 baud at 100 MHz (must be >= 2).
//   Reset: synchronous, active low.
//-----------------------------------------------------------------------------
module uart_tx #(
    parameter integer CLKS_PER_BIT = 868
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tx_start,
    input  wire [7:0] tx_data,
    output wire       tx_ready,
    output reg        txd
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

    localparam integer CNT_W = clog2(CLKS_PER_BIT);

    reg             busy;
    reg [CNT_W-1:0] count;
    reg [3:0]       nbit;     // 0 = start, 1..8 = data, 9 = stop
    reg [9:0]       shreg;    // {stop, data[7:0], start}

    assign tx_ready = ~busy;

    always @(posedge clk) begin
        if (!rst_n) begin
            busy  <= 1'b0;
            count <= {CNT_W{1'b0}};
            nbit  <= 4'd0;
            shreg <= 10'h3FF;
            txd   <= 1'b1;
        end else if (!busy) begin
            txd <= 1'b1;
            if (tx_start) begin
                shreg <= {1'b1, tx_data, 1'b0};
                busy  <= 1'b1;
                count <= {CNT_W{1'b0}};
                nbit  <= 4'd0;
                txd   <= 1'b0;                 // start bit
            end
        end else if (count == CLKS_PER_BIT - 1) begin
            count <= {CNT_W{1'b0}};
            if (nbit == 4'd9) begin
                busy <= 1'b0;                  // stop bit done
                txd  <= 1'b1;
            end else begin
                nbit  <= nbit + 4'd1;
                shreg <= {1'b1, shreg[9:1]};
                txd   <= shreg[1];
            end
        end else begin
            count <= count + 1'b1;
        end
    end

endmodule

`default_nettype wire
