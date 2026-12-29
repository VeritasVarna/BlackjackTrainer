"""Shared safety fixtures for tests that construct the persistent trainer."""

import os
import tempfile
import unittest
from unittest.mock import patch


class IsolatedStatsTestCase(unittest.TestCase):
    """Give every test method a fresh, explicit stats directory."""

    def setUp(self) -> None:
        super().setUp()
        self._stats_temp = tempfile.TemporaryDirectory(prefix="bj-trainer-test-")
        self._stats_env = patch.dict(
            os.environ, {"BJ_STATS_HOME": self._stats_temp.name}
        )
        self._stats_env.start()
        self.addCleanup(self._stats_temp.cleanup)
        self.addCleanup(self._stats_env.stop)
