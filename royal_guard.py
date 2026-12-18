import time
from typing import Any, Dict, Iterable, Optional


class RoyalTurnGuard:
    """Prevents Royal dice/re-roll deadlocks, stale timers, and stuck turn_busy states."""

    def __init__(self, stuck_after_sec: float = 45.0):
        self.stuck_after_sec = float(stuck_after_sec)

    def ensure_game(self, game: Dict[str, Any]) -> Dict[str, Any]:
        game.setdefault("round_no", 1)
        game.setdefault("round_token", 1)
        game.setdefault("turn_busy", False)
        game.setdefault("turn_started_at", 0.0)
        game.setdefault("waiting_users", [])
        game.setdefault("active_job_name", None)
        return game

    def is_stuck(self, game: Dict[str, Any], now: Optional[float] = None) -> bool:
        self.ensure_game(game)
        if not game.get("turn_busy"):
            return False
        started = float(game.get("turn_started_at") or 0.0)
        if started <= 0:
            return True
        current = time.monotonic() if now is None else now
        return (current - started) >= self.stuck_after_sec

    def force_unlock_if_stuck(self, game: Dict[str, Any]) -> bool:
        if self.is_stuck(game):
            self.start_reroll(game, game.get("waiting_users"))
            return True
        return False

    def acquire_turn(self, game: Dict[str, Any], job_name: str = "roll") -> Optional[int]:
        self.ensure_game(game)
        self.force_unlock_if_stuck(game)
        if game.get("turn_busy"):
            return None
        game["turn_busy"] = True
        game["turn_started_at"] = time.monotonic()
        game["active_job_name"] = job_name
        return int(game["round_token"])

    def release_turn(self, game: Dict[str, Any], token: Optional[int] = None) -> bool:
        self.ensure_game(game)
        if token is not None and int(game["round_token"]) != int(token):
            return False
        game["turn_busy"] = False
        game["turn_started_at"] = 0.0
        game["active_job_name"] = None
        return True

    def start_reroll(self, game: Dict[str, Any], tied_user_ids: Optional[Iterable[int]] = None) -> int:
        self.ensure_game(game)
        game["round_no"] = int(game["round_no"]) + 1
        game["round_token"] = int(game["round_token"]) + 1
        game["turn_busy"] = False
        game["turn_started_at"] = 0.0
        game["active_job_name"] = None
        if tied_user_ids is not None:
            game["waiting_users"] = [int(u) for u in tied_user_ids]
        return int(game["round_token"])

    def cancel_job_queue_job(self, job_queue, name: Optional[str]) -> None:
        if not job_queue or not name:
            return
        for job in job_queue.get_jobs_by_name(name):
            job.schedule_removal()

    def unstick_all_games(self, games_map: Dict[Any, Dict[str, Any]], job_queue=None) -> int:
        fixed = 0
        for chat_id, game in (games_map or {}).items():
            if not isinstance(game, dict):
                continue
            if game.get("turn_busy") or game.get("waiting_users"):
                self.cancel_job_queue_job(job_queue, game.get("active_job_name"))
                self.cancel_job_queue_job(job_queue, f"royal_nudge_{chat_id}")
                self.start_reroll(game, tied_user_ids=[])
                fixed += 1
        return fixed
