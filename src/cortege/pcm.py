"""The form that sound has between a decoder and an encoder."""

RATE = 44100
FRAME = 4  # bytes, 16 bit stereo
SECOND = RATE * FRAME
FFMPEG = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
