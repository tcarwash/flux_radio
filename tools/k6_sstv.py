"""Pictures for the FLUX TNC's ROBOT-36 mode (c/k6/mod/flux_sstv_kiss.h).

prepare() fits any picture to 320x240 and puts the callsign on it, card() draws a plain
callsign card, encode() turns either into the 240 rows the radio sends, and Sender holds the
flow control: bytes from the radio in, bytes for the radio out, no I/O of its own. Receiver
collects the rows of pictures the radio hears, and decode() makes one a picture again.
SPDX-License-Identifier: MIT"""
from __future__ import annotations

import re

from k6_kiss_tnc import KISSDecoder, OK, ProtocolError, decode_control, kiss_frame

MODE_ROBOT36 = 2
SSTV = 0x07                      # Flux command of the radio's progress reports
WIDTH, HEIGHT = 320, 240
STRIDE = WIDTH + WIDTH // 2
AHEAD = 6                        # rows the radio takes from the next one it reports on
SENDING, SENT, STOPPED = 1, 2, 3
HEARING, HEARD, LOST = 4, 5, 6


def callsign(text):
    call = text.strip().upper()
    if not re.fullmatch(r"(?=.*[A-Z])(?=.*\d)[A-Z0-9/-]{3,12}", call):
        raise ValueError(f"not a callsign: {text!r}")
    return call


def _text(image, text, top, size, back=None):
    """white, centered, no wider than the picture; back: a bar behind it"""
    from PIL import ImageDraw, ImageFont
    draw = ImageDraw.Draw(image)
    while size > 10 and draw.textlength(text, font=ImageFont.load_default(size)) > WIDTH - 12:
        size -= 2
    font = ImageFont.load_default(size)
    x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=font)
    if back is not None:
        draw.rectangle((0, top, WIDTH, top + y1 - y0 + 8), fill=back)
    draw.text(((WIDTH - x1 - x0) / 2, top + 4 - y0), text, font=font, fill="white")


def prepare(source, call, stretch=False):
    """a picture file (or PIL image) as 320x240 RGB, centered on black, call across the top"""
    from PIL import Image, ImageOps
    image = source if isinstance(source, Image.Image) else Image.open(source)
    image = ImageOps.exif_transpose(image).convert("RGBA")
    flat = Image.new("RGBA", image.size, "black")
    flat.alpha_composite(image)
    image = flat.convert("RGB")
    if stretch:
        image = image.resize((WIDTH, HEIGHT), Image.LANCZOS)
    else:
        image = ImageOps.pad(image, (WIDTH, HEIGHT), Image.LANCZOS, color="black")
    _text(image, callsign(call), 0, 26, "black")
    return image


def card(call):
    """the same layout as the radio's own SSTV ID card"""
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)
    for i, c in enumerate(("white", "yellow", "cyan", "lime", "magenta", "red", "blue", "black")):
        draw.rectangle((40 * i, 0, 40 * i + 39, 79), fill=c)
    draw.rectangle((0, 80, WIDTH, 175), fill=(0, 0, 128))
    _text(image, callsign(call), 90, 90)
    _text(image, "FLUX SSTV", 188, 36)
    return image


def encode(image):
    """240 rows of 320 Y and 160 chroma: R-Y on even rows, B-Y on odd, over each 2x2 block"""
    from PIL import Image
    if image.size != (WIDTH, HEIGHT):
        raise ValueError("SSTV picture must be 320x240")
    y, cb, cr = image.convert("RGB").convert("YCbCr").split()
    y, half = y.tobytes(), WIDTH // 2
    small = [p.resize((half, HEIGHT // 2), Image.BOX).tobytes() for p in (cr, cb)]
    return [y[r * WIDTH:(r + 1) * WIDTH] + small[r & 1][(r >> 1) * half:((r >> 1) + 1) * half]
            for r in range(HEIGHT)]


def decode(rows):
    """{row number: 320 Y and 160 chroma} as a 320x240 picture; lines not heard are black"""
    from PIL import Image
    y, half = bytearray(WIDTH * HEIGHT), WIDTH // 2
    color = [bytearray(b"\x80" * (half * HEIGHT // 2)) for _ in range(2)]
    for r, row in rows.items():
        if not 0 <= r < HEIGHT or len(row) != STRIDE:
            raise ValueError("invalid SSTV row")
        y[r * WIDTH:(r + 1) * WIDTH] = row[:WIDTH]
        # the outer color samples are blurred with the sync and the porch beside them
        c = row[WIDTH + 1:WIDTH + 2] + row[WIDTH + 1:-1] + row[-2:-1]
        color[r & 1][(r >> 1) * half:((r >> 1) + 1) * half] = c
    cr, cb = (Image.frombytes("L", (half, HEIGHT // 2), bytes(c)).resize((WIDTH, HEIGHT), Image.BILINEAR)
              for c in color)
    return Image.merge("YCbCr", (Image.frombytes("L", (WIDTH, HEIGHT), bytes(y)), cb, cr)).convert("RGB")


class Receiver:
    """Everything the radio says goes to feed(), which returns the pictures that ended with
    it: a list of (rows for decode(), whether the signal lasted to the last line, lines
    without a sync). line is the number of lines of a picture under way, else None."""

    def __init__(self):
        self.rows, self.line = {}, None
        self.decoder = KISSDecoder()

    def feed(self, data):
        done = []
        for frame in self.decoder.feed(data):
            if frame[0] == 0 and len(frame) == 2 + STRIDE and frame[1] < HEIGHT:
                if self.line is not None:
                    self.rows[frame[1]] = frame[2:]
                    self.line = frame[1] + 1
                continue
            reply = decode_control(frame)
            if reply is None or reply["op"] != SSTV or len(reply["payload"]) != 3:
                continue
            state, good, missed = reply["payload"]
            if state == HEARING:
                self.rows, self.line = {}, 0
            elif state in (HEARD, LOST) and self.line is not None:
                rows = {r: row for r, row in self.rows.items() if r < good}
                self.rows, self.line = {}, None
                if rows:
                    done.append((rows, state == HEARD, missed))
        return done


class Sender:
    """One picture. Write start(), then feed() everything the radio says and write what it
    returns, until done. Raises ProtocolError if the radio refuses or stops."""

    def __init__(self, rows):
        if len(rows) != HEIGHT or any(len(r) != STRIDE for r in rows):
            raise ValueError("invalid SSTV picture")
        self.rows, self.sent, self.next = rows, 0, 0
        self.missed, self.done = 0, False
        self.decoder = KISSDecoder()

    def start(self):
        end = min(HEIGHT, self.next + AHEAD)
        out = b"".join(kiss_frame(0, bytes([r]) + self.rows[r]) for r in range(self.sent, end))
        self.sent = max(self.sent, end)
        return out

    def feed(self, data):
        out = b""
        for frame in self.decoder.feed(data):
            if frame[0] == 0:
                raise ProtocolError("not sent: the radio is receiving a picture")
            reply = decode_control(frame)
            if reply is None:
                continue
            if reply["op"] == 0:
                why = {4: "channel busy, or not a TX band", 7: "radio refused to transmit"}
                raise ProtocolError("not sent: " + why.get(reply["status"], f"error {reply['status']}"))
            if reply["op"] != SSTV or reply["status"] != OK or len(reply["payload"]) != 3:
                continue
            if reply["payload"][0] >= HEARING:
                continue                 # about a picture it heard
            state, self.next, self.missed = reply["payload"]
            if state == STOPPED:
                raise ProtocolError(f"stopped at line {self.next} of {HEIGHT}")
            if state == SENT:
                self.done = True
            else:
                out += self.start()
        return out
