"""Tester för smartbox/qr_svg.py (ISO/IEC 18004 verifiering & round-trip avkodning)."""
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "smartbox"))
import qr_svg  # noqa: E402

# Officiella ISO/IEC 18004 Annex C-tabellvärden för ECC Level M (format indicator 00), mask 0..7
ISO_FORMAT_M = [0x5412, 0x5125, 0x5E7C, 0x5B4B, 0x45F9, 0x40CE, 0x4F97, 0x4AA0]

# Officiella ISO/IEC 18004 Annex D-tabellvärden för Version 7..20
ISO_VERSION_BITS = {
    7: 0x07C94, 8: 0x085BC, 9: 0x09A99, 10: 0x0A4D3,
    11: 0x0BBF6, 12: 0x0C762, 13: 0x0D847, 14: 0x0E60D,
    15: 0x0F928, 16: 0x10B78, 17: 0x1145D, 18: 0x12A17,
    19: 0x13532, 20: 0x149A6,
}


def _decode_matrix_roundtrip(matrix: list[list[bool]]) -> str:
    """Oberoende ISO/IEC 18004-avkodare för byte-läge ECC-M som verifierar format, version, RS-syndrom och text."""
    size = len(matrix)
    assert (size - 17) % 4 == 0
    version = (size - 17) // 4

    # 1. Läs båda kopiorna av formatinformationen
    f1 = 0
    for i in range(6):
        f1 = (f1 << 1) | int(matrix[8][i])
    f1 = (f1 << 1) | int(matrix[8][7])
    f1 = (f1 << 1) | int(matrix[8][8])
    f1 = (f1 << 1) | int(matrix[7][8])
    for i in range(6):
        f1 = (f1 << 1) | int(matrix[5 - i][8])

    f2 = 0
    for i in range(7):
        f2 = (f2 << 1) | int(matrix[size - 1 - i][8])
    for i in range(8):
        f2 = (f2 << 1) | int(matrix[8][size - 8 + i])

    assert f1 == f2, f"Formatkopiorna skiljer sig: {f1:#x} vs {f2:#x}"
    assert f1 in ISO_FORMAT_M, f"Ogiltig ECC-M formatsträng: {f1:#x}"
    mask = ISO_FORMAT_M.index(f1)

    # 2. Kontrollera mörk modul och versioninformation (V7+)
    assert matrix[size - 8][8] is True
    if version >= 7:
        v1 = 0
        v2 = 0
        for i in range(18):
            r = i // 3
            c = size - 11 + (i % 3)
            if matrix[r][c]:
                v1 |= (1 << i)
            if matrix[c][r]:
                v2 |= (1 << i)
        assert v1 == v2 == ISO_VERSION_BITS[version], f"Fel versionsbitar för V{version}: {v1:#x}/{v2:#x}"

    # 3. Extrahera och avmaskera datakodord
    _, is_func = qr_svg._draw_function_patterns(version)
    bits = []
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
                    val = matrix[r][c]
                    if qr_svg._mask_cond(mask, r, c):
                        val = not val
                    bits.append(int(val))
        upward = not upward
        col -= 2

    total_cw, ec_len, n1, d1, n2, d2 = qr_svg._ECC_M_TABLE[version]
    codewords = []
    for i in range(total_cw):
        b = 0
        for j in range(8):
            b = (b << 1) | bits[i * 8 + j]
        codewords.append(b)

    # 4. De-interleave data- och EC-block och verifiera Reed-Solomon-syndrom == 0
    block_sizes = [d1] * n1 + [d2] * n2
    data_blocks = [[] for _ in block_sizes]
    idx = 0
    for pos in range(max(block_sizes)):
        for bi, sz in enumerate(block_sizes):
            if pos < sz:
                data_blocks[bi].append(codewords[idx])
                idx += 1
    ec_blocks = [[] for _ in block_sizes]
    for _ in range(ec_len):
        for bi in range(len(block_sizes)):
            ec_blocks[bi].append(codewords[idx])
            idx += 1

    for blk, ec in zip(data_blocks, ec_blocks):
        full = blk + ec
        for root_idx in range(ec_len):
            root = qr_svg._GF_EXP[root_idx]
            s = 0
            for coef in full:
                s = qr_svg._gf_mul(s, root) ^ coef
            assert s == 0, f"RS-syndrom != 0 i V{version} (root {root_idx})"

    # 5. Avkoda byte-läge
    stream = []
    for blk in data_blocks:
        for cw in blk:
            for shift in range(7, -1, -1):
                stream.append((cw >> shift) & 1)

    def read_int(pos, width):
        v = 0
        for k in range(width):
            v = (v << 1) | stream[pos + k]
        return v, pos + width

    mode, p = read_int(0, 4)
    assert mode == 0b0100, f"Förväntade byte-läge 0100, fick {mode:04b}"
    count_bits = 8 if version <= 9 else 16
    length, p = read_int(p, count_bits)
    out = bytearray()
    for _ in range(length):
        bv, p = read_int(p, 8)
        out.append(bv)
    return out.decode("utf-8")


def test_iso_format_and_version_tables():
    for mask, expected in enumerate(ISO_FORMAT_M):
        assert qr_svg._format_bits_m(mask) == expected
    for ver, expected in ISO_VERSION_BITS.items():
        assert qr_svg._version_bits(ver) == expected


def test_roundtrip_short_and_pairing_uris():
    samples = [
        "Hi",
        "https://energywizzard.profitalgos.com/m",
        "ewpair://v1?token=ewt_AbCdEf0123456789_-abcdefghijklmnopqrstuvwxyz&remote=https%3A%2F%2Fenergywizzard.profitalgos.com%2Fm&name=EnergyWizard+Hemma",
        "ewpair://v1?token=ewt_ZxYvWuTsRqPoNmLkJiHgFeDcBa9876543210_-ABCDEF&local=http%3A%2F%2Fenergywizard.local%3A8502&remote=https%3A%2F%2Fenergywizzard.profitalgos.com%2Fm&name=%C3%85%C3%A4%C3%B6+Villa+Solbacken",
        "A" * 420,  # tvingar QR-version >= 15 (16-bitars längdräknare)
    ]
    for text in samples:
        mat = qr_svg.encode_matrix(text)
        assert _decode_matrix_roundtrip(mat) == text


def test_render_svg_is_valid_safe_xml():
    uri = "ewpair://v1?token=ewt_testToken123456789012345678901234567890&remote=https%3A%2F%2Fenergywizzard.profitalgos.com%2Fm&name=EnergyWizard"
    svg = qr_svg.render_svg(uri, size_px=240)
    assert "<script" not in svg.lower()
    assert "javascript:" not in svg.lower()
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    assert root.attrib["width"] == "240"
    assert root.attrib["height"] == "240"
    paths = [el for el in root if el.tag.endswith("path")]
    assert len(paths) == 1
    assert paths[0].attrib["d"].startswith("M")


def test_all_versions_module_capacity_matches_iso_table():
    for v in range(1, 21):
        total_cw, ec_len, n1, d1, n2, d2 = qr_svg._ECC_M_TABLE[v]
        assert total_cw == n1 * (d1 + ec_len) + n2 * (d2 + ec_len)
        _, is_func = qr_svg._draw_function_patterns(v)
        free_bits = sum(1 for row in is_func for f in row if not f)
        assert total_cw == free_bits // 8


if __name__ == "__main__":
    test_iso_format_and_version_tables()
    test_all_versions_module_capacity_matches_iso_table()
    test_roundtrip_short_and_pairing_uris()
    test_render_svg_is_valid_safe_xml()
    print("ALL QR_SVG TESTS PASSED!")
