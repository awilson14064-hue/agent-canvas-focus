"""Synthetic, terminal-free checks for the visual tool reference."""

import unittest

if __package__:
    from .native_content import _EVENTS, _EXAMPLES, _TOOLS, _inspected
    from .tool_gallery import (
        COUNT,
        NAMES,
        event_for,
        gallery,
        gallery_hits,
        grid,
        grid_hits,
        page_step,
    )
else:
    from native_content import _EVENTS, _EXAMPLES, _TOOLS, _inspected
    from tool_gallery import (
        COUNT,
        NAMES,
        event_for,
        gallery,
        gallery_hits,
        grid,
        grid_hits,
        page_step,
    )


class ToolGalleryTests(unittest.TestCase):
    def render(self, i, w=45, h=10, phase=0, draw=gallery):
        cells = [[" "] * w for _ in range(h)]

        def put(x, y, s, tone):
            self.assertTrue(0 <= x < w and 0 <= y < h and x + len(s) <= w, (x, y, s, w, h))
            self.assertIn(tone, ("ink", "accent", "dim", "peer", "success", "warn"))
            cells[y][x : x + len(s)] = list(s)

        draw(put, i, w, h, phase)
        return ["".join(line) for line in cells]

    def test_laptop_shows_full_copy_and_distinct_illustrations(self):
        icons = set()
        for i, (name, (_, description)) in enumerate(_TOOLS.items()):
            with self.subTest(name=name):
                rows = self.render(i)
                icons.add(tuple(row[:13] for row in rows[:6]))
                caption = " ".join(" ".join(row[15:] for row in rows[:6]).split())
                self.assertIn(name.upper(), caption)
                self.assertIn(description, caption)
                self.assertIn("EXAMPLE", caption)
                self.assertIn(_EXAMPLES[name], caption)
                self.assertIn(f"{i + 1:02} / {COUNT}", caption)
                self.assertEqual(rows[6].count("●"), 1)
        self.assertEqual(len(icons), len(_TOOLS))

    def test_call_context_fits_without_moving_gallery_navigation(self):
        def card(put, index, w, h, phase):
            gallery(put, index, w, h, phase, "Selected  ·  12:30:00",
                    "WebFetch · docs.example.org/…/reference")

        for w, h in ((12, 4), (24, 6), (38, 9), (45, 10), (60, 14)):
            index = NAMES.index("Web fetch")
            rows = self.render(index, w, h, draw=card)
            original = self.render(index, w, h)
            for x, y in gallery_hits(w, h, index):
                self.assertEqual(rows[y][x], original[y][x])
            if w >= 45:
                self.assertIn("docs.example.org/…/reference", "".join(rows))

    def test_dots_and_neighbor_tiles_select_exact_targets(self):
        total = COUNT
        for i in range(total):
            hits = gallery_hits(45, 10, i)
            rows = self.render(i)
            dots = [(x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c in "·●"]
            self.assertEqual([hits[xy] for xy in dots], list(range(total)))
            self.assertEqual(rows[dots[i][1]][dots[i][0]], "●")
            for y in (7, 8, 9):
                self.assertEqual(hits[0, y], (i - 1) % total)
                self.assertEqual(hits[44, y], (i + 1) % total)
            self.assertNotIn((10, 2), hits)

    def test_tiny_short_and_wide(self):
        for w, h in (
            (0, 0),
            (1, 1),
            (3, 4),
            (11, 5),
            (20, 7),
            (29, 9),
            (34, 10),
            (39, 10),
            (44, 11),
            (70, 16),
            (96, 24),
        ):
            for i in (-1, 0, 9, 24, COUNT):
                with self.subTest(w=w, h=h, index=i):
                    rows = self.render(i, w, h)
                    hits = gallery_hits(w, h, i)
                    for (x, y), target in hits.items():
                        self.assertTrue(0 <= x < w and 0 <= y < h)
                        self.assertIn(target, range(COUNT))
                    if w >= 20:
                        self.assertIn(NAMES[i % COUNT].upper(), " ".join(rows))
                        self.assertEqual(hits[w - 1, h - 1], (i + 1) % COUNT)

    def test_every_diagram_selector_matches_its_card_and_has_no_observations(self):
        expected = tuple(_TOOLS) + tuple(event[0] for event in _EVENTS.values())
        self.assertEqual(NAMES, expected)
        self.assertEqual(COUNT, 26)
        for index, name in enumerate(NAMES):
            event = event_for(index)
            self.assertEqual(_inspected(event)[0], name)
            self.assertEqual(set(event), {"kind", "toolName"} if name in _TOOLS else {"kind"})
            event["peer"] = "private"
            self.assertNotIn("peer", event_for(index))

    def test_lifecycle_cards_also_have_complete_explanations_and_examples(self):
        for name, _, line in _EVENTS.values():
            rows = self.render(NAMES.index(name))
            caption = " ".join(" ".join(row[15:] for row in rows[:6]).split())
            self.assertIn(name.upper(), caption)
            self.assertIn(line, caption)
            self.assertIn("EXAMPLE", caption)
            self.assertTrue(caption.endswith("."), caption)
            self.assertNotIn("…", caption)

    def test_eight_tiles_per_laptop_page_with_wrapped_absolute_selection(self):
        self.assertEqual(page_step(45, 10), 8)
        for i in range(-1, COUNT + 1):
            rows = self.render(i, draw=grid)
            hits = grid_hits(45, 10, i)
            base = i % COUNT // 8 * 8
            expected = set(range(base, min(base + 8, COUNT)))
            self.assertEqual(set(hits.values()), expected)
            self.assertEqual(len(hits), 450)
            marked = {
                (x, y) for y, row in enumerate(rows) for x, ch in enumerate(row) if ch in "╭╮╰╯"
            }
            self.assertEqual(len(marked), 4)
            self.assertEqual({hits[pos] for pos in marked}, {i % COUNT})
            for target in expected:
                cells = "".join(rows[y][x] for (x, y), j in hits.items() if j == target)
                self.assertRegex(cells, "[⠁-⣿]")
                self.assertRegex(cells, "[A-Za-z]")
                self.assertNotIn("…", cells)

    def test_grid_adapts_to_body_and_every_entry_is_reachable(self):
        for w, h in ((0, 0), (1, 1), (8, 4), (30, 6), (37, 12), (60, 15), (99, 30)):
            step = page_step(w, h)
            self.assertGreaterEqual(step, 1)
            visited = []
            for i in range(0, COUNT, step):
                self.render(i, w, h, draw=grid)
                hits = grid_hits(w, h, i)
                self.assertEqual(len(hits), w * h)
                visited.extend(sorted(set(hits.values())))
            self.assertEqual(visited, list(range(COUNT)) if w and h else [])

    def test_index_wrap_and_still_frame(self):
        self.assertEqual(self.render(-1), self.render(COUNT - 1))
        self.assertEqual(self.render(0), self.render(COUNT))


if __name__ == "__main__":
    unittest.main()
