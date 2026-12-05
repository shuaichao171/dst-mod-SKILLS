"""Numeric SCML validation on synthetic XML/PNG headers; no game assets required."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "analyze_scml.py"
SPEC = importlib.util.spec_from_file_location("analyze_scml_numbers", SCRIPT)
analyzer = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = analyzer
SPEC.loader.exec_module(analyzer)


class NumericValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "part.png").write_bytes(
            b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 7, 9))

    def fixture(self):
        return ET.fromstring('''<spriter_data scml_version="1.0">
  <folder id="0"><file id="0" name="part.png" width="7" height="9" pivot_x="-0.25" pivot_y="1.5"/></folder>
  <entity id="0"><animation id="0" name="idle" length="10.5">
    <mainline><key id="0" time="0.25">
      <bone_ref id="0" timeline="0" key="0" parent="-1"/>
      <object_ref id="0" timeline="1" key="0" parent="0"/>
    </key></mainline>
    <timeline id="0" object_type="bone"><key id="0" time="0"><bone x="-1.25" scale_x="-1"/></key></timeline>
    <timeline id="1"><key id="0" time="0"><object folder="0" file="0" x="2.5" scale_x="-2" pivot_y="1.5"/></key></timeline>
  </animation></entity>
</spriter_data>''')

    def write(self, tree, name="case.scml"):
        path = self.root / name
        ET.ElementTree(tree).write(path, encoding="utf-8", xml_declaration=True)
        return path

    def summary(self, tree):
        return analyzer.summarize([self.write(tree)], True)

    def test_legal_scoped_ids_negative_scales_pivots_and_fractional_time_survive(self):
        summary = self.summary(self.fixture())
        self.assertEqual(summary["parse_errors"], [])
        self.assertEqual(summary["totals"]["validation_issues"], 0)
        self.assertEqual(summary["totals"]["negative_scale_objects"], 1)
        self.assertEqual(summary["totals"]["pivots_outside"], 1)
        self.assertEqual(summary["median_animation_length_ms"], 10.5)

    def test_numeric_id_aliases_resolve_consistently_in_every_reference(self):
        tree = self.fixture()
        tree.find("folder").set("id", "+0002")
        tree.find("folder/file").set("id", " 04 ")
        bone, sprite = tree.findall("entity/animation/timeline")
        bone.set("id", "0008")
        bone.find("key").set("id", "+003")
        sprite.set("id", "+009")
        sprite.find("key").set("id", "0006")
        bone_ref = tree.find("entity/animation/mainline/key/bone_ref")
        bone_ref.set("id", " +0005 ")
        bone_ref.set("timeline", "8")
        bone_ref.set("key", "3")
        bone_ref.set("parent", " -01 ")
        ref = tree.find("entity/animation/mainline/key/object_ref")
        ref.set("timeline", "09")
        ref.set("key", "6")
        ref.set("parent", "5")
        obj = sprite.find("key/object")
        obj.set("folder", "2")
        obj.set("file", "+4")
        summary = self.summary(tree)
        self.assertEqual(summary["parse_errors"], [])
        self.assertEqual(summary["totals"]["validation_issues"], 0)

    def test_invalid_declaration_ids_cannot_pass_any_supported_scope(self):
        paths = ["folder", "folder/file", "entity", "entity/animation", "entity/animation/mainline/key",
                 "entity/animation/timeline", "entity/animation/timeline/key",
                 "entity/animation/mainline/key/bone_ref", "entity/animation/mainline/key/object_ref"]
        for path in paths:
            for value in (None, "", "-1", "bad", "1.5", "1e0", "NaN", "Inf"):
                with self.subTest(path=path, value=value):
                    tree = self.fixture()
                    node = tree.find(path)
                    if value is None:
                        del node.attrib["id"]
                    else:
                        node.set("id", value)
                    summary = self.summary(tree)
                    self.assertEqual(summary["parse_errors"], [])
                    self.assertGreater(summary["totals"]["invalid_or_duplicate_ids"], 0)
                    self.assertGreater(summary["totals"]["validation_issues"], 0)

    def test_duplicate_numeric_aliases_detected_only_within_their_scope(self):
        paths = ["folder", "folder/file", "entity", "entity/animation", "entity/animation/mainline/key",
                 "entity/animation/timeline", "entity/animation/timeline/key",
                 "entity/animation/mainline/key/bone_ref", "entity/animation/mainline/key/object_ref"]
        for path in paths:
            with self.subTest(path=path):
                tree = self.fixture()
                node = tree.find(path)
                duplicate = copy.deepcopy(node)
                duplicate.set("id", "+00")
                parent_path = path.rpartition("/")[0]
                parent = tree.find(parent_path) if parent_path else tree
                parent.append(duplicate)
                self.assertEqual(self.summary(tree)["totals"]["invalid_or_duplicate_ids"], 1)

    def test_bad_reference_cannot_match_the_same_bad_declaration(self):
        tree = self.fixture()
        tree.find("folder/file").set("id", "bad")
        tree.find("entity/animation/timeline/key/object").set("file", "bad")
        summary = self.summary(tree)
        self.assertEqual(summary["totals"]["invalid_or_duplicate_ids"], 1)
        self.assertEqual(summary["totals"]["broken_references"], 1)

    def test_malformed_required_references_and_parent_are_broken(self):
        fields = [("entity/animation/mainline/key/object_ref", "timeline"),
                  ("entity/animation/mainline/key/object_ref", "key"),
                  ("entity/animation/mainline/key/object_ref", "parent"),
                  ("entity/animation/timeline/key/object", "folder"),
                  ("entity/animation/timeline/key/object", "file")]
        for path, field in fields:
            for value in ("", "bad", "1.5", "-2", "nan"):
                with self.subTest(path=path, field=field, value=value):
                    tree = self.fixture()
                    tree.find(path).set(field, value)
                    self.assertGreater(self.summary(tree)["totals"]["broken_references"], 0)

    def test_very_long_ids_need_no_float_or_integer_conversion(self):
        value = "9" * 5000
        tree = self.fixture()
        tree.find("folder").set("id", value)
        tree.find("entity/animation/timeline/key/object").set("folder", "+000" + value)
        self.assertEqual(self.summary(tree)["totals"]["validation_issues"], 0)

    def test_dimensions_reject_fractional_nonfinite_invalid_or_overflow_values(self):
        values = (None, "", "0", "-1", "7.5", "7.0000000000000000000000000000001", "NaN", "Inf",
                  "-Infinity", "1e309", "1e" + "9" * 1000, "bad", "1_0")
        for field in ("width", "height"):
            for value in values:
                with self.subTest(field=field, value=value):
                    tree = self.fixture()
                    image = tree.find("folder/file")
                    if value is None:
                        del image.attrib[field]
                    else:
                        image.set(field, value)
                    summary = self.summary(tree)
                    self.assertEqual(summary["parse_errors"], [])
                    self.assertEqual(summary["totals"]["invalid_image_dimensions"], 1)

    def test_integral_numeric_dimensions_do_not_round_or_truncate(self):
        for width in ("7", "+007", " 7.0 ", "7e0", "0.7e1"):
            with self.subTest(width=width):
                tree = self.fixture()
                tree.find("folder/file").set("width", width)
                self.assertEqual(self.summary(tree)["totals"]["validation_issues"], 0)
        self.assertEqual(analyzer.image_dimension("9007199254740993"), 9007199254740993)

    def test_bad_pivots_and_sprite_bone_transforms_are_single_file_errors(self):
        good = self.write(self.fixture(), "good.scml")
        fields = [("folder/file", field) for field in ("pivot_x", "pivot_y")]
        fields += [("entity/animation/timeline/key/" + tag, field) for tag in ("object", "bone")
                   for field in ("x", "y", "scale_x", "scale_y", "angle", "a", "pivot_x", "pivot_y")]
        for path, field in fields:
            for value in ("NaN", "Inf", "1e309", "bad", "1_0"):
                with self.subTest(path=path, field=field, value=value):
                    tree = self.fixture()
                    tree.find(path).set(field, value)
                    bad = self.write(tree, "bad.scml")
                    summary = analyzer.summarize([bad, good], True)
                    self.assertEqual(summary["files_parsed"], 1)
                    self.assertEqual(len(summary["parse_errors"]), 1)
                    self.assertIn(field, summary["parse_errors"][0]["error"])
                    json.dumps(summary, allow_nan=False)

    def test_timing_overflow_does_not_abort_batch(self):
        good = self.write(self.fixture(), "good.scml")
        tree = self.fixture()
        animation = tree.find("entity/animation")
        animation.set("length", "1e308")
        animation.set("interval", "1e-308")
        summary = analyzer.summarize([self.write(tree, "overflow.scml"), good], True)
        self.assertEqual(summary["files_parsed"], 1)
        self.assertEqual(len(summary["parse_errors"]), 1)
        json.dumps(summary, allow_nan=False)

    def test_cli_reports_bad_file_and_keeps_good_file(self):
        self.write(self.fixture(), "good.scml")
        tree = self.fixture()
        tree.find("folder/file").set("width", "7.5")
        self.write(tree, "fractional.scml")
        tree = self.fixture()
        tree.find("folder/file").set("pivot_x", "NaN")
        self.write(tree, "nan.scml")
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.root), "--json"],
                                capture_output=True, text=True, encoding="utf-8", timeout=10,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.assertEqual(result.returncode, 1, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual((summary["files_found"], summary["files_parsed"]), (3, 2))
        self.assertEqual(len(summary["parse_errors"]), 1)
        self.assertEqual(summary["totals"]["invalid_image_dimensions"], 1)


if __name__ == "__main__":
    unittest.main()
