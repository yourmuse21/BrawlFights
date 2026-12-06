import unittest
from unittest.mock import AsyncMock

from game.tutorial import transition_tutorial_step


class TutorialTransitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_transition_updates_expected_step(self):
        progress = {"completed_at": None, "current_step": "level3_wait_super"}
        get_progress = AsyncMock(return_value=progress)
        set_step = AsyncMock(return_value=True)

        changed = await transition_tutorial_step(
            object(), 123, "level3_wait_super", "level3_fighting",
            get_progress, set_step,
        )

        self.assertTrue(changed)
        set_step.assert_awaited_once_with(unittest.mock.ANY, 123, "level3_fighting")

    async def test_transition_does_not_overwrite_unexpected_step(self):
        progress = {"completed_at": None, "current_step": "level3_fighting"}
        get_progress = AsyncMock(return_value=progress)
        set_step = AsyncMock()

        changed = await transition_tutorial_step(
            object(), 123, "level3_wait_super", "level3_fighting",
            get_progress, set_step,
        )

        self.assertFalse(changed)
        set_step.assert_not_awaited()

    async def test_transition_does_not_modify_completed_tutorial(self):
        progress = {"completed_at": "completed", "current_step": "completed"}
        get_progress = AsyncMock(return_value=progress)
        set_step = AsyncMock()

        changed = await transition_tutorial_step(
            object(), 123, "level3_wait_super", "level3_fighting",
            get_progress, set_step,
        )

        self.assertFalse(changed)
        set_step.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
