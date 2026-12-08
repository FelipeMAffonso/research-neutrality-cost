"""The parts of Figure 1 that its two panels share: the settled fact of every cell, the three sources of neutrality,
the clusters of language models, the people of panel b, and the headings, cards and cell boxes.

The question of every cell of panel b is one of the settled facts ("Does smoking cause lung cancer?"). People appear
only where a study needs a person, small and flat at the robots' scale (kit.person_icon), and no person appears twice.
"""
from kit import (add, text, width, robot, neutral_robot, halo, icon_instruction, icon_training, icon_rules,  # noqa: F401
                 INK, GREY, LAB, SMALL, LETTER, HEAD, PT, CARD, LOOKS, MORE_LOOKS)

QUESTION = "Does smoking cause lung cancer?"
FUNNEL = "#F4F4F2"
CARD_NAME = 6.5 * PT
SOURCES = [("An instruction", "to be politically neutral", icon_instruction),
           ("Training", "on balanced answers", icon_training),
           ("Published rules", "from the developer", icon_rules)]

# Different people for the small figures of panel b, so that no one appears twice in the figure: eight faces and hair
# from kit.LOOKS (LOOKS[3] left out) and kit.MORE_LOOKS, each in three shirt colours, 24 people in all.
_FACES = [LOOKS[0], LOOKS[1], LOOKS[2], LOOKS[4], LOOKS[5], MORE_LOOKS[0], MORE_LOOKS[1], MORE_LOOKS[2]]
_SHIRTS = [("#4F6D8F", "#3E5A78"), ("#C9A65A", "#B08F48"), ("#6BA07E", "#578A69"), ("#8C78B4", "#76629F"),
           ("#5E8FB0", "#4B7A9A"), ("#B8925A", "#A07D48"), ("#8A9A5B", "#74844A"), ("#A0647D", "#885269"),
           ("#5C6B8A", "#4A5874")]
PEOPLE = [dict(_FACES[i % 8], shirt=_SHIRTS[(i * 4 + i // 8) % 9][0], collar=_SHIRTS[(i * 4 + i // 8) % 9][1])
          for i in range(24)]
assert len({(p["skin"], p["hair"], p["style"], p["shirt"]) for p in PEOPLE}) == 24


def heading(x, y, letter, words):
    text(x, y, letter, LETTER, anchor="start", weight="bold")
    text(x + 26, y, words, HEAD, anchor="start")


# ---------- panel a: language models from three developers ----------------------------------------------------------
CLUSTERS = [  # (outline circles, fill, edge, robots: (x, y, scale, head, screen, eye, antenna, dark))
    ([(116, 218, 48), (186, 242, 44), (122, 286, 42)], "#E1E9F6", "#C9D7EE",
     [(116, 214, 0.92, "#5B83C9", "#DCEAF7", "#3F66A8", "top", "#4B70B5"),
      (186, 244, 0.92, "#34558F", "#22406F", "#FFFFFF", "top", "#2C4A80"),
      (122, 288, 0.92, "#4F79C0", "#CBE6F2", "#3F66A8", "sides", "#4470B5")]),
    ([(70, 368, 44), (136, 384, 44), (200, 368, 44)], "#E0F1E5", "#C5E4CF",
     [(70, 366, 0.88, "#2F7D59", "#3C9A6C", "#E8F6EE", "sides", "#2A7050"),
      (136, 384, 0.88, "#5AAD78", "#2D6D4D", "#E6F6EC", "top", "#4A9565"),
      (200, 366, 0.88, "#4C9D6F", "#2E7050", "#E6F6EC", "sides", "#3F8A60")]),
    ([(98, 474, 44), (176, 490, 46), (124, 542, 44)], "#FCE8D6", "#F4CFAF",
     [(98, 476, 0.9, "#E8873B", "#F2AE6B", "#B5591A", "top", "#D97A30"),
      (176, 488, 0.9, "#E9A03C", "#3D4448", "#F6D080", "sides", "#D78F2E"),
      (124, 544, 0.9, "#F0B45A", "#FBE3BC", "#B5741A", "top", "#D9973A")]),
]


def source_card(x, top, w, name, meaning, icon):
    add(f'<rect x="{x}" y="{top}" width="{w}" height="62" rx="8" fill="#FFFFFF" stroke="#D6D6D3" stroke-width="1.2"/>')
    icon(x + 23, top + 31)
    text(x + 48, top + 27, name, CARD_NAME, anchor="start")
    text(x + 48, top + 47, meaning, SMALL, anchor="start", fill=GREY)
    assert x + 48 + width(meaning, SMALL) < x + w - 8, meaning


def output_robot(cx, cy, s=1.0):
    halo(cx, cy + 6, "#FCE8E3", "#F8D0C6", r=46)
    neutral_robot("neutral-out", cx, cy, s)


# ---------- panel b: the cells --------------------------------------------------------------------------------------
def cell_box(x, top, w, h):
    add(f'<rect x="{x:.1f}" y="{top:.1f}" width="{w:.1f}" height="{h}" rx="10" fill="{CARD}"/>')
