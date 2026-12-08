`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// uart_rx : 8N1 receiver, LSB first.
//   2-FF synchronizer, start bit re-checked at mid-bit (false starts are
//   dropped), data sampled at mid-bit, stop bit checked.
//   rx_valid  : one-clock pulse with rx_data when the stop bit is 1
//   rx_ferr   : one-clock pulse when the stop bit is 0 (framing error). The
//               receiver then waits for the line to return high.
//   CLKS_PER_BIT = 868 gives 115200 baud at 100 MHz (must be >= 4).
//   Reset: synchronous, active low.
//-----------------------------------------------------------------------------
module uart_rx #(
    parameter integer CLKS_PER_BIT = 868
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       rxd,
    output reg  [7:0] rx_data,
    output reg        rx_valid,
    output reg        rx_ferr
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
    localparam integer HALF  = CLKS_PER_BIT / 2;

    localparam [2:0] S_IDLE  = 3'd0,
                     S_START = 3'd1,
                     S_DATA  = 3'd2,
                     S_STOP  = 3'd3,
                     S_BREAK = 3'd4;

    (* ASYNC_REG = "TRUE" *) reg sync_0;
    (* ASYNC_REG = "TRUE" *) reg sync_1;

    reg [2:0]       state;
    reg [CNT_W-1:0] count;
    reg [2:0]       nbit;
    reg [7:0]       shreg;

    always @(posedge clk) begin
        if (!rst_n) begin
            sync_0 <= 1'b1;
            sync_1 <= 1'b1;
        end else begin
            sync_0 <= rxd;
            sync_1 <= sync_0;
        end
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            state    <= S_IDLE;
            count    <= {CNT_W{1'b0}};
            nbit     <= 3'd0;
            shreg    <= 8'd0;
            rx_data  <= 8'd0;
            rx_valid <= 1'b0;
            rx_ferr  <= 1'b0;
        end else begin
            rx_valid <= 1'b0;
            rx_ferr  <= 1'b0;

            case (state)
                S_IDLE: begin
                    count <= {CNT_W{1'b0}};
                    if (!sync_1) state <= S_START;
                end

                S_START: begin
                    if (count == HALF - 1) begin
                        count <= {CNT_W{1'b0}};
                        nbit  <= 3'd0;
                        state <= sync_1 ? S_IDLE : S_DATA;   // false start?
                    end else begin
                        count <= count + 1'b1;
                    end
                end

                S_DATA: begin
                    if (count == CLKS_PER_BIT - 1) begin
                        count <= {CNT_W{1'b0}};
                        shreg <= {sync_1, shreg[7:1]};
                        if (nbit == 3'd7) state <= S_STOP;
                        else              nbit  <= nbit + 3'd1;
                    end else begin
                        count <= count + 1'b1;
                    end
                end

                S_STOP: begin
                    if (count == CLKS_PER_BIT - 1) begin
                        count <= {CNT_W{1'b0}};
                        if (sync_1) begin
                            rx_data  <= shreg;
                            rx_valid <= 1'b1;
                            state    <= S_IDLE;
                        end else begin
                            rx_ferr  <= 1'b1;
                            state    <= S_BREAK;
                        end
                    end else begin
                        count <= count + 1'b1;
                    end
                end

                S_BREAK: begin
                    if (sync_1) state <= S_IDLE;
                end

                default: state <= S_IDLE;
            endcase
        end
    end

endmodule

`default_nettype wire
