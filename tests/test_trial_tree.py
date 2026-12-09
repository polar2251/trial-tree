"""Unit tests for the zero-dependency trial_tree CLI engine."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "trial-tree" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import trial_tree  # noqa: E402


class TestTrialTree(unittest.TestCase):
    def test_init_render_validate_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp) / "docs"
            self.assertEqual(
                trial_tree.main(
                    ["init", str(docs), "--project", "TestProj", "--canvas", "--obsidian-config"]
                ),
                0,
            )
            self.assertTrue((docs / "tree.json").exists())
            self.assertTrue((docs / "TREE.svg").exists())
            self.assertTrue((docs / "TREE.canvas").exists())
            self.assertTrue((docs / "OVERVIEW.md").exists())
            self.assertTrue((docs / "TRIALS.md").exists())
            self.assertTrue((Path(tmp) / ".obsidian" / "app.json").exists())

            self.assertEqual(trial_tree.main(["render", str(docs), "--canvas"]), 0)
            self.assertEqual(trial_tree.main(["validate", str(docs), "--strict"]), 0)

    def test_validate_catches_overlap_and_broken_wikilink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp) / "docs"
            trial_tree.main(["init", str(docs), "--project", "BrokenProj", "--canvas"])
            canvas_path = docs / "TREE.canvas"
            canvas = json.loads(canvas_path.read_text(encoding="utf-8"))
            # Inject an overlapping card with a broken wikilink
            canvas["nodes"].append(
                {
                    "id": "bad_card",
                    "type": "text",
                    "x": 0,
                    "y": 0,
                    "width": 340,
                    "height": 135,
                    "color": "#7C3238",
                    "text": "### Bad\nOverlap\n\n[[TRIALS#NonExistentHeading|→ log]]",
                }
            )
            canvas_path.write_text(json.dumps(canvas), encoding="utf-8")
            self.assertEqual(trial_tree.main(["validate", str(docs)]), 1)

    def test_archive_moves_phase_and_leaves_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp) / "docs"
            trial_tree.main(["init", str(docs), "--project", "ArchProj"])
            trials_path = docs / "TRIALS.md"
            extra = (
                "\n---\n\n## T1. Baseline Track\n\n"
                "### T1.1 First Run\n- **Verdict**: PASS\n\n"
                "---\n\n## T2. Next Track\n\n### T2.1 Second Run\n- **Verdict**: PASS\n"
            )
            trials_path.write_text(
                trials_path.read_text(encoding="utf-8") + extra, encoding="utf-8"
            )
            self.assertEqual(
                trial_tree.main(["archive", str(docs), "--phase", "T1"]), 0
            )
            arch_file = docs / "archive" / "T1.md"
            self.assertTrue(arch_file.exists())
            self.assertIn("T1.1 First Run", arch_file.read_text(encoding="utf-8"))
            updated = trials_path.read_text(encoding="utf-8")
            self.assertIn("[[archive/T1|T1.md]]", updated)
            self.assertIn("## T2. Next Track", updated)
            # Second archive of same phase must fail without overwriting original archive
            self.assertEqual(
                trial_tree.main(["archive", str(docs), "--phase", "T1"]), 1
            )
            self.assertIn("T1.1 First Run", arch_file.read_text(encoding="utf-8"))
            # Path traversal phase must be rejected
            self.assertEqual(
                trial_tree.main(["archive", str(docs), "--phase", "../escape"]), 1
            )

    def test_export_mermaid_and_svg_valid_xml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp) / "docs"
            trial_tree.main(["init", str(docs), "--project", "ExportProj"])
            mmd_out = Path(tmp) / "tree.md"
            svg_out = Path(tmp) / "tree.svg"
            self.assertEqual(
                trial_tree.main(["export-mermaid", str(docs), "-o", str(mmd_out)]), 0
            )
            self.assertIn("flowchart TD", mmd_out.read_text(encoding="utf-8"))

            self.assertEqual(
                trial_tree.main(["export-svg", str(docs), "-o", str(svg_out)]), 0
            )
            root = ET.fromstring(svg_out.read_text(encoding="utf-8"))
            self.assertTrue(root.tag.endswith("svg"))

    def test_wrap_text_preserves_tail_words(self) -> None:
        lines = trial_tree._wrap_text(
            "Lock MRR@10 ≥ 0.72, p95 ≤ 60 ms, Recall@20 ≥ 0.90", 42, 3
        )
        joined = " ".join(lines)
        self.assertIn("0.90", joined)
        self.assertEqual(len(lines), 2)


if __name__ == "__main__":
    unittest.main()
