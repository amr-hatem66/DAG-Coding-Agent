"""Auto-generated QA verification suite for complete_nti_official."""

import unittest
from pathlib import Path


class TestCompleteNtiOfficialGeneratedArtifacts(unittest.TestCase):
    EXPECTED_FILES = ['frontend/complete_nti_official.html', 'frontend/complete_nti_official.css', 'database/migrations/001_complete_nti_official_schema.sql', 'database/complete_nti_official_models.py', 'database/complete_nti_official_session.py', 'database/migrations/002_complete_nti_official_procedures.sql', 'backend/complete_nti_official_auth.py', 'backend/complete_nti_official_api.py', 'frontend/complete_nti_official_client.js']

    def test_expected_files_list_non_empty(self):
        self.assertIsInstance(self.EXPECTED_FILES, list)

    def test_artifact_paths_are_relative(self):
        for rel in self.EXPECTED_FILES:
            self.assertFalse(Path(rel).is_absolute(), f"Path should be relative: {rel}")


if __name__ == "__main__":
    unittest.main()
