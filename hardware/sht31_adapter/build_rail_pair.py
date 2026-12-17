"""Export a matched top-entry rail stand and open sensor hanger in mm."""

import argparse
from pathlib import Path

from hardware.sht45_stand.build_stand import mesh, round_base_holes, write_stl

HEIGHT = 105
ENGAGEMENT = 14
CLEARANCE = 0.30


def stand_boxes():
    stop = HEIGHT - ENGAGEMENT
    return [(-38, 38, 0, 55, 0, 4), (-13, 13, 12, 27, 4, 8),
            (-10, 10, 14, 25, 4, stop),
            (-10, 10, 14, 16, stop, HEIGHT),
            (-10, -5.3, 16, 22.3, stop, HEIGHT), (5.3, 10, 16, 22.3, stop, HEIGHT),
            (-10, -3.3, 22.3, 25, stop, HEIGHT), (3.3, 10, 22.3, 25, stop, HEIGHT)]


def hanger_boxes():
    # After printing, locate this part at x=0, y=16, z=91 relative to the stand.
    return [(-5, 5, CLEARANCE, 6, 0, ENGAGEMENT),
            (-3, 3, 6, 14, 0, 4), (-17, 17, 14, 25, 0, 4)]


def hanger_openings():
    # Center opening routes the harness. Side slots take a small cable tie.
    return [(-6.5, 6.5, 17, 22, 0, 4), (-13, -10, 17, 22, 0, 4), (10, 13, 17, 22, 0, 4)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('rayli_set'))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    write_stl(round_base_holes(stand_boxes(), 3.6), args.output / 'SHT31_rayli_stand.stl')
    write_stl(mesh(hanger_boxes(), hanger_openings()), args.output / 'SHT31_T_adaptor.stl')


if __name__ == '__main__':
    main()
