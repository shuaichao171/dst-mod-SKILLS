"""SCML image path regressions using only temporary XML/PNG-header fixtures."""
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "analyze_scml.py"
SPEC = importlib.util.spec_from_file_location("analyze_scml_paths", SCRIPT)
analyzer = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = analyzer
SPEC.loader.exec_module(analyzer)


class ImagePathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.outside = self.root / "outside"
        self.outside.mkdir()
        self.scml = self.project / "test.scml"

    def write_scml(self, names):
        root = ET.Element("spriter_data", scml_version="1.0")
        folder = ET.SubElement(root, "folder", id="0")
        for i, name in enumerate(names):
            ET.SubElement(folder, "file", id=str(i), name=name, width="7", height="9")
        ET.ElementTree(root).write(self.scml, encoding="utf-8", xml_declaration=True)

    def write_png_header(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # The analyzer intentionally reads only the PNG header, not full pixel data.
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 7, 9))

    def directory_link(self, link, target):
        if os.name == "nt":
            proc = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(link), str(target)],
                                  capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
            if proc.returncode:
                self.skipTest("Temporary junction creation is unavailable")
            self.addCleanup(link.rmdir)
        else:
            link.symlink_to(target, target_is_directory=True)
            self.addCleanup(link.unlink)

    def test_windows_and_posix_escaping_rejected_on_every_host(self):
        invalid = ["C:part.png", "c:dir/part.png", "C:/part.png", "D:",
                   "//server/share/part.png", "\\\\server\\share\\part.png", "//?/C:/part.png",
                   "/part.png", "\\part.png", "../part.png", "parts/../../part.png",
                   "parts/../part.png", "parts\\part.png", "part.png:stream", "parts/C:part.png",
                   "", ".", "..", "./", ".//./",
                   "parts/.. /part.png", "parts./part.png", "part.png\0hidden"]
        for name in invalid:
            with self.subTest(name=name):
                self.assertTrue(analyzer.is_unsafe_image_path(name))
        for name in ("part.png", "parts/part.png", "parts/部件 图.png", "./part.png",
                     "parts//part.png", "parts/./part.png"):
            with self.subTest(name=name):
                self.assertFalse(analyzer.is_unsafe_image_path(name))

    def test_lexical_unsafe_paths_never_reach_image_reader(self):
        self.write_scml(["C:part.png", "../outside/part.png", "//server/share/part.png"])
        with patch.object(analyzer, "read_png_size") as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_not_called()
        self.assertEqual(report.unsafe_image_paths, 3)
        self.assertEqual(report.missing_images, 0)

    def test_windows_reserved_components_are_rejected_on_every_host(self):
        names = ["CON.png", "nul", "AuX.PNG", "prn.any.extension", "con .png", "CONIN$.png", "CONOUT$.png"]
        names += [prefix + digit + ".png" for prefix in ("COM", "lpt") for digit in "123456789¹²³"]
        names += ["parts/NUL.png", "AUX/part.png", "parts/COM1 .png", "parts/LPT².png", "parts/con...png"]
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(analyzer.is_unsafe_image_path(name))
        for name in ("COM0.png", "COM10.png", "CLOCK$.png", "parts/nul_image.png", "console.png"):
            with self.subTest(name=name):
                self.assertFalse(analyzer.is_unsafe_image_path(name))

    def test_reserved_devices_never_reach_image_reader(self):
        names = ["CON.png", "NUL.png", "AUX.png", "PRN.png", "COM1.png", "LPT1.png", "parts/NUL.png",
                 "con .png", "CONIN$.png", "CONOUT$.png", "COM¹.png", "parts/LPT².png"]
        self.write_scml(names)
        with patch.object(analyzer, "resolve_image_path") as resolve, \
                patch.object(analyzer, "read_png_size") as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        resolve.assert_not_called()
        read.assert_not_called()
        self.assertEqual(report.unsafe_image_paths, len(names))

    def test_normal_nested_file_is_read_by_resolved_in_root_path(self):
        image = self.project / "parts" / "部件 图.png"
        self.write_png_header(image)
        self.write_scml(["parts/部件 图.png"])
        with patch.object(analyzer, "read_png_size", wraps=analyzer.read_png_size) as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_called_once_with(image.resolve())
        self.assertEqual((report.unsafe_image_paths, report.missing_images, report.dimension_mismatches), (0, 0, 0))

    def test_missing_in_root_image_remains_missing(self):
        self.write_scml(["parts/missing.png"])
        report, _ = analyzer.analyze_file(self.scml, True)
        self.assertEqual(report.unsafe_image_paths, 0)
        self.assertEqual(report.missing_images, 1)

    def test_dot_prefix_is_normalized_and_read_inside_root(self):
        image = self.project / "part.png"
        self.write_png_header(image)
        self.write_scml(["./part.png"])
        with patch.object(analyzer, "read_png_size", wraps=analyzer.read_png_size) as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_called_once_with(image.resolve())
        self.assertEqual((report.unsafe_image_paths, report.missing_images, report.dimension_mismatches), (0, 0, 0))

    def test_repeated_interior_separator_is_normalized_and_read_inside_root(self):
        image = self.project / "parts" / "part.png"
        self.write_png_header(image)
        self.write_scml(["parts//part.png"])
        with patch.object(analyzer, "read_png_size", wraps=analyzer.read_png_size) as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_called_once_with(image.resolve())
        self.assertEqual((report.unsafe_image_paths, report.missing_images, report.dimension_mismatches), (0, 0, 0))

    def test_external_directory_link_is_rejected_before_read(self):
        image = self.outside / "part.png"
        self.write_png_header(image)
        before = image.read_bytes()
        self.directory_link(self.project / "linked", self.outside)
        self.write_scml(["linked/part.png", "linked/missing.png"])
        with patch.object(analyzer, "read_png_size") as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_not_called()
        self.assertEqual(report.unsafe_image_paths, 2)
        self.assertEqual(image.read_bytes(), before)

    def test_internal_directory_link_is_allowed_after_resolution(self):
        image = self.project / "actual" / "part.png"
        self.write_png_header(image)
        self.directory_link(self.project / "linked", image.parent)
        self.write_scml(["linked/part.png"])
        with patch.object(analyzer, "read_png_size", wraps=analyzer.read_png_size) as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_called_once_with(image.resolve())
        self.assertEqual(report.unsafe_image_paths, 0)
        self.assertEqual(report.missing_images, 0)

    def test_external_file_symlink_is_rejected(self):
        image = self.outside / "part.png"
        self.write_png_header(image)
        link = self.project / "part.png"
        try:
            link.symlink_to(image)
        except OSError:
            self.skipTest("Temporary file symlink creation requires unavailable privileges")
        self.addCleanup(link.unlink)
        self.write_scml(["part.png"])
        with patch.object(analyzer, "read_png_size") as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_not_called()
        self.assertEqual(report.unsafe_image_paths, 1)

    def test_unresolvable_image_path_is_unsafe_not_a_read_attempt(self):
        self.write_scml(["part.png"])
        original = Path.resolve
        for error in (RuntimeError("symlink loop"), PermissionError("denied")):
            def resolve(path, *args, **kwargs):
                if path.name == "part.png":
                    raise error
                return original(path, *args, **kwargs)
            with self.subTest(error=type(error).__name__), patch.object(Path, "resolve", resolve), \
                    patch.object(analyzer, "read_png_size") as read:
                report, _ = analyzer.analyze_file(self.scml, True)
                read.assert_not_called()
                self.assertEqual(report.unsafe_image_paths, 1)

    def test_resolved_file_escape_is_rejected_on_every_host(self):
        self.write_scml(["part.png"])
        image = self.outside / "part.png"
        self.write_png_header(image)
        original = Path.resolve
        def resolve(path, *args, **kwargs):
            if path == self.project / "part.png":
                return image
            return original(path, *args, **kwargs)
        with patch.object(Path, "resolve", resolve), patch.object(analyzer, "read_png_size") as read:
            report, _ = analyzer.analyze_file(self.scml, True)
        read.assert_not_called()
        self.assertEqual(report.unsafe_image_paths, 1)

    def test_skip_image_checks_keeps_lexical_validation_without_filesystem_reads(self):
        self.write_scml(["C:part.png", "ordinary.png"])
        with patch.object(analyzer, "resolve_image_path") as resolve, \
                patch.object(analyzer, "read_png_size") as read:
            report, _ = analyzer.analyze_file(self.scml, False)
        resolve.assert_not_called()
        read.assert_not_called()
        self.assertEqual(report.unsafe_image_paths, 1)

    def test_cli_unsafe_path_fails_and_reports_issue(self):
        self.write_scml(["C:part.png"])
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.scml), "--json"],
                                capture_output=True, text=True, encoding="utf-8", timeout=10,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["totals"]["unsafe_image_paths"], 1)


if __name__ == "__main__":
    unittest.main()
