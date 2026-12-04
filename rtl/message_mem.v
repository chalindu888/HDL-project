`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// message_mem
//   Combinational ROM of 24 predefined assistive messages.
//
//   msg_id   category     category_id  cat_name_code
//    0..5    BASIC        0            "BASC"
//    6..11   NEEDS        1            "NEED"
//   12..17   HEALTH       2            "HLTH"
//   18..23   EMERGENCY    3            "EMRG"
//
//   msg_text     : 16 ASCII characters, first character in bits [127:120].
//                  Every literal is padded to exactly 16 characters.
//   is_emergency : high for the EMERGENCY category (msg_id 18..23).
//   msg_valid    : low for msg_id 24..31 (blank text, other outputs zero).
//-----------------------------------------------------------------------------
module message_mem (
    input  wire [4:0]   msg_id,
    output reg  [1:0]   category_id,
    output reg  [31:0]  cat_name_code,
    output reg  [127:0] msg_text,
    output reg          is_emergency,
    output reg          msg_valid
);

    // Message text
    always @* begin
        case (msg_id)
            // BASIC
            5'd0:    msg_text = "YES             ";
            5'd1:    msg_text = "NO              ";
            5'd2:    msg_text = "THANK YOU       ";
            5'd3:    msg_text = "PLEASE          ";
            5'd4:    msg_text = "WAIT            ";
            5'd5:    msg_text = "HELLO           ";
            // NEEDS
            5'd6:    msg_text = "WATER           ";
            5'd7:    msg_text = "FOOD            ";
            5'd8:    msg_text = "TOILET          ";
            5'd9:    msg_text = "REST            ";
            5'd10:   msg_text = "TOO HOT         ";
            5'd11:   msg_text = "TOO COLD        ";
            // HEALTH
            5'd12:   msg_text = "MEDICINE        ";
            5'd13:   msg_text = "PAIN            ";
            5'd14:   msg_text = "SEVERE PAIN     ";
            5'd15:   msg_text = "CALL DOCTOR     ";
            5'd16:   msg_text = "I FEEL SICK     ";
            5'd17:   msg_text = "I FEEL DIZZY    ";
            // EMERGENCY (18 is shown first on an emergency press)
            5'd18:   msg_text = "I NEED HELP     ";
            5'd19:   msg_text = "HELP            ";
            5'd20:   msg_text = "CALL FAMILY     ";
            5'd21:   msg_text = "CANNOT BREATHE  ";
            5'd22:   msg_text = "CHEST PAIN      ";
            5'd23:   msg_text = "I HAVE FALLEN   ";
            default: msg_text = "                ";
        endcase
    end

    // Category information (defaults first, so no latches)
    always @* begin
        category_id   = 2'd0;
        cat_name_code = "    ";
        is_emergency  = 1'b0;
        msg_valid     = 1'b1;

        if (msg_id < 5'd6) begin
            category_id   = 2'd0;
            cat_name_code = "BASC";
        end else if (msg_id < 5'd12) begin
            category_id   = 2'd1;
            cat_name_code = "NEED";
        end else if (msg_id < 5'd18) begin
            category_id   = 2'd2;
            cat_name_code = "HLTH";
        end else if (msg_id < 5'd24) begin
            category_id   = 2'd3;
            cat_name_code = "EMRG";
            is_emergency  = 1'b1;
        end else begin
            msg_valid = 1'b0;
        end
    end

endmodule

`default_nettype wire
