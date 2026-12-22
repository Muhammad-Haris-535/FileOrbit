"""Small, silent Motion JPEG AVI writer. Pillow provides the JPEG encoder."""
import io
import struct


class AVI:
    """Incrementally write one seekable video stream; stay below RIFF's limits."""
    MAX_BYTES = 1_900_000_000

    def __init__(self, stream, width, height, fps=10):
        if not (1 <= width <= 16384 and 1 <= height <= 16384 and 1 <= fps <= 60):
            raise ValueError("Invalid recording dimensions or frame rate.")
        self.stream = stream
        self.size = width, height
        self.fps = fps
        self.frames = []
        self.closed = False
        self.max_frame = 0
        self.write(b"RIFF\0\0\0\0AVI ")
        hdr = self.start_list(b"hdrl")
        self.avih = self.tell() + 8
        self.chunk(b"avih", struct.pack("<14I", round(1_000_000 / fps), 0, 0,
                                        0x10, 0, 0, 1, 0, width, height, 0, 0, 0, 0))
        sl = self.start_list(b"strl")
        self.strh = self.tell() + 8
        self.chunk(b"strh", struct.pack("<4s4sIHHIIIIIIIIhhhh", b"vids", b"MJPG",
                                        0, 0, 0, 0, 1, fps, 0, 0, 0, 0xffffffff,
                                        0, 0, 0, width, height))
        self.chunk(b"strf", struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24,
                                        int.from_bytes(b"MJPG", "little"),
                                        width * height * 3, 0, 0, 0, 0))
        self.finish_list(sl)
        self.finish_list(hdr)
        self.movi = self.start_list(b"movi")

    def write(self, data):
        self.stream.write(data)

    def tell(self):
        return self.stream.tell()

    def patch(self, offset, value):
        end = self.tell()
        self.stream.seek(offset)
        self.write(struct.pack("<I", value))
        self.stream.seek(end)

    def start_list(self, kind):
        offset = self.tell()
        self.write(b"LIST\0\0\0\0" + kind)
        return offset

    def finish_list(self, offset):
        self.patch(offset + 4, self.tell() - offset - 8)

    def chunk(self, name, data):
        self.write(name)
        self.write(struct.pack("<I", len(data)))
        self.write(data)
        if len(data) & 1:
            self.write(b"\0")

    @staticmethod
    def encode(image):
        output = io.BytesIO()
        image.convert("RGB").save(output, "JPEG", quality=81)
        return output.getvalue()

    def add(self, jpeg):
        if self.closed:
            raise ValueError("Recording has already been finalized.")
        if self.tell() + len(jpeg) + 40 + (len(self.frames) + 1) * 16 > self.MAX_BYTES:
            return False
        self.frames.append((self.tell() - (self.movi + 8), len(jpeg)))
        self.max_frame = max(self.max_frame, len(jpeg))
        self.chunk(b"00dc", jpeg)
        return True

    def finish(self):
        if self.closed:
            return len(self.frames)
        self.finish_list(self.movi)
        self.write(b"idx1" + struct.pack("<I", len(self.frames) * 16))
        for offset, size in self.frames:
            self.write(struct.pack("<4sIII", b"00dc", 0x10, offset, size))
        self.patch(4, self.tell() - 8)
        self.patch(self.avih + 4, self.max_frame * self.fps)
        self.patch(self.avih + 16, len(self.frames))
        self.patch(self.avih + 28, self.max_frame)
        self.patch(self.strh + 32, len(self.frames))
        self.patch(self.strh + 36, self.max_frame)
        self.closed = True
        self.stream.flush()
        return len(self.frames)
