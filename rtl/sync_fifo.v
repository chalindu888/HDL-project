`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// sync_fifo : small synchronous FIFO (first-word fall-through).
//   push when full is ignored and sets the sticky 'overflow' flag.
//   Simultaneous push and pop are allowed.
//   Reset: synchronous, active low.
//-----------------------------------------------------------------------------
module sync_fifo #(
    parameter integer WIDTH = 32,
    parameter integer AW    = 2          // depth = 2**AW
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             push,
    input  wire [WIDTH-1:0] din,
    input  wire             pop,
    output wire [WIDTH-1:0] dout,
    output wire             empty,
    output wire             full,
    output reg              overflow
);

    localparam integer DEPTH = 1 << AW;

    reg [WIDTH-1:0] mem [0:DEPTH-1];
    reg [AW-1:0]    rd_ptr;
    reg [AW-1:0]    wr_ptr;
    reg [AW:0]      count;

    assign empty = (count == 0);
    assign full  = (count == DEPTH);
    assign dout  = mem[rd_ptr];

    wire do_pop  = pop & ~empty;
    wire do_push = push & (~full | do_pop);

    always @(posedge clk) begin
        if (do_push) mem[wr_ptr] <= din;
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            rd_ptr   <= {AW{1'b0}};
            wr_ptr   <= {AW{1'b0}};
            count    <= {(AW+1){1'b0}};
            overflow <= 1'b0;
        end else begin
            if (do_push) wr_ptr <= wr_ptr + 1'b1;
            if (do_pop)  rd_ptr <= rd_ptr + 1'b1;
            if (do_push && !do_pop)      count <= count + 1'b1;
            else if (do_pop && !do_push) count <= count - 1'b1;
            if (push && !do_push) overflow <= 1'b1;
        end
    end

endmodule

`default_nettype wire
