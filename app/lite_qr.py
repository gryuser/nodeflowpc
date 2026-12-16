from __future__ import annotations

"""Offline QR Code matrix generator (ISO/IEC 18004, UTF-8 Byte mode, ECC Level M, Versions 1-12).

Ported from ui/qrcode.js so NodeFlowPC Lite has no external QR dependencies.
"""

VERSIONS_M: list[tuple[int, int, int, int, int] | None] = [
    None,
    (10, 1, 16, 0, 0),
    (16, 1, 28, 0, 0),
    (26, 1, 44, 0, 0),
    (18, 2, 32, 0, 0),
    (24, 2, 43, 0, 0),
    (16, 4, 27, 0, 0),
    (18, 4, 31, 0, 0),
    (22, 2, 38, 2, 39),
    (22, 3, 36, 2, 37),
    (26, 4, 43, 1, 44),
    (30, 1, 50, 4, 51),
    (22, 6, 36, 2, 37),
]

ALIGN_POS: list[tuple[int, ...] | None] = [
    None,
    (),
    (6, 18),
    (6, 22),
    (6, 26),
    (6, 30),
    (6, 34),
    (6, 22, 38),
    (6, 24, 42),
    (6, 26, 46),
    (6, 28, 50),
    (6, 30, 54),
    (6, 32, 58),
]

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


def _rs_generator_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        factor = _GF_EXP[i]
        for j, val in enumerate(poly):
            nxt[j] ^= val
            nxt[j + 1] ^= _gf_mul(val, factor)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator_poly(ec_count)
    rem = [0] * ec_count
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for j in range(ec_count):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


def _choose_version(byte_len: int) -> int:
    for v in range(1, len(VERSIONS_M)):
        spec = VERSIONS_M[v]
        assert spec is not None
        _ec, g1b, g1d, g2b, g2d = spec
        total_data_bytes = g1b * g1d + g2b * g2d
        count_bits = 8 if v <= 9 else 16
        header_bits = 4 + count_bits
        max_bytes = (total_data_bytes * 8 - header_bits) // 8
        if byte_len <= max_bytes:
            return v
    raise ValueError("QR payload too long (max 287 UTF-8 bytes)")


def _build_codewords(data_bytes: list[int], version: int) -> list[int]:
    spec = VERSIONS_M[version]
    assert spec is not None
    ec_per_block, g1b, g1d, g2b, g2d = spec
    total_data_bytes = g1b * g1d + g2b * g2d
    count_bits = 8 if version <= 9 else 16

    bits: list[int] = []

    def push_bits(val: int, length: int) -> None:
        for i in range(length - 1, -1, -1):
            bits.append((val >> i) & 1)

    push_bits(0x4, 4)  # Byte mode
    push_bits(len(data_bytes), count_bits)
    for b in data_bytes:
        push_bits(b, 8)

    cap_bits = total_data_bytes * 8
    term_len = min(4, cap_bits - len(bits))
    bits.extend([0] * term_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    data = [0] * total_data_bytes
    idx = 0
    for i in range(0, len(bits), 8):
        b = 0
        for j in range(8):
            b = (b << 1) | bits[i + j]
        data[idx] = b
        idx += 1
    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while idx < total_data_bytes:
        data[idx] = pad_bytes[pad_idx]
        idx += 1
        pad_idx ^= 1

    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for _ in range(g1b):
        blk = data[offset : offset + g1d]
        offset += g1d
        data_blocks.append(blk)
        ec_blocks.append(_rs_remainder(blk, ec_per_block))
    for _ in range(g2b):
        blk = data[offset : offset + g2d]
        offset += g2d
        data_blocks.append(blk)
        ec_blocks.append(_rs_remainder(blk, ec_per_block))

    out: list[int] = []
    max_data_len = max(g1d, g2d)
    for i in range(max_data_len):
        for blk in data_blocks:
            if i < len(blk):
                out.append(blk[i])
    for i in range(ec_per_block):
        for ec in ec_blocks:
            out.append(ec[i])
    return out


def _format_bits_m(mask: int) -> int:
    data = (0x0 << 3) | mask
    rem = data << 10
    for i in range(4, -1, -1):
        if (rem >> (i + 10)) & 1:
            rem ^= 0x537 << i
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version << 12
    for i in range(5, -1, -1):
        if (rem >> (i + 12)) & 1:
            rem ^= 0x1F25 << i
    return (version << 12) | rem


def _make_matrix(version: int, codewords: list[int]) -> tuple[int, list[list[int]], list[list[int]]]:
    size = version * 4 + 17
    mods = [[0] * size for _ in range(size)]
    is_func = [[0] * size for _ in range(size)]

    def set_func(r: int, c: int, dark: bool) -> None:
        if r < 0 or r >= size or c < 0 or c >= size:
            return
        mods[r][c] = 1 if dark else 0
        is_func[r][c] = 1

    def draw_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r = top + dr
                c = left + dc
                if r < 0 or r >= size or c < 0 or c >= size:
                    continue
                dist = max(abs(dr - 3), abs(dc - 3))
                dark = dist != 2 and dist != 4
                set_func(r, c, dark)

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    for i in range(8, size - 8):
        set_func(6, i, i % 2 == 0)
        set_func(i, 6, i % 2 == 0)

    centers = ALIGN_POS[version] or ()
    n_centers = len(centers)
    for i in range(n_centers):
        for j in range(n_centers):
            if (i == 0 and j == 0) or (i == 0 and j == n_centers - 1) or (i == n_centers - 1 and j == 0):
                continue
            cr = centers[i]
            cc = centers[j]
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dist = max(abs(dr), abs(dc))
                    set_func(cr + dr, cc + dc, dist != 1)

    for i in range(0, 9):
        if i != 6:
            set_func(8, i, False)
            set_func(i, 8, False)
    for i in range(size - 8, size):
        set_func(8, i, False)
        set_func(i, 8, False)
    set_func(size - 8, 8, True)

    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            dark = ((vbits >> i) & 1) != 0
            a = size - 11 + (i % 3)
            b = i // 3
            set_func(a, b, dark)
            set_func(b, a, dark)

    bit_idx = 0
    total_bits = len(codewords) * 8
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        upward = ((right + 1) & 2) == 0
        for vert in range(size):
            r = size - 1 - vert if upward else vert
            for j in range(2):
                c = right - j
                if not is_func[r][c]:
                    dark = 0
                    if bit_idx < total_bits:
                        dark = (codewords[bit_idx >> 3] >> (7 - (bit_idx & 7))) & 1
                        bit_idx += 1
                    mods[r][c] = dark
        right -= 2

    return size, mods, is_func


def _mask_bit(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    if mask == 7:
        return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0
    return False


def _apply_format(grid: list[list[int]], size: int, mask: int) -> None:
    bits = _format_bits_m(mask)
    for i in range(0, 6):
        grid[8][i] = (bits >> (14 - i)) & 1
    grid[8][7] = (bits >> 8) & 1
    grid[8][8] = (bits >> 7) & 1
    grid[7][8] = (bits >> 6) & 1
    for i in range(9, 15):
        grid[14 - i][8] = (bits >> (14 - i)) & 1
    for i in range(0, 8):
        grid[8][size - 1 - i] = (bits >> i) & 1
    for i in range(8, 15):
        grid[size - 15 + i][8] = (bits >> i) & 1
    grid[size - 8][8] = 1


def _penalty_score(grid: list[list[int]], size: int) -> int:
    score = 0
    for r in range(size):
        run = 1
        for c in range(1, size):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for c in range(size):
        run = 1
        for r in range(1, size):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] and v == grid[r + 1][c] and v == grid[r + 1][c + 1]:
                score += 3
    dark = sum(sum(row) for row in grid)
    k = abs(dark * 20 - size * size * 10) // (size * size)
    score += k * 10
    return score


def encode_qr_matrix(text: str) -> list[list[int]]:
    data_bytes = list(str(text).encode("utf-8"))
    version = _choose_version(len(data_bytes))
    codewords = _build_codewords(data_bytes, version)
    size, mods, is_func = _make_matrix(version, codewords)

    best_grid: list[list[int]] | None = None
    best_penalty: int | None = None
    for mask in range(8):
        grid = [
            [
                mods[r][c] if is_func[r][c] else (mods[r][c] ^ (1 if _mask_bit(mask, r, c) else 0))
                for c in range(size)
            ]
            for r in range(size)
        ]
        _apply_format(grid, size, mask)
        p = _penalty_score(grid, size)
        if best_penalty is None or p < best_penalty:
            best_penalty = p
            best_grid = grid
    assert best_grid is not None
    return best_grid
