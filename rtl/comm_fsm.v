`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// comm_fsm
//   Menu navigation for the assistive communication device.
//
//   State         UP / DOWN               SELECT    BACK
//   ------------  ----------------------  --------  -----------
//   S_MAIN_MENU   previous/next category  S_CAT     -
//   S_CAT_MENU    previous/next message   S_VIEW    S_MAIN_MENU
//   S_MSG_VIEW    -                       confirm   S_CAT_MENU
//   S_EMERGENCY   previous/next message   -         S_MAIN_MENU
//
//   EMERGENCY button: from ANY state, jump to S_EMERGENCY and show the first
//   emergency message (msg_id 18, "I NEED HELP").
//
//   Inputs are debounced levels; each action fires once, on the rising edge.
//   Simultaneous edges: EMERGENCY > BACK > SELECT > UP > DOWN.
//
//   msg_id = cat_id * 6 + message index  (0..23)
//   Reset  : synchronous, active low.
//-----------------------------------------------------------------------------
module comm_fsm (
    input  wire       clk,
    input  wire       rst_n,             // synchronous, active low

    input  wire       btn_up,
    input  wire       btn_down,
    input  wire       btn_select,
    input  wire       btn_back,
    input  wire       btn_emergency,

    output reg  [1:0] state,
    output reg  [1:0] cat_id,            // 0 BASIC, 1 NEEDS, 2 HEALTH, 3 EMERGENCY
    output wire [4:0] msg_id,            // 0..23
    output reg        msg_confirmed,     // set by SELECT in S_MSG_VIEW
    output wire       emergency_active
);

    // State encoding
    localparam [1:0] S_MAIN_MENU = 2'd0,
                     S_CAT_MENU  = 2'd1,
                     S_MSG_VIEW  = 2'd2,
                     S_EMERGENCY = 2'd3;

    // Category encoding
    localparam [1:0] CAT_BASIC     = 2'd0,
                     CAT_EMERGENCY = 2'd3;

    localparam [2:0] LAST_INDEX = 3'd5;  // 6 messages per category

    reg [2:0] msg_index;                 // position within the category

    //-------------------------------------------------------------------------
    // Rising-edge pulse detection
    //-------------------------------------------------------------------------
    wire [4:0] btn = {btn_emergency, btn_back, btn_select, btn_up, btn_down};
    reg  [4:0] btn_prev;

    always @(posedge clk) begin
        if (!rst_n) btn_prev <= 5'b0;
        else        btn_prev <= btn;
    end

    wire [4:0] rise = btn & ~btn_prev;

    wire emergency_p = rise[4];
    wire back_p      = rise[3];
    wire select_p    = rise[2];
    wire up_p        = rise[1];
    wire down_p      = rise[0];

    // Wrap-around message stepping
    wire [2:0] index_next = (msg_index == LAST_INDEX) ? 3'd0 : msg_index + 3'd1;
    wire [2:0] index_prev = (msg_index == 3'd0) ? LAST_INDEX : msg_index - 3'd1;

    //-------------------------------------------------------------------------
    // State and selection registers
    //-------------------------------------------------------------------------
    always @(posedge clk) begin
        if (!rst_n) begin
            state         <= S_MAIN_MENU;
            cat_id        <= CAT_BASIC;
            msg_index     <= 3'd0;
            msg_confirmed <= 1'b0;
        end else if (emergency_p) begin
            state         <= S_EMERGENCY;
            cat_id        <= CAT_EMERGENCY;
            msg_index     <= 3'd0;
            msg_confirmed <= 1'b0;
        end else begin
            case (state)
                S_MAIN_MENU: begin
                    if (back_p) begin
                        // already at the top level
                    end else if (select_p) begin
                        state <= S_CAT_MENU;
                    end else if (up_p) begin
                        cat_id <= cat_id - 2'd1;       // wraps 0 -> 3
                    end else if (down_p) begin
                        cat_id <= cat_id + 2'd1;       // wraps 3 -> 0
                    end
                end

                S_CAT_MENU: begin
                    if (back_p) begin
                        state     <= S_MAIN_MENU;
                        msg_index <= 3'd0;
                    end else if (select_p) begin
                        state <= S_MSG_VIEW;
                    end else if (up_p) begin
                        msg_index <= index_prev;
                    end else if (down_p) begin
                        msg_index <= index_next;
                    end
                end

                S_MSG_VIEW: begin
                    if (back_p) begin
                        state         <= S_CAT_MENU;
                        msg_confirmed <= 1'b0;
                    end else if (select_p) begin
                        msg_confirmed <= 1'b1;
                    end
                end

                S_EMERGENCY: begin
                    if (back_p) begin
                        state     <= S_MAIN_MENU;
                        cat_id    <= CAT_BASIC;
                        msg_index <= 3'd0;
                    end else if (select_p) begin
                        // no action: the message is already being shown
                    end else if (up_p) begin
                        msg_index <= index_prev;
                    end else if (down_p) begin
                        msg_index <= index_next;
                    end
                end

                default: state <= S_MAIN_MENU;
            endcase
        end
    end

    // cat_id * 6 = cat_id * 4 + cat_id * 2
    assign msg_id = {1'b0, cat_id, 2'b00} + {2'b00, cat_id, 1'b0}
                  + {2'b00, msg_index};

    assign emergency_active = (state == S_EMERGENCY);

endmodule

`default_nettype wire
