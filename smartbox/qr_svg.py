"""Nollberoende QR-kodgenerator (ISO/IEC 18004, byte-läge, ECC-M) som returnerar SVG (#785).

Genererar QR-koder helt lokalt på servern utan externa paket eller molntjänster,
så råa `ewt_`-parningstokens aldrig lämnar användarens egen server.
Stöder QR-version 1–20 (upp till 666 UTF-8-byte vid felkorrigering nivå M).
"""
from __future__ import annotations

# (total_codewords, ec_codewords_per_block, num_blocks_g1, data_cw_g1, num_blocks_g2, data_cw_g2)
# ISO/IEC 18004 Table 9 — Error Correction Level M (15 % återställning), Version 1..20.
_ECC_M_TABLE: dict[int, tuple[int, int, int, int, int, int]] = {
    1:  (26,   10, 1, 16, 0, 0),
    2:  (44,   16, 1, 28, 0, 0),
    3:  (70,   26, 1, 44, 0, 0),
    4:  (100,  18, 2, 32, 0, 0),
    5:  (134,  24, 2, 43, 0, 0),
    6:  (172,  16, 4, 27, 0, 0),
    7:  (196,  18, 4, 31, 0, 0),
    8:  (242,  22, 2, 38, 2, 39),
    9:  (292,  22, 3, 36, 2, 37),
    10: (346,  26, 4, 43, 1, 44),
    11: (404,  30, 1, 50, 4, 51),
    12: (466,  22, 6, 36, 2, 37),
    13: (532,  22, 8, 37, 1, 38),
    14: (581,  24, 4, 40, 5, 41),
    15: (655,  24, 5, 41, 5, 42),
    16: (733,  28, 7, 45, 3, 46),
    17: (815,  28, 10, 46, 1, 47),
    18: (901,  26, 9, 43, 4, 44),
    19: (991,  26, 3, 44, 11, 45),
    20: (1085, 26, 3, 41, 13, 42),
}

# ISO/IEC 18004 Annex E — Alignment pattern center coordinates for Version 1..20.
_ALIGN_POS: dict[int, tuple[int, ...]] = {
    1:  (),
    2:  (6, 18),
    3:  (6, 22),
    4:  (6, 26),
    5:  (6, 30),
    6:  (6, 34),
    7:  (6, 22, 38),
    8:  (6, 24, 42),
    9:  (6, 26, 46),
    10: (6, 28, 50),
    11: (6, 30, 54),
    12: (6, 32, 58),
    13: (6, 34, 62),
    14: (6, 26, 46, 66),
    15: (6, 26, 48, 70),
    16: (6, 26, 50, 74),
    17: (6, 30, 54, 78),
    18: (6, 30, 56, 82),
    19: (6, 30, 58, 86),
    20: (6, 34, 62, 90),
}

# GF(256) with primitive polynomial 0x11d (x^8 + x^4 + x^3 + x^2 + 1)
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator(ec_len)
    rem = [0] * ec_len
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for j in range(ec_len):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


def _format_bits_m(mask: int) -> int:
    # ECC Level M has format indicator 00 (0). 5-bit data = (0 << 3) | mask.
    data = (0 << 3) | (mask & 0x7)
    rem = data << 10
    for bit in range(14, 9, -1):
        if rem & (1 << bit):
            rem ^= 0x537 << (bit - 10)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version << 12
    for bit in range(17, 11, -1):
        if rem & (1 << bit):
            rem ^= 0x1F25 << (bit - 12)
    return (version << 12) | rem


def _select_version(byte_len: int) -> int:
    for v in range(1, 21):
        _, _, n1, d1, n2, d2 = _ECC_M_TABLE[v]
        cap_bytes = n1 * d1 + n2 * d2
        count_bits = 8 if v <= 9 else 16
        needed_bits = 4 + count_bits + byte_len * 8
        if needed_bits <= cap_bytes * 8:
            return v
    raise ValueError("Texten är för lång för QR-version 1–20 (max 666 byte)")


def _encode_codewords(payload: bytes, version: int) -> list[int]:
    _, ec_len, n1, d1, n2, d2 = _ECC_M_TABLE[version]
    total_data = n1 * d1 + n2 * d2

    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Byte mode indicator = 0100
    push(0b0100, 4)
    count_bits = 8 if version <= 9 else 16
    push(len(payload), count_bits)
    for b in payload:
        push(b, 8)

    # Terminator (up to 4 zero bits)
    cap_bits = total_data * 8
    term = min(4, cap_bits - len(bits))
    push(0, term)
    # Pad to byte boundary
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for b in bits[i : i + 8]:
            byte_val = (byte_val << 1) | b
        data_cw.append(byte_val)

    pad_bytes = (0xEC, 0x11)
    idx = 0
    while len(data_cw) < total_data:
        data_cw.append(pad_bytes[idx & 1])
        idx += 1

    # Split into blocks and compute Reed-Solomon EC codewords
    blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    pos = 0
    for count, size in ((n1, d1), (n2, d2)):
        for _ in range(count):
            blk = data_cw[pos : pos + size]
            pos += size
            blocks.append(blk)
            ec_blocks.append(_rs_remainder(blk, ec_len))

    # Interleave data codewords, then EC codewords
    out: list[int] = []
    max_data = max(len(b) for b in blocks)
    for i in range(max_data):
        for blk in blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_len):
        for ec in ec_blocks:
            out.append(ec[i])
    return out


def _draw_function_patterns(version: int) -> tuple[list[list[bool]], list[list[bool]]]:
    size = 17 + 4 * version
    modules = [[False] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, dark: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            modules[r][c] = dark
            is_func[r][c] = True

    def finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func(r, c, in_outer and (on_border or in_center))

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        dark = (i % 2 == 0)
        set_func(6, i, dark)
        set_func(i, 6, dark)

    # Alignment patterns (skip only the 3 corners overlapping finder patterns)
    coords = _ALIGN_POS[version]
    for i, r in enumerate(coords):
        for j, c in enumerate(coords):
            if (i == 0 and j == 0) or (i == 0 and j == len(coords) - 1) or (i == len(coords) - 1 and j == 0):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_func(r + dr, c + dc, dark)

    # Reserve format info areas + dark module
    for i in range(9):
        if i != 6:
            set_func(8, i, False)
            set_func(i, 8, False)
    for i in range(8):
        set_func(8, size - 1 - i, False)
        set_func(size - 1 - i, 8, False)
    set_func(size - 8, 8, True)

    # Version info (Version >= 7)
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            dark = bool((vbits >> i) & 1)
            r = i // 3
            c = size - 11 + (i % 3)
            set_func(r, c, dark)
            set_func(c, r, dark)

    return modules, is_func


def _write_format_bits(modules: list[list[bool]], mask: int) -> None:
    size = len(modules)
    fbits = _format_bits_m(mask)

    # Around top-left finder
    for i in range(6):
        modules[8][i] = bool((fbits >> (14 - i)) & 1)
    modules[8][7] = bool((fbits >> 8) & 1)
    modules[8][8] = bool((fbits >> 7) & 1)
    modules[7][8] = bool((fbits >> 6) & 1)
    for i in range(6):
        modules[5 - i][8] = bool((fbits >> (5 - i)) & 1)

    # Split between bottom-left and top-right
    for i in range(7):
        modules[size - 1 - i][8] = bool((fbits >> (14 - i)) & 1)
    for i in range(8):
        modules[8][size - 8 + i] = bool((fbits >> (7 - i)) & 1)


def _mask_cond(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _penalty(m: list[list[bool]]) -> int:
    size = len(m)
    score = 0

    # Rule 1: runs of 5+ same-color modules in rows/cols
    for row in m:
        run = 1
        for c in range(1, size):
            if row[c] == row[c - 1]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1
    for c in range(size):
        run = 1
        for r in range(1, size):
            if m[r][c] == m[r - 1][c]:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run = 1

    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        row0, row1 = m[r], m[r + 1]
        for c in range(size - 1):
            v = row0[c]
            if v == row0[c + 1] == row1[c] == row1[c + 1]:
                score += 3

    # Rule 3: finder-like patterns 1011101 with 4 light modules on either side
    p1 = (True, False, True, True, True, False, True, False, False, False, False)
    p2 = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(size):
        row = m[r]
        for c in range(size - 10):
            seg = tuple(row[c : c + 11])
            if seg == p1 or seg == p2:
                score += 40
    for c in range(size):
        col = [m[r][c] for r in range(size)]
        for r in range(size - 10):
            seg = tuple(col[r : r + 11])
            if seg == p1 or seg == p2:
                score += 40

    # Rule 4: dark/light balance
    dark = sum(1 for row in m for cell in row if cell)
    pct = (dark * 100) / (size * size)
    score += int(abs(pct - 50) // 5) * 10
    return score


def encode_matrix(text: str) -> list[list[bool]]:
    """Kodar en UTF-8-sträng till en QR-matris (True = mörk modul)."""
    if not isinstance(text, str) or not text:
        raise ValueError("QR-text får inte vara tom")
    payload = text.encode("utf-8")
    version = _select_version(len(payload))
    codewords = _encode_codewords(payload, version)
    base, is_func = _draw_function_patterns(version)
    size = len(base)

    # Place data bits in upward/downward two-column zigzag
    bit_idx = 0
    total_bits = len(codewords) * 8
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    dark = False
                    if bit_idx < total_bits:
                        cw = codewords[bit_idx >> 3]
                        dark = bool((cw >> (7 - (bit_idx & 7))) & 1)
                        bit_idx += 1
                    base[r][c] = dark
        upward = not upward
        col -= 2

    best_mask = 0
    best_score = 10**9
    best_matrix: list[list[bool]] = base
    for mask in range(8):
        cand = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and _mask_cond(mask, r, c):
                    cand[r][c] = not cand[r][c]
        _write_format_bits(cand, mask)
        sc = _penalty(cand)
        if sc < best_score:
            best_score = sc
            best_mask = mask
            best_matrix = cand
    return best_matrix


def render_svg(text: str, *, quiet_zone: int = 4, size_px: int = 240) -> str:
    """Returnerar en fristående, säker SVG-bild med QR-koden (utan externa beroenden)."""
    matrix = encode_matrix(text)
    n = len(matrix)
    qz = max(4, int(quiet_zone))
    vb = n + 2 * qz
    px = max(120, min(640, int(size_px)))

    parts: list[str] = []
    for r, row in enumerate(matrix):
        c = 0
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                w = c - start
                parts.append(f"M{start + qz} {r + qz}h{w}v1h-{w}z")
            else:
                c += 1
    path_d = "".join(parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb} {vb}" '
        f'width="{px}" height="{px}" role="img" aria-label="QR-kod" '
        f'shape-rendering="crispEdges">'
        f'<rect width="{vb}" height="{vb}" fill="#ffffff"/>'
        f'<path d="{path_d}" fill="#000000"/>'
        f"</svg>"
    )
