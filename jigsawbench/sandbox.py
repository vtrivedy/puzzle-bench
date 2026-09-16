"""Keep omitted command timeouts unlimited in Harbor's LangSmith environment."""

from harbor.environments.langsmith import LangSmithEnvironment as HarborLangSmithEnvironment


class LangSmithEnvironment(HarborLangSmithEnvironment):
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        # The SDK uses 0 for no command deadline; Harbor 0.23 defaults None to 3600.
        return await super().exec(
            command, cwd=cwd, env=env,
            timeout_sec=0 if timeout_sec is None else timeout_sec, user=user,
        )
