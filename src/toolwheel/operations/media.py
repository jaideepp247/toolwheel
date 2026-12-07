"""Video, audio and subtitle conversions through ffmpeg."""

from __future__ import annotations

from ..core.registry import Category, Context, Operation

VIDEO_IN = frozenset({
    "mp4", "mkv", "webm", "mov", "avi", "m4v", "flv", "wmv", "mpg", "3gp", "ts",
    "mts", "m2ts", "ogv", "vob",
})
AUDIO_IN = frozenset({
    "mp3", "wav", "flac", "ogg", "opus", "m4a", "aac", "wma", "aiff", "alac", "amr",
    "ac3", "mka",
})
SUBTITLE_IN = frozenset({"srt", "vtt", "ass", "ssa"})


def ffmpeg(ctx: Context, args: list[str], out: str, pre: list[str] | None = None) -> list[str]:
    return [
        *ctx.tool("ffmpeg"), "-hide_banner", "-nostdin", "-y", *(pre or []), "-i", ctx.src,
        *args, "-progress", "pipe:1", "-nostats", "-loglevel", "error", out,
    ]


def _op(op_id, label, group, inputs, ext, args, icon, category=Category.CONVERT,
        suffix="", keywords=(), keep_ext=False, progress="ffmpeg") -> Operation:
    def build(ctx: Context):
        o = ctx.options
        resolved = [
            a.format(crf=o.video_crf, crf_vp9=o.video_crf + 8, abr=o.audio_bitrate,
                     fps=o.gif_fps, w=o.gif_width)
            for a in args
        ]
        return [ffmpeg(ctx, resolved, ctx.out(None if keep_ext else ext))]

    return Operation(
        id=op_id, category=category, label=label, group=group, inputs=inputs,
        needs=("ffmpeg",), build=build, output_ext=None if keep_ext else ext, suffix=suffix,
        icon=icon, progress=progress, keywords=keywords,
    )


H264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "{crf}", "-pix_fmt", "yuv420p"]
AAC = ["-c:a", "aac", "-b:a", "{abr}"]
GIF = ["-vf", "fps={fps},scale='min({w},iw)':-2:flags=lanczos,split[a][b];"
       "[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5",
       "-loop", "0"]

VIDEO_TARGETS = [
    ("mp4", "MP4", [*H264, *AAC, "-movflags", "+faststart", "-sn"]),
    ("webm", "WebM", ["-c:v", "libvpx-vp9", "-crf", "{crf_vp9}", "-b:v", "0", "-row-mt", "1",
                      "-c:a", "libopus", "-b:a", "128k", "-sn"]),
    ("mkv", "MKV", [*H264, *AAC]),
    ("mov", "MOV", [*H264, *AAC, "-sn"]),
    ("avi", "AVI", ["-c:v", "mpeg4", "-q:v", "3", "-c:a", "libmp3lame", "-q:a", "3", "-sn"]),
    ("gif", "GIF", GIF),
]

AUDIO_TARGETS = [
    ("mp3", "MP3", ["-vn", "-c:a", "libmp3lame", "-q:a", "2"]),
    ("m4a", "M4A", ["-vn", *AAC]),
    ("aac", "AAC", ["-vn", *AAC]),
    ("wav", "WAV", ["-vn", "-c:a", "pcm_s16le"]),
    ("flac", "FLAC", ["-vn", "-c:a", "flac"]),
    ("ogg", "OGG", ["-vn", "-c:a", "libvorbis", "-q:a", "5"]),
    ("opus", "Opus", ["-vn", "-c:a", "libopus", "-b:a", "128k"]),
    ("aiff", "AIFF", ["-vn", "-c:a", "pcm_s16be"]),
]

OPERATIONS: list[Operation] = []

for ext, label, args in VIDEO_TARGETS:
    OPERATIONS.append(_op(f"video.to_{ext}", label, "Video", VIDEO_IN, ext, args,
                          "video-x-generic-symbolic"))

for ext, label, args in AUDIO_TARGETS:
    OPERATIONS.append(_op(f"audio.to_{ext}", label, "Audio", VIDEO_IN | AUDIO_IN, ext, args,
                          "audio-x-generic-symbolic", keywords=("extract audio",)))

for ext, label in (("srt", "SRT"), ("vtt", "WebVTT"), ("ass", "ASS")):
    OPERATIONS.append(_op(f"subtitle.to_{ext}", label, "Subtitles", SUBTITLE_IN, ext, [],
                          "media-view-subtitles-symbolic", progress=None))
