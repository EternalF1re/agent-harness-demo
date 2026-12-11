import unittest
import importlib.util
from pathlib import Path

SPEC_PATH = Path(__file__).resolve().parents[1] / "agent_harness_demo.py"
spec = importlib.util.spec_from_file_location("agent_harness_demo", SPEC_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class TestToolsValidation(unittest.TestCase):
    def test_validate_location_ok(self):
        ok, cleaned = mod.validate_location("Chengdu")
        self.assertTrue(ok)
        self.assertEqual(cleaned, "Chengdu")

    def test_validate_location_rejects_shell_metacharacters(self):
        ok, msg = mod.validate_location("Chengdu; rm -rf /")
        self.assertFalse(ok)
        self.assertEqual(msg, "城市名称包含不允许的字符")

    def test_days_invalid_string(self):
        res = mod.get_weather_forecast("Chengdu", "not-a-number")
        self.assertEqual(res.get("status"), "error")
        self.assertIn("integer", res.get("message", ""))

    def test_days_out_of_range(self):
        res = mod.get_weather_forecast("Chengdu", 100)
        self.assertEqual(res.get("status"), "error")
        self.assertIn("between 1 and 7", res.get("message", ""))

    def test_project_root_is_repository_root(self):
        root = mod.WORKSPACE_ROOT.resolve()
        self.assertEqual(root, SPEC_PATH.resolve().parents[1])
        self.assertTrue((root / "requirements.txt").is_file())
        self.assertTrue((root / "LICENSE").is_file())
        self.assertTrue((root / "workspace" / "agent_harness_demo.py").is_file())
        self.assertFalse((root / "publish").exists())

    def test_workspace_samples_resolve_under_project_root(self):
        result = mod.read_workspace_file("workspace_task.txt")
        self.assertEqual(result.get("status"), "ok")
        self.assertIn("Tokyo", result.get("content", ""))
        details = mod.read_workspace_file("task_details.txt")
        self.assertEqual(details.get("status"), "ok")
        self.assertIn("BloomAPR", details.get("content", ""))


if __name__ == "__main__":
    unittest.main()
