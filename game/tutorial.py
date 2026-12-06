"""Small, framework-independent helpers for tutorial progression."""


async def transition_tutorial_step(
    db_pool,
    user_id: int,
    expected: str,
    next_step: str,
    get_progress,
    set_step,
) -> bool:
    """Change a tutorial step only when the expected step is still current."""
    progress = await get_progress(db_pool, user_id)
    if (
        progress is None
        or progress["completed_at"] is not None
        or progress["current_step"] != expected
    ):
        return False
    return await set_step(db_pool, user_id, next_step)
