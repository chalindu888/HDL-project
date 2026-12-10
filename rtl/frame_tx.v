`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// frame_tx
//   Sends one 6-byte frame A5 TYPE B1 B2 B3 CHK through uart_tx.
//   fr_data = {TYPE, B1, B2, B3}. A frame is accepted on a clock where
//   fr_valid && fr_ready. CHK = TYPE ^ B1 ^ B2 ^ B3.
//   Reset: synchronous, active low.
//-----------------------------------------------------------------------------
module frame_tx (
    input  wire        clk,
    input  wire        rst_n,

    input  wire        fr_valid,
    input  wire [31:0] fr_data,
    output wire        fr_ready,

    output wire        tx_start,
    output reg  [7:0]  tx_data,
    input  wire        tx_ready
);

    reg        busy;
    reg [2:0]  idx;
    reg [31:0] word;

    wire [7:0] chk = word[31:24] ^ word[23:16] ^ word[15:8] ^ word[7:0];

    assign fr_ready = ~busy;
    assign tx_start = busy & tx_ready;

    always @* begin
        case (idx)
            3'd0:    tx_data = 8'hA5;
            3'd1:    tx_data = word[31:24];
            3'd2:    tx_data = word[23:16];
            3'd3:    tx_data = word[15:8];
            3'd4:    tx_data = word[7:0];
            default: tx_data = chk;
        endcase
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            busy <= 1'b0;
            idx  <= 3'd0;
            word <= 32'd0;
        end else if (!busy) begin
            if (fr_valid) begin
                busy <= 1'b1;
                idx  <= 3'd0;
                word <= fr_data;
            end
        end else if (tx_ready) begin
            if (idx == 3'd5) busy <= 1'b0;
            else             idx  <= idx + 3'd1;
        end
    end

endmodule

`default_nettype wire
