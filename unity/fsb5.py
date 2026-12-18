"""Write and read the FMOD sound banks (FSB5) that hold Unity audio clips.

Master Duel's music is Vorbis inside FSB5, but FMOD's Vorbis banks leave out
the codec setup header and look it up in a table built into FMOD, so new
Vorbis banks need FMOD's own encoder. Banks of 16-bit PCM need no codec data
and play through the same FMOD runtime, so replacements are written as PCM.
"""

import struct

MAGIC = b"FSB5"
HEADER = struct.Struct("<4sIIIIII")
# Version 1 headers are 0x3C bytes, version 0 headers 0x40.
HEADER_SIZES = {0: 0x40, 1: 0x3C}
FREQUENCIES = {
    8000: 1,
    11000: 2,
    11025: 3,
    16000: 4,
    22050: 5,
    24000: 6,
    32000: 7,
    44100: 8,
    48000: 9,
}
CHANNELS = {1: 0, 2: 1, 6: 2, 8: 3}
CHUNK_LOOP = 3
FORMAT_PCM16 = 2
FORMAT_VORBIS = 15
MAX_SAMPLES = (1 << 30) - 1


def build_pcm16(pcm: bytes, sample_rate: int, channels: int, loop=None) -> bytes:
    """Build a one-sound FSB5 bank from interleaved little-endian 16-bit PCM.

    Args:
        pcm: Interleaved samples.
        sample_rate: One of the rates FSB5 stores in its sample header.
        channels: 1, 2, 6 or 8.
        loop: Optional (start, end) sample frames, end inclusive, as the
            game's own banks store them.

    Returns:
        The bank, ready to be stored as an AudioClip resource.
    """
    if sample_rate not in FREQUENCIES:
        raise ValueError(f"Unsupported sample rate {sample_rate}")
    if channels not in CHANNELS:
        raise ValueError(f"Unsupported channel count {channels}")
    frame_size = 2 * channels
    if len(pcm) % frame_size:
        raise ValueError("PCM data does not hold whole sample frames")
    frames = len(pcm) // frame_size
    if not 0 < frames <= MAX_SAMPLES:
        raise ValueError("Audio is empty or too long")

    chunks = b""
    if loop is not None:
        start, end = loop
        if not 0 <= start < end < frames:
            raise ValueError("Loop points must be inside the audio")
        chunks = struct.pack("<I", (CHUNK_LOOP << 25) | (8 << 1))
        chunks += struct.pack("<II", start, end)

    sample_header = struct.pack(
        "<Q",
        int(bool(chunks))
        | (FREQUENCIES[sample_rate] << 1)
        | (CHANNELS[channels] << 5)
        | (frames << 34),  # data offset (bits 7-33) is 0 for the only sound
    )
    header = HEADER.pack(MAGIC, 1, 1, len(sample_header + chunks), 0, len(pcm), 2)
    padding = b"\0" * (HEADER_SIZES[1] - HEADER.size)
    return header + padding + sample_header + chunks + pcm


def read_header(data: bytes) -> dict:
    """Read the format, length and loop points of a bank's first sound."""
    if len(data) < HEADER.size or data[:4] != MAGIC:
        raise ValueError("Not an FSB5 sound bank")
    _, version, sounds, sample_headers, _, _, mode = HEADER.unpack_from(data)
    if version not in HEADER_SIZES or sounds < 1:
        raise ValueError("Unsupported FSB5 sound bank")
    offset = HEADER_SIZES[version]
    if len(data) < offset + sample_headers:
        raise ValueError("Truncated FSB5 header")
    (sample,) = struct.unpack_from("<Q", data, offset)
    offset += 8
    rates = {code: rate for rate, code in FREQUENCIES.items()}
    channels = {code: count for count, code in CHANNELS.items()}
    info = {
        "format": mode,
        "sample_rate": rates.get((sample >> 1) & 0xF),
        "channels": channels[(sample >> 5) & 0x3],
        "samples": sample >> 34,
        "loop": None,
    }
    more = sample & 1
    while more:
        (chunk,) = struct.unpack_from("<I", data, offset)
        offset += 4
        more = chunk & 1
        size = (chunk >> 1) & 0xFFFFFF
        if (chunk >> 25) & 0x7F == CHUNK_LOOP:
            info["loop"] = struct.unpack_from("<II", data, offset)
        offset += size
    return info
