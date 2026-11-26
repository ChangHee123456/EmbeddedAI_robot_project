"""Build a vector A4 sheet; standard library only. Does not access hardware."""
import ast
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATTERN_SOURCE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "inspect_printed_markers.py")
# Read the constants without importing OpenCV or opening any device.
with open(PATTERN_SOURCE, encoding="utf-8") as source:
    tree = ast.parse(source.read())
TEMPLATES = next(ast.literal_eval(node.value) for node in tree.body
                 if isinstance(node, ast.Assign) and
                 any(isinstance(target, ast.Name) and target.id == "TEMPLATES"
                     for target in node.targets))

PT = 72.0 / 25.4


def build(layout, path):
    width, height = layout["page_size_mm"]
    content = []

    def rect(x, y, w, h, gray=0):
        content.append("%.3f g %.3f %.3f %.3f %.3f re f" %
                       (gray, x*PT, y*PT, w*PT, h*PT))

    def line(x1, y1, x2, y2, gray=0, pen=.2):
        content.append("%.3f G %.3f w %.3f %.3f m %.3f %.3f l S" %
                       (gray, pen*PT, x1*PT, y1*PT, x2*PT, y2*PT))

    def text(x, y, value, size=9):
        value = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        content.append("0 g BT /F1 %s Tf %.3f %.3f Td (%s) Tj ET" %
                       (size, x*PT, y*PT, value))

    def paper_xy(x, y):
        return width / 2.0 + layout["sheet_center_y_mm"] - y, x - layout["near_edge_x_mm"]

    text(10, 199, "DOFBOT  |  COMPACT FOUR MARKERS  |  A4 LANDSCAPE  |  ACTUAL SIZE 100%", 12)
    text(10, 193, "Layout v1: ID0/3 X=160; ID1/2 X=250; Y=+/-55 mm. Black marker size: 30 x 30 mm.", 9)
    text(10, 187, "Use the matching compact layout.json. Keep the entire page flat. Do not use the original WORLD values.", 9)
    # All marker cells are vector rectangles. Leave a 5 mm plain-white quiet zone.
    side = layout["marker_black_side_mm"]
    for key, xy in sorted(layout["marker_world_centers_mm"].items()):
        marker_id = int(key)
        cx, cy = paper_xy(*xy)
        x, y = cx-side/2, cy-side/2
        rect(x-5, y-5, side+10, side+10, 1)
        for row, cells in enumerate(TEMPLATES[marker_id]):
            for col, bit in enumerate(cells):
                if bit == "0":
                    rect(x+col*side/6, y+(5-row)*side/6, side/6, side/6)
        text(x-2, y-9, "ID%d  X=%g  Y=%+g mm" % (marker_id, xy[0], xy[1]), 9)

    # Extra points are intentionally excluded from the homography fit.
    for index, xy in enumerate(layout["check_points_mm"]):
        x, y = paper_xy(*xy)
        line(x-2, y, x+2, y, pen=.25)
        line(x, y-2, x, y+2, pen=.25)
        text(x+3, y+2, "C%d (%g,%+g)" % (index+1, xy[0], xy[1]), 7)
    # Physically measure this ruler and the black squares before calibration.
    line(98.5, 28, 198.5, 28, pen=.35)
    for offset in range(0, 101, 10):
        x = 98.5 + offset
        line(x, 26, x, 30, pen=.25)
    text(115, 20, "CHECK THIS LINE: 100 mm", 9)
    text(35, 8, "ROBOT SIDE - BASE ROTATION AXIS TO THIS PAPER EDGE = 100 mm", 11)
    line(148.5, 6, 148.5, 1, pen=.35)
    line(148.5, 1, 146.5, 4, pen=.35)
    line(148.5, 1, 150.5, 4, pen=.35)

    stream = ("\n".join(content)+"\n").encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.6f %.6f] "
         "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>" %
         (width*PT, height*PT)).encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ("<< /Length %d >>\nstream\n" % len(stream)).encode("ascii")+stream+b"endstream",
    ]
    result = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(("%d 0 obj\n" % index).encode("ascii")+obj+b"\nendobj\n")
    xref = len(result)
    result.extend(("xref\n0 %d\n0000000000 65535 f \n" % (len(objects)+1)).encode("ascii"))
    for offset in offsets[1:]:
        result.extend(("%010d 00000 n \n" % offset).encode("ascii"))
    result.extend(("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" %
                   (len(objects)+1, xref)).encode("ascii"))
    with open(path, "wb") as output:
        output.write(result)


if __name__ == "__main__":
    with open(os.path.join(HERE, "layout.json"), encoding="utf-8") as source:
        spec = json.load(source)
    destination = os.path.join(HERE, "DOFBOT_A4_4markers_100mm.pdf")
    build(spec, destination)
    print(destination)
