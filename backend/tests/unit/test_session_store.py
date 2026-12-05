"""Session store CRUD against the Postgres test database."""

# ============================================================
# session_store CRUD (Postgres)
# ============================================================
import uuid as _uuid

import pytest


class TestSessionStore:
    @pytest.fixture(autouse=True)
    def setup(self, temp_db):
        import app.sessions.store as ss

        self.ss = ss

    def test_create_returns_uuid(self):
        sid = self.ss.create_session()
        _uuid.UUID(sid)  # raises ValueError if not a valid UUID

    def test_get_after_create(self):
        sid = self.ss.create_session()
        session = self.ss.get_session(sid)
        assert session is not None
        assert session["session_id"] == sid
        assert "created_at" in session
        assert "last_active" in session

    def test_get_nonexistent_returns_none(self):
        assert self.ss.get_session("nonexistent-id") is None

    def test_list_sessions_ordering(self):
        import time

        s1 = self.ss.create_session()
        time.sleep(0.01)
        s2 = self.ss.create_session()
        sessions = self.ss.list_sessions()
        ids = [s["session_id"] for s in sessions]
        # s2 is more recent, should appear first
        assert ids.index(s2) < ids.index(s1)

    def test_add_turn_increments_turn_number(self):
        sid = self.ss.create_session()
        for i in range(3):
            self.ss.add_turn(sid, f"Q{i}", f"Q{i}", "retrieve", ["Apple"], f"A{i}")
        history = self.ss.get_history(sid, last_n=10)
        assert [t["turn_number"] for t in history] == [1, 2, 3]

    def test_first_turn_sets_title(self):
        sid = self.ss.create_session()
        self.ss.add_turn(
            sid,
            "What was Apple's revenue?",
            "What was Apple's revenue?",
            "retrieve",
            ["Apple"],
            "A lot.",
        )
        session = self.ss.get_session(sid)
        assert session["title"] == "What was Apple's revenue?"

    def test_first_turn_title_cut_at_a_word_with_ellipsis(self):
        # QA D-18: titles were cut at 50 characters mid-phrase
        sid = self.ss.create_session()
        long_q = (
            "How did NVIDIA's revenue grow from fiscal 2023 to fiscal 2025, and what drove the "
            "growth in the data center segment?"
        )
        self.ss.add_turn(sid, long_q, long_q, "retrieve", [], "answer")
        title = self.ss.get_session(sid)["title"]
        assert len(title) <= 80 and title.endswith("…")
        assert long_q.startswith(title[:-1]) and long_q[len(title) - 1] == " "

    def test_second_turn_updates_last_active(self):
        import time

        sid = self.ss.create_session()
        self.ss.add_turn(sid, "Q1", "Q1", "retrieve", [], "A1")
        t_after_first = self.ss.get_session(sid)["last_active"]
        time.sleep(0.02)
        self.ss.add_turn(sid, "Q2", "Q2", "retrieve", [], "A2")
        t_after_second = self.ss.get_session(sid)["last_active"]
        assert t_after_second > t_after_first

    def test_get_history_oldest_first(self):
        sid = self.ss.create_session()
        for i in range(3):
            self.ss.add_turn(sid, f"Q{i}", f"Q{i}", "retrieve", [], f"A{i}")
        history = self.ss.get_history(sid)
        assert history[0]["raw_question"] == "Q0"
        assert history[-1]["raw_question"] == "Q2"

    def test_get_history_last_n_cap(self):
        sid = self.ss.create_session()
        for i in range(10):
            self.ss.add_turn(sid, f"Q{i}", f"Q{i}", "retrieve", [], f"A{i}")
        history = self.ss.get_history(sid, last_n=3)
        assert len(history) == 3
        # Should be the last 3 (oldest first within the cap)
        assert history[-1]["raw_question"] == "Q9"

    def test_get_history_companies_parsed_as_list(self):
        sid = self.ss.create_session()
        self.ss.add_turn(sid, "Q", "Q", "retrieve", ["Apple", "Tesla"], "A")
        history = self.ss.get_history(sid)
        assert isinstance(history[0]["companies"], list)
        assert "Apple" in history[0]["companies"]
        assert "Tesla" in history[0]["companies"]

    def test_delete_session_removes_record(self):
        sid = self.ss.create_session()
        self.ss.add_turn(sid, "Q", "Q", "retrieve", [], "A")
        self.ss.delete_session(sid)
        assert self.ss.get_session(sid) is None
