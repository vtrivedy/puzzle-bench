"""The environment changes only the default command deadline."""

from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch

import yaml
from harbor.environments.factory import EnvironmentFactory
from harbor.environments.langsmith import LangSmithEnvironment as HarborLangSmithEnvironment
from harbor.models.environment_type import EnvironmentType
from harbor.models.task.config import EnvironmentConfig as TaskEnvironmentConfig
from harbor.models.trial.config import EnvironmentConfig

from jigsawbench.sandbox import LangSmithEnvironment


class SandboxTests(unittest.IsolatedAsyncioTestCase):
    async def test_omitted_timeout_is_unlimited_and_explicit_timeouts_stay_unchanged(self):
        instance = LangSmithEnvironment.__new__(LangSmithEnvironment)
        for supplied, expected in ((None, 0), (0, 0), (90, 90), (-1, -1)):
            with self.subTest(timeout=supplied), patch.object(
                HarborLangSmithEnvironment, "exec", new_callable=AsyncMock
            ) as execute:
                execute.return_value = "result"
                result = await instance.exec("command", cwd="/workspace", env={"EXAMPLE": "value"},
                                             timeout_sec=supplied, user="root")
                self.assertEqual(result, "result")
                execute.assert_awaited_once_with("command", cwd="/workspace", env={"EXAMPLE": "value"},
                                                timeout_sec=expected, user="root")

    def test_keeps_stock_type_and_capabilities(self):
        instance = LangSmithEnvironment.__new__(LangSmithEnvironment)
        stock = HarborLangSmithEnvironment.__new__(HarborLangSmithEnvironment)
        self.assertEqual(instance.type(), EnvironmentType.LANGSMITH)
        self.assertEqual(instance.capabilities, stock.capabilities)
        self.assertIs(LangSmithEnvironment.start, HarborLangSmithEnvironment.start)
        self.assertIs(LangSmithEnvironment.stop, HarborLangSmithEnvironment.stop)

    def test_run_files_select_modal_and_owned_cleanup(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("native", "codex", "oracle"):
            config = EnvironmentConfig.model_validate(
                yaml.safe_load((root / "evals" / f"{name}.yaml").read_text())["environment"])
            self.assertIsNone(config.import_path)
            self.assertEqual(config.type, EnvironmentType.MODAL)
            self.assertTrue(config.delete)
            with patch.object(EnvironmentFactory, "create_environment_from_import_path") as custom, \
                    patch.object(EnvironmentFactory, "create_environment") as stock:
                EnvironmentFactory.create_environment_from_config(
                    config, environment_dir=root / "tasks" / "seattle-assembly-016" / "environment",
                    environment_name="test", session_id="test", trial_paths=None,
                    task_env_config=TaskEnvironmentConfig())
                custom.assert_not_called()
                stock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
