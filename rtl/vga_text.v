`timescale 1ns / 1ps
`default_nettype none
//-----------------------------------------------------------------------------
// vga_text : the board's menu on a VGA monitor, in the style of the frontend
//
//   The screen is a grid of 40 x 15 character cells (16 x 32 pixels each).
//     row 0        header: logo, product name, who is in control
//     row 2        what to do now
//     rows 4..5    large card: the highlighted or chosen item
//     rows 7..12   every choice of this level, highlighted one marked
//
//   Highlight is yellow, green once a message is confirmed. The screen turns
//   red in the emergency state. In host mode the PC shows the pages, so the
//   list is empty and the card says so.
//   The monitor must see rgb, hsync and vsync with the same delay (2 clocks).
//-----------------------------------------------------------------------------
module vga_text (
    input  wire         clk,
    input  wire         rst_n,

    input  wire [1:0]   state,
    input  wire [1:0]   cat_id,
    input  wire [4:0]   msg_id,
    input  wire         msg_confirmed,
    input  wire [127:0] msg_text,      // 16 ASCII characters, space padded
    input  wire         host_mode,
    input  wire         host_emergency,

    output reg  [11:0]  rgb,           // {R, G, B}
    output reg          hsync,
    output reg          vsync
);

    localparam [1:0] S_MAIN_MENU = 2'd0,
                     S_CAT_MENU  = 2'd1,
                     S_MSG_VIEW  = 2'd2,
                     S_EMERGENCY = 2'd3;

    // Colours taken from the frontend theme (frontend/src/styles/tokens.css)
    localparam [11:0] BLACK    = 12'h000,
                      BG       = 12'h011,
                      SURFACE  = 12'h123,
                      BORDER   = 12'h567,
                      TEXT     = 12'hFFF,
                      MUTED    = 12'hABC,
                      SCAN     = 12'hFD0,
                      SPEAK    = 12'h063,
                      DANGER   = 12'hB01,
                      DANGER2  = 12'h401,
                      LOGO     = 12'h53E;

    localparam [7:0] G_RIGHT = 8'd4;            // arrow glyph in font_rom

    wire [9:0] px, py;
    wire       video_on, hs_raw, vs_raw;

    vga_sync u_vga_sync (
        .clk      (clk),
        .rst_n    (rst_n),
        .px       (px),
        .py       (py),
        .video_on (video_on),
        .hsync    (hs_raw),
        .vsync    (vs_raw)
    );

    wire alarm     = host_mode ? host_emergency : (state == S_EMERGENCY);
    wire confirmed = !host_mode && (state == S_MSG_VIEW) && msg_confirmed;

    //-------------------------------------------------------------------------
    // The list: categories in the main menu, otherwise six messages
    //-------------------------------------------------------------------------
    wire [3:0] row    = py[8:5];                  // 0..14 while visible
    wire [2:0] item   = row - 4'd7;               // list row, 0..5
    wire [4:0] first  = {1'b0, cat_id, 2'b00} + {2'b00, cat_id, 1'b0};
    wire [4:0] offset = msg_id - first;           // highlighted message
    wire [2:0] selected = (state == S_MAIN_MENU) ? {1'b0, cat_id}
                                                 : offset[2:0];

    wire in_list_rows = (py >= 10'd224) && (py < 10'd416);
    wire item_used    = !host_mode && in_list_rows &&
                        ((state != S_MAIN_MENU) || (item < 3'd4));
    wire item_sel     = item_used && (item == selected);

    wire [127:0] item_msg;

    message_mem u_list_mem (
        .msg_id        (first + {2'b00, item}),
        .category_id   (),
        .cat_name_code (),
        .msg_text      (item_msg),
        .is_emergency  (),
        .msg_valid     ()
    );

    function [127:0] category_name;
        input [1:0] id;
        case (id)
            2'd0:    category_name = "BASIC           ";
            2'd1:    category_name = "NEEDS           ";
            2'd2:    category_name = "HEALTH          ";
            default: category_name = "EMERGENCY       ";
        endcase
    endfunction

    wire [127:0] item_str = !item_used ? {16{8'h20}}
                          : (state == S_MAIN_MENU) ? category_name(item[1:0])
                          : item_msg;

    // One list row, centred: marker in column 10, text in columns 12..27
    wire [319:0] list_row = {{10{8'h20}}, item_sel ? G_RIGHT : 8'h20, 8'h20,
                             item_str, {12{8'h20}}};

    //-------------------------------------------------------------------------
    // Text of the current character row (40 characters)
    //-------------------------------------------------------------------------
    reg [319:0] row_next;
    reg [11:0]  color_next;

    always @* begin
        row_next   = {40{8'h20}};
        color_next = TEXT;
        case (row)
            4'd0:
                row_next = host_mode
                    ? " IC  INTELLICOMM 2.0        PC CONTROL  "
                    : " IC  INTELLICOMM 2.0        BOARD MODE  ";
            4'd2: begin
                color_next = alarm ? TEXT : MUTED;
                if (host_mode)
                    row_next = "          THE PC IS IN CONTROL          ";
                else case (state)
                    S_MAIN_MENU: row_next = "           CHOOSE A CATEGORY            ";
                    S_CAT_MENU:  row_next = "            CHOOSE A MESSAGE            ";
                    S_MSG_VIEW:  row_next = msg_confirmed
                                     ? "           MESSAGE CONFIRMED            "
                                     : "          PRESS OK TO CONFIRM           ";
                    default:     row_next = "             EMERGENCY HELP             ";
                endcase
            end
            4'd7, 4'd8, 4'd9, 4'd10, 4'd11, 4'd12:
                row_next = list_row;
            default: ;
        endcase
    end

    reg [319:0] row_str;
    reg [11:0]  row_color;

    always @(posedge clk) begin
        row_str   <= row_next;
        row_color <= color_next;
    end

    //-------------------------------------------------------------------------
    // The large card (rows 4..5), centred
    //-------------------------------------------------------------------------
    reg [127:0] big_str;

    always @(posedge clk) begin
        if (host_mode)
            big_str <= host_emergency ? "EMERGENCY       " : "SEE PC SCREEN   ";
        else if (state == S_MAIN_MENU)
            big_str <= category_name(cat_id);
        else
            big_str <= msg_text;
    end

    reg [4:0] len_next;
    reg [4:0] big_len;
    integer   k;

    always @* begin
        len_next = 5'd0;
        for (k = 0; k < 16; k = k + 1)
            if (big_str[127 - 8*k -: 8] != 8'h20)
                len_next = k[4:0] + 5'd1;
    end

    always @(posedge clk) big_len <= len_next;

    wire [9:0] x_start = 10'd320 - {1'b0, big_len, 4'b0000};
    wire [9:0] x_end   = 10'd320 + {1'b0, big_len, 4'b0000};
    wire [9:0] big_dx  = px - x_start;
    wire [9:0] big_dy  = py - 10'd128;
    wire       in_big  = (py >= 10'd128) && (py < 10'd192);

    //-------------------------------------------------------------------------
    // Which panel is the beam in?
    //-------------------------------------------------------------------------
    // Rows of the list leave a small gap above and below
    wire row_gap = (py[4:0] < 5'd2) || (py[4:0] > 5'd29);
    wire in_list = item_used && !row_gap && (px >= 10'd112) && (px < 10'd528);

    wire card      = (py >= 10'd130) && (py < 10'd190) &&
                     (px >= 10'd16) && (px < 10'd624);
    wire card_edge = card && ((py < 10'd133) || (py >= 10'd187) ||
                              (px < 10'd19) || (px >= 10'd621));

    //-------------------------------------------------------------------------
    // Pipeline stage 1: character under the beam and panel flags
    //-------------------------------------------------------------------------
    wire [5:0] column = px[9:4];                   // 0..39 while visible

    reg [7:0]  s1_char;
    reg [2:0]  s1_row, s1_col;
    reg [11:0] s1_color;
    reg        s1_header, s1_logo, s1_big, s1_text, s1_card, s1_edge;
    reg        s1_list, s1_list_sel;
    reg        s1_video, s1_hs, s1_vs;

    always @(posedge clk) begin
        if (in_big) begin
            s1_char <= big_str[127 - 8*big_dx[8:5] -: 8];
            s1_row  <= big_dy[5:3];
            s1_col  <= big_dx[4:2];
            s1_text <= (px >= x_start) && (px < x_end);
        end else begin
            s1_char <= row_str[319 - 8*column -: 8];
            s1_row  <= py[4:2];
            s1_col  <= px[3:1];
            s1_text <= 1'b1;
        end
        s1_color    <= row_color;
        s1_header   <= (py < 10'd32);
        s1_logo     <= (px >= 10'd12) && (px < 10'd52) &&
                       (py >= 10'd2) && (py < 10'd30);
        s1_big      <= in_big;
        s1_card     <= card;
        s1_edge     <= card_edge;
        s1_list     <= in_list;
        s1_list_sel <= in_list && item_sel;
        s1_video    <= video_on;
        s1_hs       <= hs_raw;
        s1_vs       <= vs_raw;
    end

    //-------------------------------------------------------------------------
    // Pipeline stage 2: font lookup and colour
    //-------------------------------------------------------------------------
    wire font_pixel;

    font_rom u_font_rom (
        .char_code (s1_char),
        .row       (s1_row),
        .col       (s1_col),
        .pixel     (font_pixel)
    );

    reg [11:0] back_color;
    reg [11:0] ink_color;

    always @* begin
        ink_color  = s1_big ? TEXT : s1_color;
        back_color = alarm ? DANGER2 : BG;

        if (s1_header) begin
            back_color = s1_logo ? LOGO : SURFACE;
            ink_color  = TEXT;
        end else if (s1_card) begin
            back_color = s1_edge   ? (alarm ? TEXT : BORDER)
                       : alarm     ? DANGER
                       : confirmed ? SPEAK : SURFACE;
        end else if (s1_list_sel) begin
            back_color = alarm ? TEXT : confirmed ? SPEAK : SCAN;
            ink_color  = alarm ? DANGER : confirmed ? TEXT : BLACK;
        end else if (s1_list) begin
            back_color = alarm ? DANGER : SURFACE;
            ink_color  = TEXT;
        end
    end

    always @(posedge clk) begin
        if (!s1_video)                  rgb <= BLACK;   // required in blanking
        else if (s1_text && font_pixel) rgb <= ink_color;
        else                            rgb <= back_color;
        hsync <= s1_hs;
        vsync <= s1_vs;
    end

endmodule

`default_nettype wire
