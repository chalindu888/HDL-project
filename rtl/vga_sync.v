`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// vga_sync : 640x480 @ ~60 Hz timing from a 100 MHz clock
//
//   One pixel lasts 4 clock cycles (25 MHz pixel rate).
//   Horizontal: 640 visible + 16 front + 96 sync + 48 back = 800
//   Vertical  : 480 visible + 10 front +  2 sync + 33 back = 525
//   HSYNC and VSYNC are active low.
//   Reset     : synchronous, active low.
//-----------------------------------------------------------------------------
module vga_sync (
    input  wire       clk,
    input  wire       rst_n,
    output reg  [9:0] px,          // 0..799, visible below 640
    output reg  [9:0] py,          // 0..524, visible below 480
    output wire       video_on,
    output wire       hsync,
    output wire       vsync
);

    reg [1:0] phase;
    wire      pixel_tick = (phase == 2'd3);

    always @(posedge clk) begin
        if (!rst_n) begin
            phase <= 2'd0;
            px    <= 10'd0;
            py    <= 10'd0;
        end else begin
            phase <= phase + 2'd1;
            if (pixel_tick) begin
                if (px == 10'd799) begin
                    px <= 10'd0;
                    py <= (py == 10'd524) ? 10'd0 : py + 10'd1;
                end else begin
                    px <= px + 10'd1;
                end
            end
        end
    end

    assign video_on = (px < 10'd640) && (py < 10'd480);
    assign hsync    = ~((px >= 10'd656) && (px < 10'd752));
    assign vsync    = ~((py >= 10'd490) && (py < 10'd492));

endmodule

`default_nettype wire
