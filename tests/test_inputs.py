"""Directory, glob and pre-commit inputs."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from component_manifest_lint.cli import main  # noqa: E402

WEAK = ROOT / "fixtures" / "order-desk.weak.yaml"


def run(*arguments):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(arguments))
    return code, out.getvalue(), err.getvalue()


class InputTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "sub").mkdir()
        shutil.copy(WEAK, self.root / "sub" / "b.yml")
        shutil.copy(WEAK, self.root / "a.yaml")
        (self.root / "broken.yaml").write_text("a: [", encoding="utf-8")

    def files(self, *arguments):
        code, out, err = run("--format", "json", *arguments)
        return code, [Path(row["file"]).name for row in json.loads(out)], err

    def test_directory_is_walked_in_order_and_broken_files_are_skipped(self):
        code, names, err = self.files(str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(list(dict.fromkeys(names)), ["a.yaml", "b.yml"])
        self.assertIn("warning: skipped", err)

    def test_exclude_and_glob(self):
        self.assertEqual(set(self.files(str(self.root), "--exclude", "sub/*")[1]), {"a.yaml"})
        self.assertEqual(set(self.files(str(self.root / "a*.yaml"))[1]), {"a.yaml"})

    def test_explicit_broken_file_stays_an_error(self):
        self.assertEqual(run(str(self.root / "broken.yaml"))[0], 2)

    def test_nothing_to_check_is_an_error_not_a_pass(self):
        self.assertEqual(run(str(self.root), "--exclude", "*")[0], 2)
        self.assertEqual(run(str(self.root / "*.nothing"))[0], 2)

    def test_schema_stays_in_the_package(self):
        self.assertTrue((ROOT / "src" / "component_manifest_lint" / "schema.json").is_file())
        self.assertIn('component_manifest_lint = ["schema.json"]', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    def test_hook_definition(self):
        hooks = (ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
        self.assertIn("- id: component-manifest-lint\n", hooks)
        self.assertIn("entry: component-manifest-lint\n", hooks)


if __name__ == "__main__":
    unittest.main()
