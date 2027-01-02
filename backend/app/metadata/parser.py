"""Filename parser for quality, language, codec, year, and TV season/episode.

Aggressively strips Telegram channel junk (@usernames, URLs, release brackets,
piracy site tags, emojis, and trailing release group tags) before extracting title.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

QUALITY_PATTERNS = [
    (re.compile(r"\b(2160p|4k|uhd)\b", re.I), "2160p"),
    (re.compile(r"\b(1080p|fhd)\b", re.I), "1080p"),
    (re.compile(r"\b(720p|hd)\b", re.I), "720p"),
    (re.compile(r"\b(480p|sd)\b", re.I), "480p"),
]

CODEC_PATTERNS = [
    (re.compile(r"\b(av1)\b", re.I), "AV1"),
    (re.compile(r"\b(hevc|x265|h\.?265)\b", re.I), "HEVC"),
    (re.compile(r"\b(x264|h\.?264|avc)\b", re.I), "H264"),
]

LANGUAGE_PATTERNS = [
    (re.compile(r"\b(hindi|hin)\b", re.I), "Hindi"),
    (re.compile(r"\b(english|eng)\b", re.I), "English"),
    (re.compile(r"\b(tamil|tam)\b", re.I), "Tamil"),
    (re.compile(r"\b(telugu|tel)\b", re.I), "Telugu"),
    (re.compile(r"\b(malayalam|mal)\b", re.I), "Malayalam"),
    (re.compile(r"\b(kannada|kan)\b", re.I), "Kannada"),
    (re.compile(r"\b(punjabi|pun)\b", re.I), "Punjabi"),
    (re.compile(r"\b(spanish|esp)\b", re.I), "Spanish"),
    (re.compile(r"\b(korean|kor)\b", re.I), "Korean"),
    (re.compile(r"\b(japanese|jap|jpn)\b", re.I), "Japanese"),
]

SEASON_EP_RE = re.compile(
    r"(?:S(?P<s>\d{1,2})\s*E(?P<e>\d{1,3})|(?P<s2>\d{1,2})x(?P<e2>\d{1,3}))",
    re.I,
)
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
EXT_RE = re.compile(r"\.(mkv|mp4|avi|mov|webm|m4v)$", re.I)

# Aggressive Telegram & piracy-site junk stripping
URL_RE = re.compile(r"(https?://\S+|www\.[^\s]+|t\.me/\S+)", re.I)
USERNAME_RE = re.compile(r"@[A-Za-z0-9_]+")
LEADING_BRACKETS_RE = re.compile(r"^\s*(?:[\[\(【][^\]\)】]{1,40}[\]\)】]\s*)+")
SITE_JUNK_RE = re.compile(
    r"\b(1tamilmv|tamilmv|hdhub4u|vegamovies|filmyzilla|mkvcinemas|cine3600|cine360|"
    r"telegram|join|bollyflix|moviesmod|katmoviehd|worldfree4u|pagalworld|mp4moviez|"
    r"skymovieshd|9xmovies|khatrimaza|filmywap|desiremovies|downloadhub|jalshamoviez)\b",
    re.I,
)
TRAILING_GROUP_RE = re.compile(
    r"-(yts|yify|rarbg|evo|fgt|ntb|galaxyrg|psa|qxr|tigole|amzn|nf|dsnp|hmax|web|hdrip)\b.*$",
    re.I,
)
EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F\u200D]+",
    re.UNICODE,
)

NOISE_RE = re.compile(
    r"\b(2160p|1080p|720p|480p|4k|uhd|web-?dl|webrip|bluray|brrip|hdrip|remux|dvdrip|hdcam|camrip|predvd|"
    r"hevc|x265|x264|h264|h265|av1|10bit|hdr|hdr10|dv|dolby|atmos|aac|ddp?5\.?1|ac3|dts|"
    r"dual\s*audio|multi\s*audio|multi|esub|msub|hc|proper|repack|uncut|extended|unrated|dubbed|"
    r"hindi|english|tamil|telugu|punjabi|malayalam|kannada|hin|eng|tam|tel|org|hq)\b",
    re.I,
)


@dataclass
class ParsedMedia:
    title: str
    media_type: str = "movie"  # 'movie' | 'tv'
    year: Optional[int] = None
    season: Optional[int] = None
    episode: Optional[int] = None
    quality: str = "1080p"
    languages: List[str] = field(default_factory=list)
    codec: str = ""


def parse_filename(file_name: str) -> ParsedMedia:
    """Extract clean title, media_type, season/episode, quality, languages, and codec."""
    stem = EXT_RE.sub("", file_name.strip())
    # Strip emojis, URLs, @usernames, site tokens, trailing groups, leading brackets
    cleaned = EMOJI_RE.sub(" ", stem)
    cleaned = URL_RE.sub(" ", cleaned)
    cleaned = USERNAME_RE.sub(" ", cleaned)
    cleaned = LEADING_BRACKETS_RE.sub("", cleaned)
    cleaned = SITE_JUNK_RE.sub(" ", cleaned)
    cleaned = TRAILING_GROUP_RE.sub("", cleaned)

    # Normalize separators
    normalized = re.sub(r"[\._]+", " ", cleaned)
    normalized = re.sub(r"[\[\]\(\)【】]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    # Quality
    quality = "1080p"
    for pattern, label in QUALITY_PATTERNS:
        if pattern.search(normalized):
            quality = label
            break

    # Codec
    codec = ""
    for pattern, label in CODEC_PATTERNS:
        if pattern.search(normalized):
            codec = label
            break

    # Languages
    languages: List[str] = []
    for pattern, label in LANGUAGE_PATTERNS:
        if pattern.search(normalized) and label not in languages:
            languages.append(label)

    # TV Season / Episode
    media_type = "movie"
    season: Optional[int] = None
    episode: Optional[int] = None
    cut_index = len(normalized)

    se_match = SEASON_EP_RE.search(normalized)
    if se_match:
        media_type = "tv"
        season = int(se_match.group("s") or se_match.group("s2"))
        episode = int(se_match.group("e") or se_match.group("e2"))
        cut_index = min(cut_index, se_match.start())

    # Year
    year: Optional[int] = None
    year_match = YEAR_RE.search(normalized)
    if year_match:
        year = int(year_match.group(1))
        cut_index = min(cut_index, year_match.start())

    # Cut before first quality/release token if earlier
    noise_match = NOISE_RE.search(normalized)
    if noise_match and noise_match.start() > 0:
        cut_index = min(cut_index, noise_match.start())

    raw_title = normalized[:cut_index].strip(" -_:,|")
    title = re.sub(r"\s+", " ", raw_title).strip() or normalized or stem

    return ParsedMedia(
        title=title,
        media_type=media_type,
        year=year,
        season=season,
        episode=episode,
        quality=quality,
        languages=languages,
        codec=codec,
    )
