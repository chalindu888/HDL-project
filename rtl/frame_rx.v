`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// frame_rx
//   Byte stream -> validated 6-byte PC frames (protocol v2 §2).
//     A5 TYPE B1 B2 B3 CHK,   CHK = TYPE ^ B1 ^ B2 ^ B3
//   Only PC->FPGA types 0x81..0x8A are accepted.
//
//   Resync: a sliding window of the last 6 bytes. A frame is accepted when
//   the window starts with A5, has a known TYPE and a correct CHK; the window
//   is then emptied. After a bad frame the receiver therefore locks onto the
//   next A5 that starts a valid frame. A UART framing error empties the
//   window.
//
//   f_valid: one-clock pulse with f_type/f_b1/f_b2/f_b3.
//   Reset  : synchronous, active low.
//-----------------------------------------------------------------------------
module frame_rx (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       rx_valid,
    input  wire [7:0] rx_data,
    input  wire       rx_ferr,

    output reg        f_valid,
    output reg  [7:0] f_type,
    output reg  [7:0] f_b1,
    output reg  [7:0] f_b2,
    output reg  [7:0] f_b3
);

    // w0 = oldest of the 5 stored bytes
    reg [7:0] w0, w1, w2, w3, w4;
    reg [2:0] fill;          // number of stored bytes (0..5)

    wire known = (w1 >= 8'h81) && (w1 <= 8'h8A);
    wire match = (fill == 3'd5) && (w0 == 8'hA5) && known
               && ((w1 ^ w2 ^ w3 ^ w4) == rx_data);

    always @(posedge clk) begin
        if (!rst_n) begin
            w0 <= 8'd0; w1 <= 8'd0; w2 <= 8'd0; w3 <= 8'd0; w4 <= 8'd0;
            fill    <= 3'd0;
            f_valid <= 1'b0;
            f_type  <= 8'd0;
            f_b1    <= 8'd0;
            f_b2    <= 8'd0;
            f_b3    <= 8'd0;
        end else begin
            f_valid <= 1'b0;
            if (rx_ferr) begin
                fill <= 3'd0;
            end else if (rx_valid) begin
                if (match) begin
                    f_valid <= 1'b1;
                    f_type  <= w1;
                    f_b1    <= w2;
                    f_b2    <= w3;
                    f_b3    <= w4;
                    fill    <= 3'd0;
                end else begin
                    w0 <= w1; w1 <= w2; w2 <= w3; w3 <= w4; w4 <= rx_data;
                    if (fill != 3'd5) fill <= fill + 3'd1;
                end
            end
        end
    end

endmodule

`default_nettype wire
