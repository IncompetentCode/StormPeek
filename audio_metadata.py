"""Read track titles from local audio metadata.

ID3v2 and ID3v1 are supported for MP3 files. Ogg Opus files use Vorbis
comments instead of ID3, so their TITLE comment is read as well.
"""


def _clean_title(value):
    value = value.replace('\x00', '').strip()
    return value or None


def _syncsafe(data):
    if len(data) != 4 or any(byte & 0x80 for byte in data):
        return None
    return ((data[0] << 21) | (data[1] << 14) |
            (data[2] << 7) | data[3])


def _id3_text(frame):
    if not frame:
        return None
    encoding = frame[0]
    payload = frame[1:]
    if encoding == 0:
        codec = 'latin-1'
    elif encoding == 1:
        codec = ('utf-16' if payload.startswith((b'\xff\xfe', b'\xfe\xff'))
                 else 'utf-16-le')
    elif encoding == 2:
        codec = 'utf-16-be'
    elif encoding == 3:
        codec = 'utf-8'
    else:
        return None
    return _clean_title(payload.decode(codec, errors='replace'))


def _id3v2_title(data):
    if len(data) < 10 or data[:3] != b'ID3':
        return None
    major = data[3]
    if major not in (2, 3, 4):
        return None
    tag_size = _syncsafe(data[6:10])
    if tag_size is None:
        return None
    end = min(len(data), 10 + tag_size)
    body = data[10:end]
    flags = data[5]
    if flags & 0x80 and major in (3, 4):
        body = body.replace(b'\xff\x00', b'\xff')
    if flags & 0x40 and body:
        # Extended headers use different size rules by ID3 version.
        if major == 3 and len(body) >= 4:
            skip = 4 + int.from_bytes(body[:4], 'big')
        elif major == 4:
            skip = _syncsafe(body[:4]) or 0
        else:
            skip = 0
        body = body[skip:] if skip <= len(body) else b''

    offset = 0
    while offset < len(body):
        if major == 2:
            if offset + 6 > len(body):
                break
            frame_id = body[offset:offset + 3]
            size = int.from_bytes(body[offset + 3:offset + 6], 'big')
            header_size = 6
        else:
            if offset + 10 > len(body):
                break
            frame_id = body[offset:offset + 4]
            raw_size = body[offset + 4:offset + 8]
            size = (_syncsafe(raw_size) if major == 4
                    else int.from_bytes(raw_size, 'big'))
            header_size = 10
            if size is None:
                break
        if not frame_id.strip(b'\x00') or size <= 0:
            break
        frame_end = offset + header_size + size
        if frame_end > len(body):
            break
        if frame_id in (b'TIT2', b'TT2'):
            title = _id3_text(body[offset + header_size:frame_end])
            if title:
                return title
        offset = frame_end
    return None


def _id3v1_title(data):
    if len(data) < 128 or data[-128:-125] != b'TAG':
        return None
    return _clean_title(data[-125:-95].decode('latin-1', errors='replace'))


def _ogg_packets(data):
    """Yield packets, joining payloads continued across Ogg pages."""
    offset = 0
    packet = bytearray()
    while offset + 27 <= len(data):
        if data[offset:offset + 4] != b'OggS':
            next_page = data.find(b'OggS', offset + 1)
            if next_page < 0:
                return
            offset = next_page
            continue
        segment_count = data[offset + 26]
        header_end = offset + 27 + segment_count
        if header_end > len(data):
            return
        segments = data[offset + 27:header_end]
        payload_end = header_end + sum(segments)
        if payload_end > len(data):
            return
        cursor = header_end
        for segment_size in segments:
            packet.extend(data[cursor:cursor + segment_size])
            cursor += segment_size
            if segment_size < 255:
                yield bytes(packet)
                packet.clear()
        offset = payload_end


def _ogg_comment_title(packet):
    if packet.startswith(b'OpusTags'):
        offset = 8
    elif packet.startswith(b'\x03vorbis'):
        offset = 7
    else:
        return None
    if offset + 4 > len(packet):
        return None
    vendor_size = int.from_bytes(packet[offset:offset + 4], 'little')
    offset += 4 + vendor_size
    if offset + 4 > len(packet):
        return None
    comment_count = int.from_bytes(packet[offset:offset + 4], 'little')
    offset += 4
    for _ in range(comment_count):
        if offset + 4 > len(packet):
            break
        comment_size = int.from_bytes(packet[offset:offset + 4], 'little')
        offset += 4
        if offset + comment_size > len(packet):
            break
        comment = packet[offset:offset + comment_size].decode(
            'utf-8', errors='replace')
        offset += comment_size
        key, separator, value = comment.partition('=')
        if separator and key.upper() == 'TITLE':
            title = _clean_title(value)
            if title:
                return title
    return None


def _ogg_title(data):
    for packet in _ogg_packets(data):
        title = _ogg_comment_title(packet)
        if title:
            return title
    return None


def read_audio_title(path):
    """Return the tagged track title, or None when no title is available."""
    try:
        with open(path, 'rb') as handle:
            data = handle.read()
    except OSError:
        return None
    if data.startswith(b'ID3'):
        return _id3v2_title(data) or _id3v1_title(data)
    if data.startswith(b'OggS'):
        return _ogg_title(data)
    return _id3v1_title(data)
