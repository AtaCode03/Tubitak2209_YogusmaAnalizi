"""Generate an open SHT31 adapter for the existing height-adjustable stand."""

import argparse
from math import hypot
from pathlib import Path

from hardware.sht45_stand.build_stand import mesh, write_stl


def adapter(slot_width, inner, outer):
    if not 2 <= slot_width <= 4 or not 3 <= inner < outer <= 25:
        raise ValueError('Kart yuvası ölçüleri geçersiz')
    half = slot_width / 2
    radius = 1.8
    center_y = 12
    width = outer + 3
    parts = [(-width, width, -4, 4, 0, 4), (-4, 4, 3, 18, 0, 4)]
    cuts = [(-outer, -inner, -half, half, 0, 4), (inner, outer, -half, half, 0, 4),
            (-radius, radius, center_y - radius, center_y + radius, 0, 4)]
    offsets = [radius * i / 4 for i in range(-3, 4)]

    def round_center(point):
        x, y, z = point
        dy = y - center_y
        if abs(max(abs(x), abs(dy)) - radius) < 1e-8:
            scale = radius / hypot(x, dy)
            return x * scale, center_y + dy * scale, z
        return point

    faces = mesh(parts, cuts, (offsets, [center_y + offset for offset in offsets], ()))
    return [(normal, tuple(round_center(point) for point in triangle)) for normal, triangle in faces]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pcb-slot-width', type=float, default=2.6)
    parser.add_argument('--inner', type=float, default=4)
    parser.add_argument('--outer', type=float, default=14)
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('SHT31_ayarlanabilir_adaptor.stl'))
    args = parser.parse_args()
    write_stl(adapter(args.pcb_slot_width, args.inner, args.outer), args.output)
